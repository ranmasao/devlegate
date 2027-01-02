# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Command-line interface for Devlegate."""

import argparse
import dataclasses
import json
import os
import select
import shlex
import shutil
import subprocess
import sys
import textwrap
import time
import unicodedata
import uuid
from collections.abc import Callable
from pathlib import Path

from devlegate import __version__
from devlegate.agent_protocol import AgentProtocolError, seed_project_env
from devlegate.cli_common import ConciseArgumentParser
from devlegate.daemon import HostingMode, run_service
from devlegate.host_installation import (
    HostInstallation,
    HostInstallationError,
    installation_path,
)
from devlegate.host_installation import lock as installation_lock
from devlegate.host_installation import read as read_installation
from devlegate.host_installation import read_locked as read_installation_locked
from devlegate.host_installation import remove as remove_installation
from devlegate.host_installation import write as write_installation
from devlegate.ipc_client import (
    IPCClientError,
    decode_drop_ack,
    decode_drop_candidates,
    decode_reconcile_control_ack,
    decode_retry_ack,
    decode_retry_candidates,
    request,
)
from devlegate.ipc_protocol import IPCProtocolError, validate_request_id
from devlegate.launcher import LaunchCommand, product_launcher
from devlegate.lifecycle_receipt import read as read_lifecycle_receipt
from devlegate.log_reader import (
    LogReaderError,
    execution_log,
    follow_execution,
    follow_ticket,
    resolve_execution,
    service_unit,
    stream_journal,
    ticket_log,
)
from devlegate.operational_log import service_log
from devlegate.output import (
    ColumnPolicy,
    _cell_width,
    _display,
    _wrap,
    add_output_arguments,
    emit,
    render_grid,
    render_table,
)
from devlegate.platform_support import HOSTED_RUNTIME_ERROR, hosted_runtime_supported
from devlegate.project_registry import (
    ProjectRegistry,
    ProjectRegistryError,
    ProjectTarget,
    canonical_env_path,
    validate_alias,
)
from devlegate.runtime import (
    BlockedReason,
    DevlegateError,
    StatusSnapshot,
    WorkflowBlockedError,
    _git,
)
from devlegate.runtime_identity import banner as runtime_banner
from devlegate.runtime_identity import identity as runtime_identity
from devlegate.runtime_locator import (
    RuntimeAuthorityPresent,
    RuntimeLocator,
    RuntimeLocatorError,
    repository_root,
)
from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore
from devlegate.service import ServiceEngine
from devlegate.service_diagnostics import read as read_service_failure
from devlegate.systemd_supervisor import (
    SystemdSupervisor,
    SystemdSupervisorError,
    UnitClassification,
    loaded_unit_identity,
    managed_unit_paths,
    notify_ready,
    transient_unit_path,
    unit_name,
    unit_path,
)


def _service_engine(
    env_file: Path,
    *,
    repository: Path | None = None,
    read_only: bool = False,
    show_worker_output: bool = True,
) -> ServiceEngine:
    """Construct the canonical service engine."""
    options = {"read_only": read_only}
    if repository is not None:
        options["repository"] = repository
    engine = ServiceEngine(env_file, **options)
    if not show_worker_output and hasattr(engine, "_workers"):
        engine._workers.show_worker_output = False
    return engine


@dataclasses.dataclass(frozen=True)
class ReadOnlyView:
    value: StatusSnapshot | None
    service_state: str
    live_execution: dict[str, object] | None = None
    service_failure: dict[str, object] | None = None
    service_metadata: dict[str, object] | None = None
    worker_liveness: dict[str, object] | None = None
    diagnostics: dict[str, object] | None = None
    reset: dict[str, object] | None = None
    owner_progress: dict[str, object] | None = None
    committed_workflow: dict[str, object] | None = None
    owner_plan: dict[str, object] | None = None
    integration: dict[str, object] | None = None
    observed_execution: dict[str, object] | None = None
    reconciliation: dict[str, object] | None = None
    continuation: dict[str, object] | None = None


def _service_metadata(response: dict[str, object]) -> dict[str, object]:
    raw = response.get("service")
    if not isinstance(raw, dict):
        return {"version": "unknown"}
    version = raw.get("version")
    metadata: dict[str, object] = {
        "version": version if isinstance(version, str) else "unknown"
    }
    pid = raw.get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool):
        metadata["pid"] = pid
    instance_id = raw.get("instance_id")
    if isinstance(instance_id, str):
        metadata["instance_id"] = instance_id
    lifecycle = raw.get("lifecycle")
    if isinstance(lifecycle, dict):
        metadata["lifecycle"] = lifecycle
        if isinstance(lifecycle.get("ready"), bool):
            metadata["ready"] = lifecycle["ready"]
    return metadata


def _read_only_view(env_file: Path) -> ReadOnlyView:
    try:
        locator = RuntimeLocator.from_env(env_file)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error

    response: dict[str, object] | None = None
    ipc_error: IPCClientError | None = None
    try:
        response = request(locator.socket_path, "status")
    except IPCClientError as error:
        ipc_error = error

    try:
        guard = locator.absence_guard()
        with guard:
            engine = _service_engine(
                env_file,
                repository=locator.repo,
                read_only=True,
            )
            value = engine.status_view()
            diagnostic, corrupt = read_service_failure(locator)
            failure = (
                {
                    "state": "unavailable",
                    "message": "service diagnostic unavailable/corrupt",
                }
                if corrupt
                else diagnostic.as_public_dict()
                if diagnostic is not None
                else None
            )
            return ReadOnlyView(value, "stopped", service_failure=failure)
    except RuntimeAuthorityPresent as error:
        if ipc_error is not None:
            if ipc_error.application:
                raise DevlegateError(str(ipc_error)) from ipc_error
            raise DevlegateError(str(error)) from ipc_error
        assert response is not None
        diagnostics = response.get("diagnostics")
        live_execution = response.get("live_execution")
        if not isinstance(live_execution, dict):
            live_execution = None
        elif "worker_identity" in live_execution:
            live_execution = {
                key: item
                for key, item in live_execution.items()
                if key != "worker_identity"
            }
        return ReadOnlyView(
            None,
            "running",
            live_execution,
            service_metadata=_service_metadata(response),
            worker_liveness=(
                liveness if isinstance(
                    liveness := response.get("worker_liveness"), dict
                ) else None
            ),
            diagnostics=diagnostics if isinstance(diagnostics, dict) else None,
            reset=response.get("reset") if isinstance(response.get("reset"), dict)
            else None,
            owner_progress=(response.get("owner_progress") if isinstance(
                response.get("owner_progress"), dict
            ) else None),
            committed_workflow={
                "workflow_observation": response.get("workflow_observation"),
                "tickets": response.get("tickets"),
            },
            owner_plan=(response.get("plan") if isinstance(
                response.get("plan"), dict) else None),
            integration=(response.get("integration") if isinstance(
                response.get("integration"), dict) else None),
            observed_execution=(response.get("execution") if isinstance(
                response.get("execution"), dict) else None),
            reconciliation=(response.get("reconciliation") if isinstance(
                response.get("reconciliation"), dict) else None),
            continuation=(response.get("continuation") if isinstance(
                response.get("continuation"), dict) else None),
        )
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error


def _interactive_terminal() -> bool:
    try:
        return os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    except (OSError, ValueError):
        return False


def _mutation_request(
    socket_path: Path, method: str, payload: dict[str, object], *,
    request_id: str | None = None,
    env_file: Path | None = None,
) -> dict[str, object]:
    """Publish the recoverable identity before transport can accept the intent."""
    request_id = uuid.uuid4().hex if request_id is None else request_id
    try:
        validate_request_id(request_id)
    except IPCProtocolError as error:
        raise IPCClientError(str(error), code=error.code) from error
    context = " ".join(
        f"{key}={value}" for key in ("ticket_id", "execution_id")
        if isinstance(value := payload.get(key), str)
        and len(value) <= 256 and value.isascii()
        and all(char.isalnum() or char in "_-." for char in value)
    )
    selection = (["--env", str(env_file.absolute())] if env_file else [])
    route = (["service", "status"] if method in {"stop", "restart", "reset"}
             else ["inspect", "service", "--request-id", request_id])
    recovery = shlex.join(["devlegate", *selection, *route])
    print(
        f"request {request_id} ({method}{' ' + context if context else ''}); "
        f"inspect: {recovery}"
        + (f"; selected socket: {shlex.quote(str(socket_path))}"
           if env_file is None else "")
        + ("; transport ID is not the canonical domain identity"
           if method in {"stop", "restart", "reset"} else ""),
        file=sys.stderr,
    )
    return request(
        socket_path, method, payload=payload, mutable=True, request_id=request_id,
    )


def _select_candidate(
    candidates: tuple[dict[str, str], ...], heading: str, invalid_message: str
) -> dict[str, str] | None:
    print(f"{heading}:")
    for index, candidate in enumerate(candidates, 1):
        ticket_id = candidate["id"]
        title = candidate.get("title", "").strip()
        label = (
            ticket_id if not title or title == ticket_id else f"{ticket_id}  {title}"
        )
        print(f"  {index}) {label}")
        print(f"     {candidate['reason']}")
    print("  0) Cancel")
    answer = input("Select number (Enter = cancel): ").strip()
    if not answer or answer == "0":
        return None
    try:
        index = int(answer)
        if not 1 <= index <= len(candidates):
            raise ValueError
    except ValueError as error:
        raise DevlegateError(invalid_message) from error
    return candidates[index - 1]


def _retry_daemon(
    env_file: Path, ticket_id: str | None, output_format: str, force: bool = False
) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error
    if ticket_id is None and not _interactive_terminal():
        raise DevlegateError(
            "interactive retry requires a terminal; specify a ticket ID:\n"
            "devlegate retry <ticket-id>"
        )
    if ticket_id is None and output_format != "table":
        raise DevlegateError(
            "machine-readable retry requires a ticket ID; "
            "specify devlegate retry <ticket-id>"
        )
    if ticket_id is not None and not ticket_id:
        raise DevlegateError("retry ticket ID must be non-empty")
    try:
        if not locator.daemon_authority_present():
            raise DevlegateError(
                "service is not running for this checkout; run `devlegate start`"
            )
        if not force:
            candidates = decode_retry_candidates(
                request(locator.socket_path, "retry-candidates",
                        payload={"ticket_id": ticket_id} if ticket_id else {})
            )
            if not candidates:
                raise DevlegateError(
                    "no current executions are retryable or recoverable"
                )
            selected = (_select_candidate(
                candidates, "Retry candidates", "invalid retry selection"
            ) if ticket_id is None else next(
                (c for c in candidates if c["id"] == ticket_id), None,
            ))
            if selected is None:
                if ticket_id is None:
                    return 0
                raise DevlegateError(f"ticket {ticket_id} is not currently retryable")
            ticket_id = selected["id"]
        result = _mutation_request(
            locator.socket_path,
            "retry",
            (
                {"ticket_id": ticket_id, "force": force}
                if force
                else {"ticket_id": ticket_id, **{
                    key: selected[key] for key in (
                        "expected_execution", "expected_cycle", "expected_generation",
                    )
                }}
            ),
            env_file=env_file,
        )
        decode_retry_ack(result, ticket_id)
    except IPCClientError as error:
        raise DevlegateError(str(error)) from error
    result = {
        "result": "accepted",
        "ticket_id": ticket_id,
        **({"force": True} if force else {}),
    }
    emit(
        result,
        output_format,
        (
            f"forced retry admitted: {ticket_id}"
            if force
            else f"retry accepted: {ticket_id}"
        ),
    )
    return 0


def _workspace_daemon(env_file: Path, args) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
        apply = args.workspace_command == "prune" and args.apply
        payload = (
            {"apply": apply, "limit": args.limit}
            if args.workspace_command == "prune" else {}
        )
        result = (_mutation_request if apply else request)(
            locator.socket_path,
            ("cleanup-workspaces" if args.workspace_command == "prune"
             else "workspace-ls"),
            payload,
            request_id=getattr(args, "request_id", None),
            **({"env_file": env_file} if apply else {}),
        )
    except (RuntimeLocatorError, IPCClientError) as error:
        raise DevlegateError(str(error)) from error
    emit(
        result,
        args.output_format,
        (render_grid(
            "Workspace prune (apply)",
            ("Ticket", "Status", "Worktree", "Local ref", "Reason"),
            [(item["ticket_id"], item["status"],
              *(item.get("resources", {}).get(resource, "-") for resource in (
                  "worktree", "local_ref",
              )), item["reason"])
             for item in result.get("decisions", [])],
        ) if apply else _render_workspace_inventory(result))
        if args.output_format == "table" else "",
    )
    return 0


def _render_workspace_inventory(result: dict) -> str:
    rows = []
    for item in result.get("decisions", []):
        observations = [item["resources"]["worktree"],
                        "registration " + item["registration_state"],
                        "local ref " + item["resources"]["local_ref"]]
        configured = Path(result["workspace_root"]) / (item["ticket_id"] or "")
        if item["path"] != str(configured):
            observations.append("non-configured path (see machine output)")
        for field, label in (("locked", "locked"), ("prunable", "prunable"),
                             ("coordinate_conflict", "coordinate conflict")):
            if (field == "prunable" and field in item) or item.get(field):
                observations.append(label)
        rows.append((item.get("ticket_id") or Path(item["path"]).name,
                     item["ticket"].get("state") or item["ticket"]["resolution"],
                     "; ".join(observations),
                     item["status"] + ": " + item["reason"]))
    grid = render_grid(
        "Local advisory workspaces (apply checks required)",
        ("Ticket", "State", "Detail", "Reason"), rows,
    )
    return "\n".join([
        grid, f"Control revision: {result['control_head']}",
        f"Local scope: {result['scope']}; scan complete: {result['scan_complete']}",
        f"Upstream: {result['upstream']}", result["consistency"],
        "Topology/custody/cleanliness unproven; inspect workspace ID for detail.",
        "Exact paths, refs and sampled HEADs: --json or --yaml.",
        *result["diagnostics"],
    ])


def _render_ticket_inspection(result: dict) -> str:
    """Present committed ticket evidence without treating history as current state."""
    observation = result.get("observation") or {}
    width = max(20, shutil.get_terminal_size(fallback=(80, 24)).columns)
    lines = ["Ticket inspection", "", "Captured committed ticket"]

    def safe(text):
        return "".join(c if c.isprintable() or c in "\n\t" else f"\\u{ord(c):04x}"
                       for c in text)

    def field(label, value, indent="  "):
        text = safe("unavailable" if value is None else str(value))
        # Preserve identifiers and paths as contiguous, copyable tokens. Wide
        # Unicode gets a conservative width; unusually long tokens may overflow.
        wrap_width = width // 2 if any(
            unicodedata.east_asian_width(c) in "WF" for c in text
        ) else width
        for part in text.splitlines() or [""]:
            lines.extend(textwrap.wrap(
                part, width=wrap_width, initial_indent=f"{indent}{label}: ",
                subsequent_indent=indent + "  ", break_long_words=False,
                break_on_hyphens=False, replace_whitespace=False,
            ) or [f"{indent}{label}: "])

    for label, key in (("ID", "id"), ("Title", "title"), ("Type", "type"),
                       ("State", "state"), ("Path", "path"), ("Blob", "blob")):
        field(label, observation.get(key))

    if result.get("schema") == "devlegate.inspect-ticket.v3":
        for label, key in (("Resolution", "resolution"), ("Freshness", "freshness"),
                           ("Control HEAD", "control_head"),
                           ("Diagnostic", "diagnostic")):
            field(label, observation.get(key))
        for entry in observation.get("entries", []):
            field("Claim", f"{entry['state']} {entry['path']} {entry['blob']}")
        lines.extend(["", "Direct dependencies"])
        for dependency in observation.get("dependencies", []):
            field("Ticket", dependency["id"])
            field("Resolution", dependency["resolution"], "    ")
            for entry in dependency["entries"]:
                field("Claim", f"{entry['state']} {entry['path']} {entry['blob']}",
                      "    ")
            if dependency.get("diagnostic"):
                field("Diagnostic", dependency["diagnostic"], "    ")
        lines.extend(["", "Normalized body",
                      safe(observation.get("body", "unavailable"))])
        return "\n".join(lines)

    lines.extend(["", "Direct dependencies (captured committed evidence)"])
    for dependency in observation.get("dependencies", []):
        field("Ticket", dependency["id"])
        field("Resolution", dependency["resolution"], "    ")
        for entry in dependency["entries"]:
            for label, key in (("State", "state"), ("Path", "path"), ("Blob", "blob")):
                field(label, entry[key], "    ")
        if "diagnostic" in dependency:
            field("Diagnostic", dependency["diagnostic"], "    ")
    if not observation.get("depends_on"):
        field("Direct dependencies", "none")

    lines.extend(["", "Blockers (direct dependency evidence)"])
    blockers = result.get("blockers")
    if blockers is None:
        field("Blockers", None)
    elif not blockers:
        field("Blockers", "none")
    else:
        for blocker in blockers:
            field("Blocker", blocker)

    provenance = observation.get("provenance") or {}
    lines.extend(["", "Control provenance"])
    field("Control HEAD", provenance.get("control_head"))
    lines.extend(["", "Ticket path history (commits; newest first)"])
    history = provenance.get("history")
    if history is None:
        field("History", None)
    elif not history:
        field("History", "none")
    else:
        for commit in history:
            field("Commit", commit)

    lines.extend(["", "Ticket text (captured committed blob)"])
    lines.append(safe(observation.get("text") if observation.get("text") is not None
                      else "unavailable"))
    return "\n".join(lines)


def _render_execution_inspection(result: dict) -> str:
    """Present the exact report and distinguish historical from local evidence."""
    def mapping(value):
        return value if isinstance(value, dict) else {}

    observation = mapping(result.get("observation"))
    report = mapping(observation.get("report"))
    claim = mapping(report.get("worker_claim"))
    artifact = mapping(observation.get("artifact"))
    review = mapping(observation.get("review"))
    lines = ["Execution inspection"]
    width = max(20, shutil.get_terminal_size(fallback=(80, 24)).columns)

    def safe(value):
        return "".join(c if c.isprintable() or c == "\n" else f"\\u{ord(c):04x}"
                       for c in str(value))

    def field(label, value):
        if value is None:
            value = "unavailable"
        elif isinstance(value, bool):
            value = "yes" if value else "no"
        text = safe(value)
        wrap_width = width // 2 if any(
            unicodedata.east_asian_width(c) in "WF" for c in text
        ) else width
        for part in text.split("\n"):
            lines.extend(textwrap.wrap(
                part, width=wrap_width, initial_indent=f"  {label}: ",
                subsequent_indent="    ", break_long_words=False,
                break_on_hyphens=False, replace_whitespace=False,
            ) or [f"  {label}: "])

    def section(title):
        lines.extend(["", title])

    def block(title, value):
        section(title)
        lines.append(safe(value) if value is not None else "unavailable")

    def items(label, values):
        if values is None:
            field(label, None)
        elif not values:
            field(label, "none")
        else:
            for item in values:
                field(label, item)

    section("Identity and publication")
    for label, value in (("Execution ID", observation.get("id")),
                         ("Ticket ID", observation.get("ticket_id")),
                         ("Report path", observation.get("path")),
                         ("Report blob", observation.get("blob")),
                         ("Publication", observation.get("publication")),
                         ("Publication provenance",
                          observation.get("provenance_state")),
                         ("Observed control HEAD", observation.get("control_head"))):
        field(label, value)

    section("Worker conclusion")
    for label, value in (("Conclusion", report.get("conclusion")),
                         ("Reason", report.get("reason")),
                         ("Worker outcome", claim.get("outcome")),
                         ("Process started", report.get("process_started")),
                         ("Return code", report.get("process_returncode")),
                         ("Transport error", report.get("transport_error") or "none"),
                         ("Egress error", report.get("egress_error") or "none")):
        field(label, value)
    items("Remaining", report.get("remaining"))
    items("Question", report.get("questions"))
    block("Worker summary", claim.get("summary"))

    section("Checkpoint (recorded in report; not current local proof)")
    for label, value in (("Workspace HEAD", report.get("workspace_head")),
                         ("Base HEAD", report.get("code_base_head")),
                         ("Admission control HEAD", report.get("control_head")),
                         ("Resource generation", report.get("resource_generation")),
                         ("Publication remote", report.get("publication_remote")),
                         ("Publication ref", report.get("publication_ref")),
                         ("Execution branch", report.get("execution_branch")),
                         ("Execution path", report.get("execution_path")),
                         ("Artifact state", artifact.get(
                             "state", "missing" if report.get("report_artifact")
                             else "absent")),
                         ("Artifact path", artifact.get("path")),
                         ("Artifact blob", artifact.get("blob")),
                         ("Report SHA-256", report.get("report_sha256"))):
        field(label, value)

    section("Review decision (committed evidence)")
    for label, value in (("Review state", review.get("state")),
                         ("Decision", review.get("decision")),
                         ("Review path", review.get("path")),
                         ("Review blob", review.get("blob")),
                         ("Review publication", review.get("publication"))):
        field(label, value)
    if review.get("text") is not None:
        block("Reviewer text (current committed blob)", review["text"])

    prompt = mapping(observation.get("worker_prompt"))
    if prompt:
        section("Saved worker prompt (explicit local evidence)")
    for label, value in (("Prompt state", prompt.get("status")),
                         ("Prompt detail", prompt.get("reason")),
                         ("Admission detail", prompt.get("admission_reason")),
                         ("Prompt SHA-256", prompt.get("sha256")),
                         ("Directive", prompt.get("directive")),
                         ("Local delivery", prompt.get("delivery")),
                         ("Project binding", prompt.get("project_binding")),
                         ("Project component", prompt.get("project_component")),
                         ("Review binding", prompt.get("review_binding")),
                         ("Component manifest", prompt.get("manifest")),
                         ("Prompt text", prompt.get("text_status")),
                         ("Prompt text detail", prompt.get("text_reason"))):
        if value is not None:
            field(label, value)
    if "components" in prompt:
        items("Included component", prompt["components"])
    if "text" in prompt:
        block("Saved worker prompt (terminal controls escaped)", prompt["text"])

    section("Blockers")
    items("Blocker", result.get("blockers"))
    if claim.get("report") is not None:
        block("Worker report (canonical report)", claim["report"])
    return "\n".join(lines)


def _render_workspace_inspection(result: dict) -> str:
    """Render the same compact local observation used by machine output."""
    def mapping(value):
        return value if isinstance(value, dict) else {}

    observation = mapping(result.get("observation"))
    ticket = mapping(observation.get("ticket"))
    resources = mapping(observation.get("resources"))
    progress = mapping(observation.get("known_progress"))
    lines = ["Local workspace observation",
             "Informational; does not authorize reset or prune."]
    width = max(20, shutil.get_terminal_size(fallback=(80, 24)).columns)

    def section(title):
        lines.extend(["", title])

    def field(label, value):
        if value is None:
            value = "unknown"
        elif isinstance(value, bool):
            value = "yes" if value else "no"
        text = "".join(c if c.isprintable() else f"\\u{ord(c):04x}"
                       for c in str(value))
        wrap_width = width // 2 if any(
            unicodedata.east_asian_width(c) in "WF" for c in text
        ) else width
        lines.extend(textwrap.wrap(
            text, width=wrap_width, initial_indent=f"  {label}: ",
            subsequent_indent="    ", break_long_words=True,
            break_on_hyphens=False, replace_whitespace=False,
        ) or [f"  {label}: "])

    def fields(data, pairs):
        for label, key in pairs:
            field(label, data.get(key))

    section("Unknowns and conflicts")
    blockers = result.get("blockers")
    if not isinstance(blockers, list):
        field("Blockers", "unknown")
    elif not blockers:
        field("Blockers", "none reported")
    else:
        for blocker in blockers:
            field("Blocker", blocker)

    section("Requested ticket")
    fields(ticket, (("Ticket ID", "id"), ("State", "state"),
                    ("Ticket path", "path"), ("Captured control HEAD", "control_head")))

    section("Workspace and Git observations")
    fields(resources, (("Path", "path"), ("Path state", "path_state"),
                       ("Workspace HEAD", "head"), ("Dirty", "dirty"),
                       ("Locked", "locked"), ("Topology", "topology"),
                       ("Branch", "branch"),
                       ("Local ref", "local_ref"), ("Local state", "local_state"),
                       ("Local HEAD", "local_head")))
    registration = resources.get("registration")
    field("Registration", resources.get("registration_state", "unavailable"))
    if isinstance(registration, dict):
        fields(registration, (("Registered path", "path"),
                              ("Registered HEAD", "head"),
                              ("Registered branch", "branch"),
                              ("Prunable", "prunable")))
    for label, key in (("Administrative conflicts", "administrative_conflicts"),):
        values = resources.get(key)
        if isinstance(values, list):
            field(label, ", ".join(map(str, values)) if values else "none observed")
        else:
            field(label, "unknown")

    section("Separately published owner progress")
    fields(progress, (("Source", "source"), ("Ticket ID", "ticket_id"),
                      ("Execution ID", "execution_id"), ("Phase", "phase"),
                      ("Stage", "stage"), ("Worker running", "worker_running")))
    return "\n".join(lines)


def _render_request_inspection(result: dict) -> str:
    receipt = result["receipt"]
    progress = result["live_progress"]
    width = max(32, shutil.get_terminal_size(fallback=(80, 24)).columns)
    rows = [
        ("Request ID", result["request_id"]),
        ("Receipt", receipt["certainty"]),
        ("Reason", receipt["reason"]),
        ("Method", receipt.get("method", "unknown")),
        ("Ticket", receipt.get("ticket_id", "unknown")),
        ("Target execution", receipt.get("execution_id", "unknown")),
        ("Live instance", result.get("instance_id", "unavailable")),
        ("Live progress (separate)", progress["state"]),
        ("Dispatch / completion", "not established by an admission receipt"),
    ]
    canonical = progress.get("canonical_request_id")
    if canonical and canonical != result["request_id"]:
        rows.insert(-1, ("Live intent request", canonical))
    if progress.get("reason"):
        rows.insert(-1, ("Live admission reason", progress["reason"]))
    if "waiters" in progress:
        rows.insert(-1, ("Live response waiters", progress["waiters"]))
    # Full identifiers remain in machine output and pre-send diagnostics. Break
    # long display tokens across lines, without truncating them or widening the
    # finite human table beyond its terminal budget.
    rows = [(label, textwrap.fill(
        _display(value), width=(width - 7) // 2, break_long_words=True,
        break_on_hyphens=False,
    )) for label, value in rows]
    return render_grid("Request observation", ("Field", "Observation"), rows,
                       policies=(ColumnPolicy(wrap=True), ColumnPolicy(wrap=True)),
                       width=width)


def _render_telemetry_inspection(result: dict) -> str:
    from datetime import UTC, datetime

    observation = result["observation"]
    width = (shutil.get_terminal_size(fallback=(80, 24)).columns
             if sys.stdout.isatty() else 120)

    def value(item):
        if item is None:
            return "unavailable"
        return str(item)

    def short(item):
        return str(item)[:12] if item else "unavailable"

    def grid(title, headers, rows):
        rows = [tuple(value(cell) for cell in row) for row in rows]
        if width < 80 and len(headers) > 2:
            # Keep each identity on its own row; merge observation columns,
            # rather than expanding every row into repeated field/value lists.
            rows = [(row[0], "\n".join(row[1:])) for row in rows]
            headers = (headers[0], "Observation")
        cell_width = max(1, (width - 3 * len(headers) - 1) // len(headers))
        rows = [tuple("\n".join(textwrap.fill(
            line, cell_width, break_long_words=True, break_on_hyphens=False,
        ) for line in _display(cell).splitlines()) for cell in row) for row in rows]
        return render_grid(
            "\n".join(textwrap.wrap(title, width)), headers, rows,
            policies=[ColumnPolicy(wrap=True) for _ in headers], width=width,
        )

    def duration(ms):
        if ms is None:
            return "unavailable"
        seconds = ms / 1000
        if seconds < 60:
            return f"{seconds:g}s"
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(int(minutes), 60)
        return (f"{hours}h " if hours else "") + f"{minutes}m {seconds:g}s"

    def measured(data):
        return (f"{data['attempts']} attempts; {duration(data['elapsed_ms'])}\n"
                f"steps {data['steps']}; tools {data['tools']}\n"
                f"in {value(data['input'])}; out {value(data['output'])}")

    def categories(data):
        return "\n".join(
            f"{label}: {value(data[key])} ({data[name + '_observed']}/{data['steps']})"
            for label, name, key in (
                ("Input", "input", "input"), ("Output", "output", "output"),
                ("Reasoning", "reasoning", "reasoning"),
                ("Cache read", "cache_read", "cache_read"),
                ("Cache write", "cache_write", "cache_write"),
                ("Cost", "cost", "cost_decimal"),
            )
        )

    def rendered():
        return "\n".join(
            line if line.startswith(("│", "┌", "├", "└")) else
            "\n".join(textwrap.wrap(line, width=width))
            for line in "\n\n".join(lines).splitlines()
        )

    lines = [f"Local telemetry: {result['scope']} "
             f"{short(result['identity']) if result['identity'] else ''}"
             f"— {observation['state']} (advisory; IDs abbreviated)",
             "Retained observations only; unobserved launches unknown. "
             "Reports not loaded. Unfinished elapsed is a lower bound."]
    if observation["state"] == "unavailable":
        lines.append(grid("Unavailable", ("Reason",), [(observation["reason"],)]))
        return rendered()

    totals = observation["totals"]
    lines.append(grid("Observed totals", ("Measure", "Observation"), [
        ("Executions / attempts", f"{totals['executions']} / {totals['attempts']}"),
        ("Elapsed / steps / tools", f"{duration(totals['elapsed_ms'])} / "
         f"{totals['steps']} / {totals['tools']}"),
        ("Tool time (may overlap)", f"{duration(totals['tool_time_ms'])}; "
         f"{totals['tool_time_observed']}/{totals['tools']} timed"),
        ("Coverage", f"partial attempts {totals['partial_attempts']}; "
         f"lost {totals['lost']}; write failures {totals['write_failures']}; "
         f"missing identities {totals['identity_missing']}"),
        ("Tokens / cost (observed steps)", categories(totals)),
    ]))
    if observation["models"]:
        lines.append(grid("Actual model/provider attribution",
                          ("Model / provider", "Measurements", "Tokens / cost"), [
            (f"{value(row['observed_model'])}\n{value(row['observed_provider'])}",
             measured(row["totals"]), categories(row["totals"]))
            for row in observation["models"]
        ]))
    if observation["models_partial"]:
        lines.append("Model/provider detail partial (first 20 groups); "
                     "totals include all groups.")
    evidence = result.get("local_execution_evidence", {})
    contexts = {row["execution"]: row for row in evidence.get("executions", [])}
    if observation["executions"]:
        lines.append(grid("Observed executions", ("Execution / ticket", "Measurements",
                                                  "Local history"), [
            (f"{short(row['execution'])}\n{row['ticket']}", measured(row["totals"]),
             f"cycle {short(contexts.get(row['execution'], {}).get('cycle'))}\n"
             "previous "
             f"{short(contexts.get(row['execution'], {}).get('predecessor'))}\n"
             f"active {value(contexts.get(row['execution'], {}).get('active'))}")
            for row in observation["executions"]
        ]))
    if observation["executions_partial"]:
        lines.append("Execution summary partial (most recent 20); "
                     "scope totals include all executions.")
    if observation["tools"]:
        lines.append(grid("Observed tools (times may overlap)",
                          ("Tool / status", "Count / time"), [
            (f"{value(row['name'])} / {row['status']}",
             f"{row['count']} / {duration(row['time_ms'])}")
            for row in observation["tools"]
        ]))
    if observation["tools_partial"]:
        lines.append("Tool summary partial (first 20 groups); "
                     "totals include all tools.")
    if evidence.get("state") == "unavailable":
        lines.append(grid("Local execution evidence unavailable", ("Reason",),
                          [(evidence["reason"],)]))
    if observation["attempts"]:
        lines.append(grid("Native attempts (newest first)",
                          ("Attempt / execution", "Attribution / outcome",
                           "Measurements"), [
            (f"{short(row['launch'])}\n{short(row['execution'])}",
             f"{value(row['observed_model'])} / {value(row['observed_provider'])}\n"
             f"{value(row['outcome'])}; partial {row['partial']}",
             measured(row["totals"])) for row in observation["attempts"]
        ]))
    for row in observation["attempts"] if result["scope"] == "execution" else []:
        def timestamp(ms):
            if ms is None:
                return "unavailable"
            try:
                return datetime.fromtimestamp(ms / 1000, UTC).isoformat(
                    timespec="seconds",
                )
            except (ValueError, OverflowError, OSError):
                return f"{ms} Unix ms (outside calendar range)"

        context = contexts.get(row["execution"], {})
        lines.append(grid("Native attempt " + short(row["launch"]),
                          ("Field", "Observation"), [
            ("Execution / ticket", short(row["execution"]) + " / " + row["ticket"]),
            ("Started / ended (UTC)", timestamp(row["started_unix_ms"])
              + " / " + timestamp(row["ended_unix_ms"])),
            ("Session", short(row["session"])),
            ("Actual model / provider", value(row["observed_model"])
             + " / " + value(row["observed_provider"])),
            ("Configured route (not serving identity)", value(row["configured_model"])
             + " / " + value(row["configured_provider"])),
            ("Local report record", context.get("local_report_publication")),
            ("Tokens / cost (observed steps)", categories(row["totals"])),
        ]))
        if row["steps"]:
            lines.append(grid("Steps", ("Step", "Token categories"), [
                (short(step["identity"]),
                 f"in {value(step['input'])}; out {value(step['output'])}; "
                 f"reasoning {value(step['reasoning'])}; "
                 f"cache read {value(step['cache_read'])}; "
                 f"cache write {value(step['cache_write'])}") for step in row["steps"]
            ]))
        if row["tools"]:
            lines.append(grid("Tool details", ("Tool / status", "Time"), [
                (f"{value(tool['name'])} / {tool['status']}",
                 duration(tool["duration_ms"])) for tool in row["tools"]
            ]))
        if row["steps_partial"] or row["tools_partial"]:
            lines.append("Attempt details partial (first 10 steps/tools); "
                         "measurements include all rows.")
    page = observation["page"]
    if page["partial"]:
        lines.append(grid("Partial attempt details", ("Field", "Value"), [
            ("Offset", page["offset"]), ("Next --offset", page["next_offset"]),
            ("Totals", "All retained rows; pages are separate live snapshots"),
        ]))
    return rendered()


def _inspect_daemon(env_file: Path, args) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
        payload = {
            "object_type": args.object_type,
            "object_id": getattr(args, "object_id", None),
        }
        if args.object_type == "telemetry":
            from devlegate.telemetry_inspection import validate_selector

            try:
                validate_selector(
                    args.telemetry_scope, getattr(args, "object_id", None),
                    args.limit, args.offset,
                )
            except ValueError as error:
                raise DevlegateError(str(error)) from error
            payload = {"object_type": "telemetry", "scope": args.telemetry_scope,
                       "identity": getattr(args, "object_id", None),
                       "limit": args.limit, "offset": args.offset}
        if getattr(args, "prompt", False):
            payload["include_prompt"] = True
        if getattr(args, "exact", False):
            payload["exact"] = True
        if args.object_type == "service":
            payload = {"object_type": "service", "request_id": args.request_id}
            try:
                validate_request_id(args.request_id)
            except IPCProtocolError as error:
                raise DevlegateError(str(error)) from error
        try:
            result = request(locator.socket_path, "inspect", payload)
        except IPCClientError as error:
            if args.object_type == "telemetry" and not error.application:
                from devlegate.telemetry_inspection import inspect_telemetry

                result = inspect_telemetry(
                    locator.state_dir, locator.state_key, args.telemetry_scope,
                    getattr(args, "object_id", None), args.limit, args.offset,
                )
            elif args.object_type != "service" or error.application:
                raise
            else:
                result = {
                    "schema": "devlegate.inspect-request.v1", "object_type": "service",
                    "request_id": args.request_id,
                    "receipt": SQLiteRuntimeStore(
                        locator.state_dir, locator.state_key,
                    ).observe_request_receipt(args.request_id),
                    "live_progress": {"state": "unavailable"},
                    "samples_atomic": False, "informational": True,
                    "mutation_authorized": False,
                }
    except (RuntimeLocatorError, IPCClientError) as error:
        raise DevlegateError(str(error)) from error
    if args.output_format != "table":
        emit(result, args.output_format, "")
        return 0
    if args.object_type == "telemetry":
        text = _render_telemetry_inspection(result)
    elif args.object_type == "ticket" and isinstance(result.get("observation"), dict):
        text = _render_ticket_inspection(result)
    elif (args.object_type == "execution"
          and isinstance(result.get("observation"), dict)):
        text = _render_execution_inspection(result)
    elif (args.object_type == "workspace"
          and isinstance(result.get("observation"), dict)):
        text = _render_workspace_inspection(result)
    elif args.object_type == "service":
        text = _render_request_inspection(result)
    else:
        rows = [(key, json.dumps(value, sort_keys=True))
                for key, value in result.items()]
        text = render_grid("Read-only inspection", ("Field", "Observation"), rows)
    emit(result, args.output_format, text)
    return 0


def _reset_daemon(env_file: Path, args) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
        result = _mutation_request(
            locator.socket_path, "reset", {"ticket_id": args.ticket_id},
            env_file=env_file,
        )
    except (RuntimeLocatorError, IPCClientError) as error:
        raise DevlegateError(str(error)) from error
    emit(
        result, args.output_format,
        f"reset {args.ticket_id}: {result['status']}"
        + (f"; {result['reason']}" if result.get("reason") else ""),
    )
    return 0


def _drop_daemon(env_file: Path, ticket_id: str | None, output_format: str) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error
    if ticket_id is None and not _interactive_terminal():
        raise DevlegateError(
            "interactive drop requires a terminal; specify a ticket ID:\n"
            "devlegate drop <ticket-id>"
        )
    if ticket_id is None and output_format != "table":
        raise DevlegateError(
            "machine-readable drop requires a ticket ID; "
            "specify devlegate drop <ticket-id>"
        )
    if ticket_id is not None and not ticket_id:
        raise DevlegateError("drop ticket ID must be non-empty")
    try:
        if not locator.daemon_authority_present():
            raise DevlegateError(
                "service is not running for this checkout; run `devlegate start`"
            )
        candidates = decode_drop_candidates(
            request(locator.socket_path, "drop-candidates")
        )
        if ticket_id is None:
            if not candidates:
                raise DevlegateError("no current executions are droppable")
            selected = _select_candidate(
                candidates, "Drop candidates", "invalid drop selection"
            )
            if selected is None:
                return 0
        else:
            selected = next(
                (candidate for candidate in candidates if candidate["id"] == ticket_id),
                None,
            )
            if selected is None:
                raise DevlegateError(f"ticket {ticket_id} is not currently droppable")
        ticket_id = selected["id"]
        execution_id = selected["execution_id"]
        result = _mutation_request(
            locator.socket_path,
            "drop",
            {"ticket_id": ticket_id, "execution_id": execution_id},
            env_file=env_file,
        )
        decode_drop_ack(result, ticket_id, execution_id)
    except IPCClientError as error:
        raise DevlegateError(str(error)) from error
    result = {
        "result": "dropped",
        "ticket_id": ticket_id,
        "execution_id": execution_id,
    }
    emit(result, output_format, f"drop accepted: {ticket_id}")
    return 0


def _abandonment_recover_daemon(env_file, ticket_id, execution_id, observed_head,
                                terminate, output_format):
    try:
        locator = RuntimeLocator.from_env(env_file)
        if not locator.daemon_authority_present():
            raise DevlegateError("start the service before abandonment recovery")
        result = _mutation_request(locator.socket_path, "abandonment-recover", {
            "ticket_id": ticket_id, "execution_id": execution_id,
            "observed_head": observed_head, "terminate": terminate,
        }, env_file=env_file)
    except (RuntimeLocatorError, IPCClientError) as error:
        raise DevlegateError(str(error)) from error
    expected = {"accepted": True, "ticket_id": ticket_id,
                "execution_id": execution_id, "observed_head": observed_head}
    if result != expected:
        raise DevlegateError("invalid abandonment recovery acknowledgement")
    emit(result, output_format, f"abandonment recovery accepted: {ticket_id}")
    return 0


def _reconciliation_decision(
    env_file: Path, args: argparse.Namespace,
) -> int:
    ticket_id = args.ticket_id
    identity = {"ticket_id": ticket_id}
    try:
        locator = RuntimeLocator.from_env(env_file)
        if not locator.daemon_authority_present():
            raise DevlegateError(
                "service is not running for this checkout; run `devlegate start`"
            )
        if args.reconcile_command == "resolve":
            from devlegate.execution_workspace import ExecutionWorkspaceError
            from devlegate.implementation_transfer import source_resolution_digest

            path = Path(args.candidate).absolute()
            try:
                digest = source_resolution_digest(path)
            except (OSError, ExecutionWorkspaceError) as error:
                raise DevlegateError(str(error)) from error
            payload = {**identity, "candidate": str(path), "candidate_digest": digest}
        else:
            identity.update(execution_id=args.execution, to=args.to)
            payload = identity
        result = _mutation_request(
            locator.socket_path, f"reconcile-{args.reconcile_command}",
            payload,
            env_file=env_file,
        )
        if (result.get("accepted") is not True
                or result != {"accepted": True, **identity}):
            raise DevlegateError(
                "service returned an invalid reconciliation acknowledgement"
            )
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error
    except IPCClientError as error:
        raise DevlegateError(str(error)) from error
    emit(
        {"result": "accepted", **identity},
        args.output_format,
        f"reconciliation decision recorded: {ticket_id}; see status for progress",
    )
    return 0


def _reconcile_control(
    env_file: Path, from_head: str, to_head: str, output_format: str
) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
        if not locator.daemon_authority_present():
            raise DevlegateError(
                "service is not running for this checkout; run `devlegate start`"
            )
        result = _mutation_request(
            locator.socket_path,
            "reconcile-control",
            {"from": from_head, "to": to_head},
            env_file=env_file,
        )
        decode_reconcile_control_ack(result, from_head, to_head)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error
    except IPCClientError as error:
        raise DevlegateError(str(error)) from error
    result = {"result": "accepted", "from": from_head, "to": to_head}
    emit(
        result,
        output_format,
        f"control reconciliation accepted: {from_head} -> {to_head}",
    )
    return 0


def _matching_lifecycle_receipt(
    locator: RuntimeLocator,
    request_id: str,
    instance_id: str,
    action: str,
    state: str,
) -> dict[str, object] | None:
    receipt = read_lifecycle_receipt(
        locator, instance_id=instance_id, request_id=request_id,
    )
    if receipt is None:
        return None
    if (
        receipt.get("request_id") == request_id
        and receipt.get("instance_id") == instance_id
        and receipt.get("action") == action
        and receipt.get("state") == state
    ):
        return receipt
    return None


def _wait_for_service_stop(
    locator: RuntimeLocator, request_id: str, instance_id: str,
) -> None:
    deadline = None
    while True:
        owned = locator.daemon_authority_present()
        failed = _matching_lifecycle_receipt(
            locator, request_id, instance_id, "stop", "failed",
        )
        if failed is not None:
            detail = failed.get("error", "unknown error")
            raise DevlegateError(f"service stop blocked: {detail}")
        completed = _matching_lifecycle_receipt(
            locator, request_id, instance_id, "stop", "completed",
        )
        if completed is not None and not owned:
            return
        if completed is not None or not owned:
            if deadline is None:
                deadline = time.monotonic() + 10
            if time.monotonic() >= deadline:
                if owned:
                    raise DevlegateError(
                        "service authority remains after stop retirement"
                    )
                raise DevlegateError(
                    "service authority disappeared without stop completion; "
                    "worker retirement is uncertain"
                )
        time.sleep(0.05)


@dataclasses.dataclass(frozen=True)
class ManagedSystemdOwner:
    """The verified managed systemd unit and the manager's observed authority."""

    supervisor: SystemdSupervisor
    unit: str
    state: dict[str, str]


def _wait_for_service_restart(
    locator: RuntimeLocator, request_id: str, old_instance: str,
    *, manager: ManagedSystemdOwner | None = None,
) -> None:
    readiness_deadline: float | None = None
    while True:
        failed = _matching_lifecycle_receipt(
            locator, request_id, old_instance, "restart", "failed",
        )
        if failed is not None:
            raise DevlegateError(
                f"restart replacement failed: {failed.get('error', 'unknown error')}"
            )
        handoff = _matching_lifecycle_receipt(
            locator, request_id, old_instance, "restart", "handoff"
        )
        completed = _matching_lifecycle_receipt(
            locator, request_id, old_instance, "restart",
            "completed" if manager is None else "retired",
        )
        if handoff is not None or completed is not None:
            if readiness_deadline is None:
                readiness_deadline = time.monotonic() + 10
        elif not locator.daemon_authority_present():
            failed = _matching_lifecycle_receipt(
                locator, request_id, old_instance, "restart", "failed",
            )
            if failed is not None:
                raise DevlegateError(
                    "restart replacement failed: "
                    f"{failed.get('error', 'unknown error')}"
                )
            raise DevlegateError(
                "service authority disappeared without restart handoff completion"
            )
        if manager is None and not locator.daemon_authority_present():
            raise DevlegateError("restart service authority was lost")
        try:
            response = request(locator.socket_path, "ping")
        except IPCClientError:
            if (
                readiness_deadline is not None
                and time.monotonic() >= readiness_deadline
            ):
                raise DevlegateError(
                    "replacement service did not become ready; "
                    f"receipt={read_lifecycle_receipt(locator)!r}"
                )
            time.sleep(0.05)
            continue
        if (
            response.get("service") == "devlegate"
            and isinstance(response.get("instance_id"), str)
            and response["instance_id"] != old_instance
            and response.get("ready") is True
            and completed is not None
        ):
            if manager is None:
                if response["instance_id"] == completed.get("replacement_instance_id"):
                    return
            else:
                fields = manager.supervisor.lifecycle_state(manager.unit)
                if (
                    fields["ActiveState"] == "active"
                    and fields["MainPID"] == str(response.get("pid"))
                    and fields["Job"] in {"", "0"}
                ):
                    identity = loaded_unit_identity(
                        locator, manager.supervisor.unit_directory,
                        manager.unit, fields, pid=response.get("pid"),
                    )
                    if identity is None:
                        raise SystemdSupervisorError(
                            "systemd replacement owner identity is not verified"
                        )
                    if locator.daemon_authority_present():
                        return
        if readiness_deadline is not None and time.monotonic() >= readiness_deadline:
            raise DevlegateError(
                "replacement service did not become ready; "
                f"receipt={read_lifecycle_receipt(locator)!r}"
            )
        time.sleep(0.05)


def _host_installation(*, required: bool = True) -> HostInstallation | None:
    try:
        installation = read_installation()
    except HostInstallationError as error:
        raise DevlegateError(str(error)) from error
    if installation is None and required:
        raise DevlegateError(
            "Devlegate host is not installed; run `devlegate host install "
            "--supervisor internal` or `--supervisor systemd`"
        )
    return installation


def _host_installation_locked(*, required: bool = True) -> HostInstallation | None:
    try:
        installation = read_installation_locked()
    except HostInstallationError as error:
        raise DevlegateError(str(error)) from error
    if installation is None and required:
        raise DevlegateError(
            "Devlegate host is not installed; run `devlegate host install "
            "--supervisor internal` or `--supervisor systemd`"
        )
    return installation


def _managed_systemd_owner(locator: RuntimeLocator) -> ManagedSystemdOwner | None:
    supervisor = SystemdSupervisor()
    try:
        store = SQLiteRuntimeStore(locator.state_dir, locator.state_key)
        authority = store.supervision_authority()
        name = (
            authority["unit_name"]
            if authority is not None and authority.get("authority") == "systemd"
            else None
        )
        if name is None:
            existing = supervisor.managed_unit_for(locator)
            name = existing.name if existing is not None else None
        if name is None or not supervisor.inspect(
            locator, name=name, allow_legacy=authority is not None,
        ):
            return None
        state = supervisor.lifecycle_state(name)
        owner_state = _managed_owner_state(state)
        if owner_state == "idle" and locator.daemon_authority_present():
            return None
        if owner_state == "uncertain":
            raise DevlegateError(
                f"systemd manager authority for {name} is uncertain"
            )
        fragment = state.get("FragmentPath")
        expected = unit_path(locator, supervisor.unit_directory, name=name)
        transient = transient_unit_path(name)
        if fragment and Path(fragment) != expected and (
            transient is None or Path(fragment) != transient
        ):
            raise DevlegateError(
                f"systemd manager authority for {name} points at {fragment}"
            )
        if (
            owner_state == "live"
            and loaded_unit_identity(
                locator, supervisor.unit_directory, name, state,
            ) is None
        ):
            raise DevlegateError(
                f"systemd manager authority for {name} is not a verified live unit"
            )
    except (RuntimeStoreError, SystemdSupervisorError) as error:
        raise DevlegateError(str(error)) from error
    return ManagedSystemdOwner(supervisor, name, state)


def _managed_lifecycle_recipient(
    locator: RuntimeLocator, owner: ManagedSystemdOwner,
) -> dict[str, object]:
    try:
        response = request(locator.socket_path, "ping")
    except IPCClientError as error:
        raise DevlegateError(str(error)) from error
    pid = response.get("pid")
    instance_id = response.get("instance_id")
    if (
        response.get("service") != "devlegate"
        or response.get("protocol_version") != 1
        or not isinstance(instance_id, str)
        or not instance_id
        or type(pid) is not int
    ):
        raise DevlegateError("managed service owner IPC identity is invalid")
    if owner.state["MainPID"] != str(pid):
        raise DevlegateError("managed unit is not the live service owner")
    return {"expected_instance_id": instance_id, "expected_pid": pid}


def _force_payload_rejected(error: IPCClientError) -> bool:
    """Identify the old daemon response for the newly added force field."""
    return error.code == "invalid_request" and (
        "payload fields are invalid" in str(error)
    )


def _supervision_store(target: ProjectTarget) -> SQLiteRuntimeStore:
    store = SQLiteRuntimeStore(target.locator.state_dir, target.locator.state_key)
    try:
        store.probe()
    except RuntimeStoreError as error:
        raise DevlegateError(str(error)) from error
    return store


def _systemd_authority_established(
    target: ProjectTarget, supervisor: SystemdSupervisor | None = None, *,
    store: SQLiteRuntimeStore | None = None,
) -> tuple[SQLiteRuntimeStore, bool]:
    store = store or _supervision_store(target)
    try:
        authority = store.supervision_authority()
    except RuntimeStoreError as error:
        raise DevlegateError(str(error)) from error
    current = supervisor or SystemdSupervisor()
    if authority is not None:
        expected = {
            "authority": "systemd",
            "state_key": target.locator.state_key,
            "env_file": str(target.env_file.resolve()),
            "repository": str(target.repo.resolve()),
        }
        if any(authority.get(key) != value for key, value in expected.items()):
            raise DevlegateError(
                "persisted systemd authority does not match the selected project"
            )
        try:
            unit_path(
                target.locator,
                getattr(current, "unit_directory", None),
                name=authority["unit_name"],
            )
            if current.inspect(
                target.locator,
                env_file=target.env_file,
                name=authority["unit_name"],
                allow_legacy=True,
            ):
                return store, True
        except SystemdSupervisorError as error:
            raise DevlegateError(str(error)) from error
        return store, True
    finder = getattr(current, "managed_unit_for", None)
    if finder is None:
        try:
            if current.inspect(target.locator, env_file=target.env_file):
                return store, True
        except SystemdSupervisorError as error:
            raise DevlegateError(str(error)) from error
        existing = None
    else:
        try:
            existing = finder(target.locator)
        except SystemdSupervisorError as error:
            raise DevlegateError(str(error)) from error
    if existing is None:
        preferred = unit_path(target.locator, getattr(current, "unit_directory", None))
        if preferred.exists():
            try:
                current.inspect(
                    target.locator,
                    env_file=target.env_file,
                    name=preferred.name,
                    allow_legacy=False,
                )
            except SystemdSupervisorError as error:
                raise DevlegateError(str(error)) from error
            existing = preferred
    if existing is not None:
        try:
            current.inspect(
                target.locator,
                env_file=target.env_file,
                name=existing.name,
                allow_legacy=False,
            )
        except SystemdSupervisorError as error:
            raise DevlegateError(str(error)) from error
        return store, True
    return store, False


def _known_systemd_name(
    target: ProjectTarget, supervisor: SystemdSupervisor, store: SQLiteRuntimeStore
) -> str | None:
    try:
        authority = store.supervision_authority()
        if authority is not None and authority.get("authority") == "systemd":
            return authority["unit_name"]
        finder = getattr(supervisor, "managed_unit_for", None)
        if finder is None:
            return unit_name(target.locator)
        existing = finder(target.locator)
    except (RuntimeStoreError, SystemdSupervisorError) as error:
        raise DevlegateError(str(error)) from error
    return existing.name if existing is not None else None


def _managed_owner_state(fields: dict[str, str]) -> str:
    """Classify the manager's authority before any lifecycle submission."""
    if fields["Job"] not in {"", "0"}:
        return "busy"
    if fields["ActiveState"] in {"active", "activating", "deactivating", "reloading"}:
        return "live"
    if fields["MainPID"] != "0":
        return "uncertain"
    return "idle"


def _manager_only_restart_proven(
    locator: RuntimeLocator, owner: ManagedSystemdOwner,
) -> bool:
    """Prove a quiescent exact unit is the only possible restart owner."""
    if locator.daemon_authority_present() or locator.socket_path.exists():
        return False
    try:
        fields = owner.supervisor.observe_unit(owner.unit)
    except SystemdSupervisorError as error:
        raise DevlegateError(
            f"managed restart owner identity is uncertain: {error}"
        ) from error
    return (
        fields.get("ActiveState") in {"inactive", "failed"}
        and fields.get("MainPID") == "0"
        and fields.get("Job") in {"", "0"}
        and loaded_unit_identity(
            locator, owner.supervisor.unit_directory, owner.unit, fields,
        ) == "installed"
    )


def _wait_for_manager_owned_ready(
    locator: RuntimeLocator, owner: ManagedSystemdOwner,
) -> None:
    deadline = time.monotonic() + 15
    while True:
        try:
            response = request(locator.socket_path, "ping", timeout=0.5)
        except IPCClientError:
            response = None
        if (
            isinstance(response, dict)
            and response.get("service") == "devlegate"
            and response.get("ready") is True
            and isinstance(response.get("instance_id"), str)
            and response["instance_id"]
        ):
            fields = owner.supervisor.lifecycle_state(owner.unit)
            if (
                fields["ActiveState"] == "active"
                and fields["MainPID"] == str(response.get("pid"))
                and fields["Job"] in {"", "0"}
            ):
                identity = loaded_unit_identity(
                    locator, owner.supervisor.unit_directory,
                    owner.unit, fields, pid=response.get("pid"),
                )
                if identity is None:
                    raise SystemdSupervisorError(
                        "systemd replacement owner identity is not verified"
                    )
                if locator.daemon_authority_present():
                    return
        if time.monotonic() >= deadline:
            raise DevlegateError("managed restart readiness is unproven")
        time.sleep(0.05)


def _restart_managed_owner(
    locator: RuntimeLocator, owner: ManagedSystemdOwner, *, force: bool,
) -> None:
    state = _managed_owner_state(owner.state)
    if state == "idle":
        if not _manager_only_restart_proven(locator, owner):
            raise DevlegateError(
                "managed service owner is not proved quiescent; restart refused"
            )
        try:
            owner.supervisor.restart(locator, name=owner.unit)
        except SystemdSupervisorError as error:
            raise DevlegateError(
                f"managed restart outcome uncertain: {error}"
            ) from error
        _wait_for_manager_owned_ready(locator, owner)
        return
    if state != "live":
        raise DevlegateError(
            f"managed service owner state is {state}; restart refused"
        )
    if locator.daemon_authority_present() or locator.socket_path.exists():
        recipient = _managed_lifecycle_recipient(locator, owner)
        response = _request_lifecycle(
            locator, "restart", force=force, recipient=recipient,
        )
        request_id, instance_id = _lifecycle_identity(response, "restart")
        try:
            _wait_for_service_restart(locator, request_id, instance_id, manager=owner)
        except SystemdSupervisorError as error:
            raise DevlegateError(
                f"service restart admitted ({request_id}); "
                f"systemd outcome uncertain: {error}"
            ) from error
        return
    raise DevlegateError(
        "managed service owner IPC is unavailable; retirement is unproven"
    )


def _lifecycle_service(
    env_file: Path, output_format: str, intent: str, *, force: bool = False
) -> int:
    try:
        locator = RuntimeLocator.from_env(env_file)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error
    owner = _managed_systemd_owner(locator)
    if owner is not None:
        request_id: str | None = None
        try:
            if intent == "restart":
                _restart_managed_owner(locator, owner, force=force)
            else:
                recipient = _managed_lifecycle_recipient(locator, owner)
                response = _request_lifecycle(
                    locator, "stop", force=force, recipient=recipient,
                )
                request_id, instance_id = _lifecycle_identity(response, "stop")
                _submit_systemd_stop(locator, owner, request_id, instance_id, response)
                if _announce_pending_stop(response, force=force):
                    return 0
                _wait_for_service_stop(locator, request_id, instance_id)
                owner.supervisor.wait_stopped(owner.unit)
        except SystemdSupervisorError as error:
            admission = "" if request_id is None else f" admitted ({request_id});"
            raise DevlegateError(
                f"service {intent}{admission} systemd outcome uncertain: {error}"
            ) from error
    elif not locator.daemon_authority_present():
        raise DevlegateError("service is not running")
    elif intent == "stop":
        response = _stop_runtime(locator, force=force)
        if _announce_pending_stop(response, force=force):
            return 0
    else:
        response = _request_lifecycle(locator, intent, force=force)
        request_id, instance_id = _lifecycle_identity(response, intent)
        _wait_for_service_restart(locator, request_id, instance_id)
    if intent == "stop":
        print("service stopped")
    else:
        result = {"result": "restarted", "service": "devlegate", "action": intent}
        emit(result, output_format, "service restarted")
    return 0


def _submit_systemd_stop(
    locator: RuntimeLocator, owner: ManagedSystemdOwner, request_id: str,
    instance_id: str, response: dict[str, object],
) -> None:
    def settled() -> bool:
        return read_lifecycle_receipt(
            locator, instance_id=instance_id, request_id=request_id,
        ) is not None

    if settled():
        return
    fields = owner.supervisor.lifecycle_state(owner.unit)
    if settled():
        return  # The owner may have retired during the manager read.
    if fields["MainPID"] != str(response.get("pid")):
        raise SystemdSupervisorError("systemd owner identity changed before stop")
    if loaded_unit_identity(
        locator, owner.supervisor.unit_directory, owner.unit, fields,
        pid=response.get("pid"),
    ) is None:
        raise SystemdSupervisorError("systemd live unit identity is not verified")
    if fields["ActiveState"] != "deactivating":
        owner.supervisor.stop(locator, name=owner.unit)


def _stop_runtime(locator: RuntimeLocator, *, force: bool = False) -> dict[str, object]:
    response = _request_lifecycle(locator, "stop", force=force)
    request_id, instance_id = _lifecycle_identity(response, "stop")
    if not _draining_workers(response) or force:
        _wait_for_service_stop(locator, request_id, instance_id)
    return response


def _request_lifecycle(
    locator: RuntimeLocator, action: str, *, force: bool,
    recipient: dict[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = dict(recipient or {})
    if force:
        payload["force"] = True
    try:
        return _mutation_request(
            locator.socket_path,
            action,
            payload=payload,
            request_id=uuid.uuid4().hex,
        )
    except IPCClientError as error:
        if error.code == "recipient_mismatch":
            raise DevlegateError(
                f"managed {action} refused: service owner changed before admission"
            ) from error
        if force and _force_payload_rejected(error):
            raise DevlegateError(
                f"forced {action} is unsupported by the running service; "
                "the installed CLI and daemon protocol versions differ"
            ) from error
        raise DevlegateError(str(error)) from error


def _lifecycle_identity(response: dict[str, object], action: str) -> tuple[str, str]:
    if not isinstance(response, dict) or response.get("accepted") is not True:
        raise DevlegateError(f"service IPC returned invalid {action} acknowledgement")
    instance_id = response.get("instance_id")
    if not isinstance(instance_id, str) or not instance_id:
        raise DevlegateError("service IPC returned no service instance identity")
    authoritative_request_id = response.get("request_id")
    if not isinstance(authoritative_request_id, str) or not authoritative_request_id:
        raise DevlegateError(
            "service IPC returned no authoritative lifecycle request identity"
        )
    return authoritative_request_id, instance_id


def _draining_workers(response: dict[str, object]) -> int:
    workers = response.get("workers")
    return workers.get("active", 0) if isinstance(workers, dict) else 0


def _announce_pending_stop(response: dict[str, object], *, force: bool) -> bool:
    active = _draining_workers(response)
    if active and not force:
        print(f"stop requested; will stop at checkpoint ({active} worker active)")
        return True
    return False


def _stop_service(env_file: Path, force: bool | str = False) -> int:
    return _lifecycle_service(env_file, "table", "stop", force=force is True)


def _restart_service(
    env_file: Path, _output_format: str | None = None, *, force: bool = False
) -> int:
    return _lifecycle_service(env_file, "table", "restart", force=force)


def _healthy_service(env_file: Path) -> dict[str, object] | None:
    locator = RuntimeLocator.from_env(env_file)
    if not locator.daemon_authority_present():
        return None
    try:
        response = request(locator.socket_path, "ping")
    except IPCClientError as error:
        raise DevlegateError(
            "service authority exists but its IPC endpoint is unavailable"
        ) from error
    if response.get("service") != "devlegate" or response.get("protocol_version") != 1:
        raise DevlegateError("service authority exists but its IPC health is invalid")
    return response


def _warn_service_version_mismatch(response: dict[str, object]) -> None:
    service_version = _service_metadata(response)["version"]
    if service_version == "unknown" or service_version == __version__:
        return
    print(
        f"Warning: the running service uses Devlegate {service_version}; "
        f"the current client is {__version__}.\n"
        "Stop and start the service to load the current Devlegate version."
    )


def _startup_fd() -> int | None:
    value = os.environ.get("DEVLEGATE_STARTUP_FD")
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _host_mode() -> HostingMode:
    value = os.environ.get("DEVLEGATE_HOST_MODE")
    if value is None:
        return HostingMode.DIRECT
    try:
        return HostingMode(value)
    except ValueError as error:
        raise DevlegateError(f"unsupported hosting mode: {value}") from error


def _project_target(
    *, alias: str | None, env_file: Path | None, required: bool = True
) -> ProjectTarget | None:
    registry = ProjectRegistry()
    try:
        if alias is not None:
            return registry.target_for_alias(alias)
        selected_env = env_file or Path.cwd() / ".env"
        registered_alias = registry.alias_for_env(selected_env)
        if registered_alias is None:
            if required:
                raise ProjectRegistryError(
                    "project is not registered; assign an alias with "
                    "`devlegate project alias <name> [path]`"
                )
            return None
        return registry.target_for_alias(registered_alias)
    except (ProjectRegistryError, RuntimeLocatorError) as error:
        raise DevlegateError(str(error)) from error


def _validate_registered_projects(registry: ProjectRegistry) -> None:
    try:
        aliases = sorted(registry.projects())
        targets = [registry.target_for_alias(alias) for alias in aliases]
    except (ProjectRegistryError, RuntimeLocatorError) as error:
        raise DevlegateError(
            f"cannot validate registered project inventory: {error}"
        ) from error
    active = [
        target.alias for target in targets if target.locator.daemon_authority_present()
    ]
    if active:
        formatted = ", ".join(f"@{alias}" for alias in active)
        raise DevlegateError(
            "cannot install host supervision while projects are active: "
            f"{formatted}; stop them first"
        )


def _install_host(args: argparse.Namespace) -> int:
    path = installation_path()
    requested = HostInstallation(args.supervisor)
    registry = ProjectRegistry()
    # Cross-resource mutations acquire the host lock before the registry lock.
    with installation_lock(exclusive=True, path=path):
        current = _host_installation_locked(required=False)
        if current is not None:
            if current.supervisor != requested.supervisor:
                raise DevlegateError(
                    "Devlegate host is already installed with "
                    f"{current.supervisor} supervision; uninstall it before "
                    f"installing {requested.supervisor} supervision"
                )
            result = {
                "result": "already_installed",
                "supervisor": current.supervisor,
                "installation_file": str(path),
            }
            emit(
                result,
                args.output_format,
                "Devlegate host is already installed with "
                f"{current.supervisor} supervision.",
            )
            return 0
    if requested.supervisor == "systemd":
        try:
            SystemdSupervisor().probe_user_manager()
        except SystemdSupervisorError as error:
            raise DevlegateError(str(error)) from error
    with installation_lock(exclusive=True, path=path):
        current = _host_installation_locked(required=False)
        if current is not None:
            if current.supervisor != requested.supervisor:
                raise DevlegateError(
                    "Devlegate host is already installed with "
                    f"{current.supervisor} supervision; uninstall it before "
                    f"installing {requested.supervisor} supervision"
                )
            result = {
                "result": "already_installed",
                "supervisor": current.supervisor,
                "installation_file": str(path),
            }
            emit(
                result,
                args.output_format,
                "Devlegate host is already installed with "
                f"{current.supervisor} supervision.",
            )
            return 0
        _validate_registered_projects(registry)
        try:
            write_installation(path, requested)
        except HostInstallationError as error:
            raise DevlegateError(str(error)) from error
    result = {
        "result": "installed",
        "supervisor": requested.supervisor,
        "installation_file": str(path),
    }
    emit(
        result,
        args.output_format,
        f"Devlegate host installed with {requested.supervisor} supervision.",
    )
    return 0


def _uninstall_host(args: argparse.Namespace) -> int:
    path = installation_path()
    registry = ProjectRegistry()
    with installation_lock(exclusive=True, path=path):
        current = _host_installation_locked(required=False)
        try:
            projects = registry.projects()
            residual = managed_unit_paths()
        except (ProjectRegistryError, SystemdSupervisorError) as error:
            raise DevlegateError(str(error)) from error
        if projects:
            aliases = ", ".join(f"@{alias}" for alias in sorted(projects))
            raise DevlegateError(
                "cannot uninstall Devlegate host integration while projects "
                f"are registered: {aliases}; decommission them with "
                "`devlegate project remove @ALIAS`"
            )
        if residual:
            names = ", ".join(str(item) for item in residual)
            raise DevlegateError(
                "cannot uninstall Devlegate host integration; residual managed "
                f"systemd units remain: {names}"
            )
        try:
            remove_installation(path)
        except HostInstallationError as error:
            if current is not None:
                try:
                    write_installation(path, current)
                except HostInstallationError:
                    pass
            raise DevlegateError(str(error)) from error
    result = {
        "result": "removed",
        "host_integration_removed": True,
        "software_removed": False,
        "project_data_preserved": True,
    }
    emit(
        result,
        args.output_format,
        "Devlegate host integration removed; software package/artifact "
        "remains installed.",
    )
    return 0


def _init_target(alias: str) -> tuple[str, Path, Path]:
    try:
        validate_alias(alias)
        repo = repository_root()
        if repo != Path.cwd().resolve():
            raise ProjectRegistryError(
                f"run devlegate init {alias} from repository root: {repo}"
            )
        env = repo / ".env"
        registry = ProjectRegistry()
        projects = registry.projects()
        existing = projects.get(alias)
        if existing is not None:
            raise ProjectRegistryError(
                f"project alias @{alias} is already registered for {existing}"
            )
        for registered_alias, registered_env in projects.items():
            if registered_alias == alias:
                continue
            registered_path = canonical_env_path(Path(registered_env))
            if registered_path == env:
                raise ProjectRegistryError(
                    f"project is already registered as @{registered_alias}"
                )
            if not registered_path.is_file():
                continue
            try:
                registered_repo = repository_root(registered_path.parent)
            except RuntimeLocatorError:
                continue
            if registered_repo == repo:
                raise ProjectRegistryError(
                    "repository is already registered as "
                    f"@{registered_alias}; canonical configuration is "
                    f"{repo / '.env'}"
                )
        return alias, env, repo
    except (ProjectRegistryError, RuntimeLocatorError) as error:
        raise DevlegateError(str(error)) from error


def _project_path(path: Path | None) -> Path:
    selected = path or Path.cwd()
    if selected.is_dir():
        try:
            return repository_root(selected) / ".env"
        except RuntimeLocatorError as error:
            raise ProjectRegistryError(str(error)) from error
    return canonical_env_path(selected)


def _project_list_unit(env: str) -> str:
    path = canonical_env_path(Path(env))
    if not path.is_file():
        return "-"
    try:
        locator = RuntimeLocator.from_env(path)
        authority = SQLiteRuntimeStore(
            locator.state_dir, locator.state_key
        ).supervision_authority()
    except (RuntimeLocatorError, RuntimeStoreError):
        return "-"
    if authority is None or authority.get("authority") != "systemd":
        return "-"
    return authority.get("unit_name", "-")


def _remove_project(args: argparse.Namespace) -> int:
    if not args.alias.startswith("@"):
        raise DevlegateError("project remove requires @ALIAS")
    alias = args.alias.removeprefix("@")
    registry = ProjectRegistry()
    try:
        target = registry.target_for_alias(alias)
        supervisor = SystemdSupervisor()
        store, systemd_authority = _systemd_authority_established(target, supervisor)
        unit = _known_systemd_name(target, supervisor, store)
        managed_unit = (
            supervisor.inspect(target.locator, env_file=target.env_file, name=unit)
            if unit is not None
            else False
        )
        supervisor_removed = False
        if systemd_authority:
            supervisor.remove(target.locator, env_file=target.env_file, name=unit)
            supervisor_removed = True
        elif target.locator.daemon_authority_present():
            if managed_unit and supervisor.status(target.locator, name=unit):
                supervisor.remove(target.locator, env_file=target.env_file, name=unit)
                supervisor_removed = True
            else:
                _stop_runtime(target.locator)
        if target.locator.daemon_authority_present():
            raise DevlegateError(
                f"cannot decommission @{alias}: service authority remains"
            )
        if managed_unit and not supervisor_removed:
            supervisor.remove(target.locator, env_file=target.env_file, name=unit)
            supervisor_removed = True
        if unit is not None and supervisor.inspect(target.locator, name=unit):
            raise DevlegateError(
                f"cannot decommission @{alias}: systemd unit remains registered"
            )
        if systemd_authority:
            try:
                store.clear_systemd_authority()
            except RuntimeStoreError as error:
                raise DevlegateError(str(error)) from error
        with installation_lock(exclusive=True):
            registry.unregister(alias, expected_env=target.env_file)
    except (ProjectRegistryError, SystemdSupervisorError) as error:
        raise DevlegateError(str(error)) from error
    value = {
        "result": "decommissioned",
        "alias": f"@{alias}",
        "env": str(target.env_file),
        "repo": str(target.repo),
        "runtime_stopped": True,
        "supervisor_removed": supervisor_removed,
        "project_data_preserved": True,
    }
    emit(
        value,
        args.output_format,
        f"removed @{alias} from this Devlegate installation; project data preserved",
    )
    return 0


def _project_command(args: argparse.Namespace) -> int:
    registry = ProjectRegistry()
    try:
        match args.project_action:
            case "list":
                projects = registry.projects()
                rows = [
                    {
                        "alias": alias,
                        "env": env,
                        "state": "ok" if Path(env).is_file() else "missing",
                        "unit": _project_list_unit(env),
                    }
                    for alias, env in sorted(projects.items())
                ]
                if args.output_format != "table":
                    emit({"projects": rows}, args.output_format, "")
                else:
                    print(
                        "ALIAS       ENV                                      "
                        "STATE   UNIT"
                    )
                    for row in rows:
                        print(
                            f"{row['alias']:<11} {row['env']:<40} "
                            f"{row['state']:<7} {row['unit']}"
                        )
                return 0
            case "resolve":
                if not args.alias.startswith("@"):
                    raise ProjectRegistryError("project resolve requires @ALIAS")
                alias = args.alias.removeprefix("@")
                target = registry.target_for_alias(alias)
                value = {
                    "alias": f"@{alias}",
                    "env": str(target.env_file),
                    "repo": str(target.repo),
                }
                emit(value, args.output_format, str(target.env_file))
                return 0
            case "identify":
                env = _project_path(args.path)
                alias = registry.alias_for_env(env)
                if alias is None:
                    raise ProjectRegistryError(f"project is not registered: {env}")
                emit(
                    {"alias": f"@{alias}", "env": str(env)},
                    args.output_format,
                    f"@{alias}",
                )
                return 0
            case "alias":
                target = registry.register(args.alias, _project_path(args.path))
                emit(
                    {
                        "alias": f"@{target.alias}",
                        "env": str(target.env_file),
                        "repo": str(target.repo),
                    },
                    args.output_format,
                    f"registered @{target.alias}: {target.env_file}",
                )
                return 0
            case "rename":
                with installation_lock(exclusive=True):
                    registry.rename(args.old_alias, args.new_alias)
                emit(
                    {"alias": f"@{args.new_alias}"},
                    args.output_format,
                    f"renamed @{args.old_alias} to @{args.new_alias}",
                )
                return 0
            case "remove":
                return _remove_project(args)
            case _:
                raise ProjectRegistryError("unsupported project command")
    except ProjectRegistryError as error:
        raise DevlegateError(str(error)) from error


def _systemd_readiness_report() -> Callable[[], None] | None:
    if (
        _host_mode() is HostingMode.EXTERNAL
        and os.environ.get("DEVLEGATE_REQUIRE_NOTIFY") == "1"
    ):
        return lambda: notify_ready(required=True)
    return None


def _selector_argv(
    argv: list[str], parser: argparse.ArgumentParser
) -> tuple[list[str], str | None]:
    values = list(argv)
    alias: str | None = None
    if values and values[0].startswith("@"):
        alias = values.pop(0)[1:]
        try:
            validate_alias(alias)
        except ProjectRegistryError as error:
            parser.error(str(error))
        if values and values[0] == "--env":
            parser.error("project selectors --env and @ALIAS are mutually exclusive")
    if values and values[0] == "--env":
        if len(values) < 2:
            parser.error("argument --env: expected one path")
        if len(values) > 2 and values[2].startswith("@"):
            parser.error("project selectors --env and @ALIAS are mutually exclusive")
    return values, alias


def _systemd_service_command(args: argparse.Namespace) -> int:
    try:
        if args.service_action in {"install", "start", "restart"}:
            _host_installation()
        target = _project_target(
            alias=getattr(args, "project_alias", None),
            env_file=args.service_env,
        )
        assert target is not None
        supervisor = SystemdSupervisor()
        store, _established = _systemd_authority_established(target, supervisor)
        unit = _known_systemd_name(target, supervisor, store)
        match args.service_action:
            case "install":
                path = supervisor.install(target.locator, target.env_file, name=unit)
                print(f"systemd user unit installed: {path}")
            case "remove":
                path = supervisor.remove(
                    target.locator, env_file=target.env_file, name=unit
                )
                print(f"systemd user unit removed: {path}")
            case "start":
                supervisor.start(target.locator, name=unit)
                print("Devlegate systemd service started.")
            case "stop":
                supervisor.stop(target.locator, name=unit)
                print("Devlegate systemd service stopped.")
            case "restart":
                supervisor.restart(target.locator, name=unit)
                print("Devlegate systemd service restarted.")
            case "status":
                active = supervisor.status(target.locator, name=unit)
                print("active" if active else "inactive")
                return 0 if active else 3
            case _:
                raise DevlegateError("unsupported systemd service action")
    except (RuntimeLocatorError, SystemdSupervisorError) as error:
        raise DevlegateError(str(error)) from error
    return 0


def _notify_startup_failure(error: BaseException) -> None:
    fd = _startup_fd()
    if fd is None:
        return
    try:
        os.write(fd, f"FAILED {error}\n".encode())
    except OSError:
        pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def _background_command(
    env_file: Path, launcher: LaunchCommand | None = None
) -> list[str]:
    return (launcher or product_launcher()).argv("--env", str(env_file), "foreground")


def _start_background(
    env_file: Path,
    *,
    launcher: LaunchCommand | None = None,
    cleanup_failed_start: bool = True,
) -> int:
    if not hosted_runtime_supported():
        raise DevlegateError(HOSTED_RUNTIME_ERROR)
    try:
        locator = RuntimeLocator.from_env(env_file)
        log_path = locator.service_log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error
    except OSError as error:
        raise DevlegateError(
            f"cannot prepare service log {log_path}: {error}"
        ) from error

    read_fd, write_fd = os.pipe()
    environment = {
        **os.environ,
        "DEVLEGATE_HOST_MODE": HostingMode.INTERNAL.value,
        "DEVLEGATE_STARTUP_FD": str(write_fd),
    }
    # The child uses the attached entry only as a process-hosting shim.
    command = _background_command(env_file, launcher)
    child: subprocess.Popen[bytes] | None = None
    try:
        with log_path.open("a", encoding="utf-8") as log:
            child = subprocess.Popen(
                command,
                cwd=locator.repo,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
                pass_fds=(write_fd,),
            )
    except OSError as error:
        os.close(read_fd)
        raise DevlegateError(f"cannot start background service: {error}") from error
    finally:
        os.close(write_fd)

    assert child is not None
    deadline = time.monotonic() + 10
    message = b""
    try:
        while time.monotonic() < deadline:
            remaining = max(0, deadline - time.monotonic())
            readable, _writeable, _exceptional = select.select(
                [read_fd], [], [], remaining
            )
            if readable:
                message += os.read(read_fd, 4096)
                if b"\n" in message:
                    break
            if child.poll() is not None:
                break
        line = message.splitlines()[0].decode("utf-8", "replace") if message else ""
        if line == "READY" and child.poll() is None:
            print(f"service started; log: {log_path}")
            return 0
        if cleanup_failed_start and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        detail = line.removeprefix("FAILED ") or "service exited before readiness"
        raise DevlegateError(f"service startup failed: {detail}; log: {log_path}")
    finally:
        os.close(read_fd)


def _start_systemd(target: ProjectTarget) -> int:
    supervisor = SystemdSupervisor()
    unit_path_value: Path | None = None
    needs_restart = False
    try:
        current_installation = _host_installation(required=False)
        if (
            current_installation is not None
            and current_installation.supervisor != "systemd"
        ):
            raise DevlegateError(
                "Devlegate host is installed with "
                f"{current_installation.supervisor} supervision"
            )
        store = _supervision_store(target)
        authority = store.supervision_authority()
        if authority is not None:
            expected_authority = {
                "authority": "systemd",
                "state_key": target.locator.state_key,
                "env_file": str(target.env_file.resolve()),
                "repository": str(target.repo.resolve()),
            }
            if any(
                authority.get(key) != value for key, value in expected_authority.items()
            ):
                raise DevlegateError(
                    "persisted systemd authority does not match the selected project"
                )
        unit = (
            authority["unit_name"]
            if authority is not None and authority.get("authority") == "systemd"
            else None
        )
        if unit is not None:
            classifier = getattr(supervisor, "classify", None)
            if classifier is not None:
                needs_restart = (
                    classifier(
                        target.locator,
                        env_file=target.env_file,
                        name=unit,
                    )
                    is UnitClassification.RECONCILABLE
                )
        unit_path_value = supervisor.install(
            target.locator,
            target.env_file,
            name=unit,
            allow_legacy=authority is not None,
        )
        if needs_restart:
            supervisor.restart(target.locator, name=unit_path_value.name)
        else:
            supervisor.start(target.locator, name=unit_path_value.name)
        store.establish_systemd_authority(
            unit_name=unit_path_value.name,
            state_key=target.locator.state_key,
            env_file=target.env_file.resolve(),
            repository=target.repo.resolve(),
        )
        if current_installation is None:
            installation_record_path = installation_path()
            with installation_lock(exclusive=True, path=installation_record_path):
                if _host_installation_locked(required=False) is None:
                    write_installation(
                        installation_record_path, HostInstallation("systemd")
                    )
    except RuntimeStoreError as error:
        raise DevlegateError(str(error)) from error
    except HostInstallationError as error:
        raise DevlegateError(str(error)) from error
    except SystemdSupervisorError as error:
        raise DevlegateError(str(error)) from error
    assert unit_path_value is not None
    print(f"service started; systemd unit: {unit_path_value}")
    return 0


def _run_attached_target(
    target: ProjectTarget,
    *,
    host_mode: HostingMode,
    once: bool,
    startup_fd: int | None,
) -> int:
    if not hosted_runtime_supported():
        raise DevlegateError(HOSTED_RUNTIME_ERROR)
    if host_mode is not HostingMode.EXTERNAL:
        _store, established = _systemd_authority_established(target)
        if established:
            raise DevlegateError(
                "systemd authority is established for this project; "
                "use the managed service instead"
            )
    engine = _service_engine(
        target.env_file,
        repository=target.repo,
        show_worker_output=host_mode is HostingMode.DIRECT,
    )
    run_arguments = {
        "host_mode": host_mode,
        "once": once,
        "startup_fd": startup_fd,
        "startup_report": lambda: _startup_report(engine, host_mode.value),
    }
    readiness_report = _systemd_readiness_report()
    if readiness_report is not None:
        run_arguments["readiness_report"] = readiness_report
    return run_service(engine, **run_arguments)


def _execution_projection(
    snapshot: StatusSnapshot,
) -> dict[str, object]:
    """Describe standalone evidence without claiming live service ownership."""
    phase = snapshot.phase
    stage = snapshot.execution_stage
    has_bound_execution = (
        snapshot.bound_ticket_id is not None and snapshot.execution_id is not None
    )
    if phase == "idle":
        state = "idle"
    elif phase == "agent_pending" and snapshot.plan.action == "run-worker":
        state = "preparing"
    else:
        state = "recovery-required"
    title = snapshot.bound_ticket_title if snapshot.bound_ticket_id else None
    return {
        "state": state,
        "phase": phase,
        "stage": stage if has_bound_execution else None,
        "execution_id": snapshot.execution_id if has_bound_execution else None,
        "ticket_id": snapshot.bound_ticket_id,
        "ticket_title": title,
    }


def _short_hash(value: str | None) -> str:
    return (value or "<unknown>")[:12]


def _hosted_status_grid(title, headers, rows):
    """Keep comparative rows, with exact exceptional tokens in keyed details."""
    width = (shutil.get_terminal_size(fallback=(80, 24)).columns
             if sys.stdout.isatty() else 100)
    values = [[_display(value) for value in row] for row in rows]
    if width < max(40, sum(map(_cell_width, headers)) + 3 * len(headers) + 1):
        return "\n".join([_display(title), "Narrow terminal; row details:"] + [
            part for index, row in enumerate(values, 1)
            for label, value in zip(headers, row)
            for part in _wrap(f"Row {index} {label}: {value}", width, True)])
    # All hosted columns have explicit semantic wrapping. Ref/hash and execution
    # facts are stacked by their producers, not split inside an exact token.
    policies = [ColumnPolicy(wrap=True, minimum=_cell_width(h)) for h in headers]
    budget = width - 3 * len(headers) - 1
    details = []
    while True:
        minima = [max([_cell_width(h)] + [
            _cell_width(word) for row in values
            for line in row[i].split("\n") for word in line.split(" ")])
            for i, h in enumerate(headers)]
        if sum(minima) <= budget:
            break
        # A truly indivisible value must not evict ordinary comparative rows.
        candidates = [(_cell_width(word), r, c, word)
                      for r, row in enumerate(values) for c, value in enumerate(row)
                      for line in value.split("\n") for word in line.split(" ")
                      if _cell_width(word) > max(_cell_width(headers[c]), 8)]
        if not candidates:
            break
        _, r, c, token = max(candidates)
        marker = f"[D{len(details) // 2 + 1}]"
        values[r][c] = "\n".join(
            " ".join(marker if word == token else word for word in line.split(" "))
            for line in values[r][c].split("\n"))
        details.extend([f"{marker} Row {r + 1}, {headers[c]}:", token])
    grid = render_grid(title, headers, values, policies=policies, width=width)
    return "\n".join([grid] + details)


def _hosted_text(value, unknown="<unknown>"):
    """Nested IPC observations are not validated text or identifier fields."""
    return value if isinstance(value, str) and value else unknown


def _hosted_hash(value):
    """Only complete observed Git IDs can establish equality for presentation."""
    return (value if isinstance(value, str) and len(value) in (40, 64)
            and all(c in "0123456789abcdef" for c in value) else None)


def _hosted_service_summary(view):
    metadata = view.service_metadata or {}
    lifecycle = metadata.get("lifecycle")
    lifecycle = lifecycle if isinstance(lifecycle, dict) else {}
    workers = lifecycle.get("workers")
    active = workers.get("active") if isinstance(workers, dict) else None
    intent = lifecycle.get("intent")
    phase = _hosted_text(lifecycle.get("phase"), "unknown lifecycle")
    if intent in ("stop", "restart"):
        phase = (f"{phase}, will {intent} at checkpoint" if active else
                 "restarting" if intent == "restart" else "stopping")
    ready = lifecycle.get("ready")
    readiness = ("ready" if ready is True else "not ready" if ready is False
                 else "readiness unknown")
    version = _hosted_text(metadata.get("version"), "unknown")
    lines = [f"Devlegate {version} • service {phase} • {readiness}"
             f" • workers: {active if isinstance(active, int) else '<unknown>'}"
             + (f" • PID {metadata['pid']}" if "pid" in metadata else "")]
    if view.service_state != "running":
        lines.append(f"Service observation: {view.service_state}")
    if version not in ("unknown", __version__):
        lines.extend([
            f"Warning: service version differs from client {__version__}.",
            "Stop and start the service to load the current Devlegate version."])
    # Reuse the failure projection without changing standalone status output.
    if view.service_failure is not None:
        lines.extend(_render_status_text(
            None, view.service_state, {"state": "idle"}, view.service_failure
        ).splitlines()[1:])
    return lines


def _hosted_execution_projection(view: ReadOnlyView) -> dict[str, object]:
    observed = view.observed_execution or {}
    phase, stage = observed.get("phase"), observed.get("stage")
    ticket, execution_id = observed.get("bound_ticket"), observed.get("execution_id")
    live = view.live_execution or {}
    runtime = (view.owner_progress or {}).get("runtime")
    consistent = not isinstance(runtime, dict) or all(
        key not in runtime or runtime[key] == value for key, value in (
            ("phase", phase), ("execution_stage", stage),
            ("selected_ticket_id", ticket), ("execution_id", execution_id),
        )
    )
    matched = (
        phase in ("agent_pending", "agent_running")
        and consistent and observed.get("source") == "owner_progress"
        and isinstance(ticket, str) and bool(ticket)
        and isinstance(execution_id, str) and bool(execution_id)
        and (phase == "agent_running" and stage in (
                 "worker-launch", "worker-running", "post-worker", "checkpointing",
                 "post-checkpoint", "publishing", "post-publication", "lifecycle")
             or phase == "agent_pending" and stage is None)
        and live.get("ticket_id") == ticket
        and live.get("execution_id") == execution_id
        and "stage" in live and live.get("stage") == stage
        and live.get("ownership") == "current-service"
        and (stage != "worker-running" or live.get("identity_state") == "matching-live")
        and ("identity_state" not in live or live["identity_state"] == "matching-live")
    )
    titles = []
    workflow = view.committed_workflow or {}
    tickets = workflow.get("tickets")
    if isinstance(tickets, dict):
        for section in ("eligible", "review", "accepted"):
            entries = tickets.get(section)
            if isinstance(entries, list):
                titles.extend((entry.get("title"), "committed workflow")
                              for entry in entries if isinstance(entry, dict)
                              and isinstance(ticket, str) and ticket
                              and entry.get("id") == ticket)
    plan_ticket = (view.owner_plan or {}).get("ticket")
    if (isinstance(plan_ticket, dict) and isinstance(ticket, str) and ticket
            and plan_ticket.get("id") == ticket):
        titles.append((plan_ticket.get("title"), "last owner plan"))
    titles = [(title, source) for title, source in titles
              if isinstance(title, str) and title]
    unique = {title for title, _ in titles}
    title, source = (titles[0] if len(unique) == 1
                     else ("<unknown>", "unknown/conflicting"))
    return {
        "state": ("idle" if phase == "idle" and consistent
                  and observed.get("source") == "owner_progress"
                  and stage is None and ticket is None and execution_id is None else
                  "owned/observed" if matched else "unverified"),
        "phase": phase if isinstance(phase, str) else None,
        "stage": stage if isinstance(stage, str) else None,
        "ticket_id": ticket if isinstance(ticket, str) else None,
        "execution_id": execution_id if isinstance(execution_id, str) else None,
        "ticket_title": title,
        "title_source": source,
        "source": _hosted_text(observed.get("source"), "unknown"),
        "conflicting": observed.get("source") == "owner_progress" and not consistent,
    }


def _render_hosted_status_text(view: ReadOnlyView) -> str:
    # Maintenance invariant: changes to hosted IPC/status fields, meaning or
    # attribution must review this human projection and its behavioral/layout
    # regressions as well as machine/transport tests (published_status_payload).
    execution = _hosted_execution_projection(view)
    lines = _hosted_service_summary(view)
    if view.continuation is not None:
        lines.append(_continuation_text(view.continuation))
    if execution["state"] != "idle":
        attribution = ("owner-published" if execution["state"] == "owned/observed"
                       else "unverified")
        lines.extend(["", _hosted_status_grid(
            f"Active executions ({attribution}; IDs abbreviated)",
            ("Ticket", "Execution", "Title"),
            [(execution["ticket_id"] or "<unknown>",
              f"{execution['state']}\n"
              f"{execution['stage'] or execution['phase'] or '<unknown>'}\n"
              f"{_short_hash(execution['execution_id'])}", execution["ticket_title"])],
        )])
        if execution["state"] != "owned/observed":
            lines.append(f"Execution source: {execution['source']}"
                         + (" (owner-published observation)"
                            if execution["source"] == "owner_progress"
                            else " (unattributed observation)"))
        if execution["conflicting"]:
            lines.append("Execution observation conflicts with same-sample"
                         " owner progress.")
        if execution["state"] != "owned/observed":
            lines.append("Ownership: unverified; matching owner-published evidence"
                         " absent or inconsistent.")
        sample = (view.committed_workflow or {}).get("workflow_observation")
        freshness = sample.get("freshness") if isinstance(sample, dict) else None
        if execution["title_source"] != "committed workflow" or freshness != "current":
            lines.append(f"Title context: {execution['title_source']};"
                         " not an admitted specification.")
    else:
        lines.append("Execution: idle (owner-published observation)")
    liveness = view.worker_liveness
    if liveness:
        age = liveness.get("idle_seconds")
        lines.append("Worker output: "
                     f"{_hosted_text(liveness.get('state'))}"
                     + (f" ({age}s without output)"
                        if isinstance(age, (int, float)) else ""))
    progress = view.owner_progress or {}
    owner_service = progress.get("service")
    if isinstance(owner_service, dict) and owner_service.get("lifecycle") == "blocked":
        lines.append("Owner progress: blocked")
    if progress.get("blocked_reason"):
        lines.append(f"Owner blocker: {_hosted_text(progress['blocked_reason'])}")
    observation = progress.get("observation")
    control_head = None
    if isinstance(observation, dict):
        rows = []
        for label, key in (("Code", "product"), ("Control", "control")):
            repo = observation.get(key)
            if isinstance(repo, dict):
                branch = ("<detached>" if repo.get("branch") is None else
                          _hosted_text(repo.get("branch")))
                local, remote = repo.get("local_head"), repo.get("remote_head")
                if key == "control":
                    control_head = _hosted_hash(local)
                equal = _hosted_hash(local) is not None and local == remote
                mismatch = (_hosted_hash(local) is not None
                            and _hosted_hash(remote) is not None and not equal)
                # Different full identities with the same abbreviated prefix
                # need exact keyed details, never a visually false equality.
                collision = mismatch and local[:12] == remote[:12]
                local_text = local if collision else _short_hash(_hosted_text(local))
                remote_text = remote if collision else _short_hash(_hosted_text(remote))
                rows.append((label, f"{branch}\n"
                             f"{local_text}",
                             f"{_hosted_text(repo.get('remote_ref'))}\n"
                             + ("synced" if equal else
                                f"{remote_text}\nmismatch" if mismatch else
                                f"{remote_text}\nsync unknown"),
                             "clean" if repo.get("working_tree_clean") is True else
                             "dirty" if repo.get("working_tree_clean") is False
                             else "unknown"))
        if rows:
            lines.extend(["", _hosted_status_grid(
                         "Repositories (owner progress; hashes abbreviated)",
                          ("Plane", "Local branch / hash", "Remote ref / hash", "Tree"),
                          rows)])
    workflow = view.committed_workflow or {}
    sample = workflow.get("workflow_observation")
    sample = sample if isinstance(sample, dict) else {}
    freshness = _hosted_text(sample.get("freshness"), "unknown")
    lines.extend(["", f"Committed workflow: {freshness}"
                  + ("" if freshness == "current" and control_head is not None
                     and sample.get("control_head") == control_head else
                     f" @ {_short_hash(_hosted_text(sample.get('control_head')))}")
                  + ("; differs from owner progress" if control_head is not None
                     and _hosted_hash(sample.get("control_head")) is not None
                     and sample["control_head"] != control_head else "")
                  + " (separate store sample)"])
    tickets = workflow.get("tickets")
    tickets = tickets if isinstance(tickets, dict) else {}
    counts = tickets.get("counts")
    if isinstance(counts, dict):
        summary = [(state.title(), count) for state, count in counts.items()
                   if type(count) is int and count > 0]
        if summary:
            lines.append(_hosted_status_grid(
                "Workflow counts", [state for state, _ in summary],
                [[count for _, count in summary]]))
    else:
        lines.append("Workflow counts and queues: unknown (graph unavailable)")
    diagnostics = sample.get("diagnostics")
    if isinstance(diagnostics, list):
        lines.extend(f"Workflow diagnostic: {item}" for item in diagnostics
                     if isinstance(item, str) and item)
    for section, label in (("review", "Review"), ("accepted", "Accepted"),
                           ("eligible", "Graph eligible (not dispatch)")):
        entries = tickets.get(section)
        if isinstance(entries, list):
            rows = [(_hosted_text(item.get("id")), _hosted_text(item.get("title")))
                    for item in entries if isinstance(item, dict)
                    and not (item.get("id") == execution["ticket_id"]
                             and item.get("title") == execution["ticket_title"]
                             and execution["state"] != "idle")]
            if rows:
                lines.extend(["", _hosted_status_grid(
                    label, ("Ticket", "Title"), rows)])
    plan = view.owner_plan or {}
    ticket = plan.get("ticket")
    plan_observation = plan.get("observation")
    plan_control = (plan_observation.get("control")
                    if isinstance(plan_observation, dict) else None)
    same_plan_sample = (control_head is not None and isinstance(plan_control, dict)
                        and plan_control.get("local_head") == control_head
                        and freshness == "current"
                        and sample.get("control_head") == control_head)
    plan_code = (plan_observation.get("code")
                 if isinstance(plan_observation, dict) else None)
    product = observation.get("product") if isinstance(observation, dict) else None
    same_plan_sample = (same_plan_sample and isinstance(plan_code, dict)
                        and isinstance(product, dict)
                        and _hosted_hash(product.get("local_head")) is not None
                        and plan_code == product
                        and plan_control == observation.get("control"))
    # Only known routine decisions can be redundant. Unknown reasons, waits,
    # conflicts and decisions from another sample remain explicit history.
    redundant_plan = same_plan_sample and (
        plan.get("action") == "run-worker" and execution["state"] == "owned/observed"
        and isinstance(ticket, dict) and ticket.get("id") == execution["ticket_id"]
        and ticket.get("title") == execution["ticket_title"]
        and plan.get("reason") in ("deterministic runnable ticket selection",
                                   "resume persisted bound execution")
        or plan.get("action") == "none" and execution["state"] == "idle"
        and plan.get("reason") == "no runnable tickets")
    if plan.get("action") and not redundant_plan:
        ticket = plan.get("ticket")
        context = (f"; ticket {_hosted_text(ticket.get('id'))}"
                   if isinstance(ticket, dict) else "")
        lines.extend(["", "Last owner decision (not current dispatch): "
                      f"{_hosted_text(plan['action'])}{context}"])
        if plan.get("reason") and plan.get("reason") != progress.get("blocked_reason"):
            lines.append(f"Reason: {_hosted_text(plan['reason'])}")
    for label, context, keys in (
        ("Integration", view.integration, ("ticket_id", "state", "reason", "error")),
        ("Reconciliation", view.reconciliation, (
            "ticket_id", "status", "stage", "reason", "error", "original_base",
            "observed_product", "worker_checkpoint", "product_target_eligible",
            "product_observation", "resolution", "interruption_kind")),
        ("Reset", view.reset, (
            "ticket_id", "status", "stage", "reason", "fresh_execution_id")),
    ):
        if context:
            rows = [(key.replace("_", " ").title(), context[key]) for key in keys
                    if context.get(key) is not None and context.get(key) != ""
                    and isinstance(context[key], (str, bool, int, float))]
            if rows:
                lines.extend(["", _hosted_status_grid(
                    label, ("Detail", "Observation"), rows)])
    diagnostic = view.diagnostics or {}
    if (diagnostic.get("state") == "unavailable"
            and diagnostic.get("source") == (
                "guarded diagnostics not collected for status")
            and not any(diagnostic.get(key) for key in ("reason", "message", "error"))):
        pass
    else:
        state = _hosted_text(diagnostic.get("state"), "unknown")
        lines.append(f"Guarded diagnostics: {state}"
                     + (f" — {diagnostic['source']}"
                        if isinstance(diagnostic.get("source"), str) else ""))
        for key in ("reason", "message", "error"):
            if isinstance(diagnostic.get(key), str) and diagnostic[key]:
                lines.append(f"Diagnostic {key}: {diagnostic[key]}")
    width = (shutil.get_terminal_size(fallback=(80, 24)).columns
             if sys.stdout.isatty() else 100)
    return "\n".join(
        part for line in lines for physical in _display(line).split("\n")
        for part in (_wrap(physical, width, True)
                     if not physical.startswith(("│", "┌", "├", "└"))
                     else [physical]))


def _active_execution_grid(execution: dict[str, object]) -> str:
    """Render one execution as a logical row."""
    ticket_id = str(execution.get("ticket_id") or "-")
    state = str(execution.get("state") or "-")
    stage = str(execution.get("stage") or execution.get("phase") or "-")
    execution_id = _short_hash(execution.get("execution_id"))
    title = str(execution.get("ticket_title") or "-")
    rows = [(ticket_id, state, stage, execution_id, title)]
    return render_grid(
        "Active executions",
        ("Ticket", "State", "Stage", "Execution", "Title"),
        rows,
    )


def _blocked_reason_text(
    reason: BlockedReason,
) -> str:
    if reason.kind == "dependencies":
        return ", ".join(
            (
                f"{ticket_id} integration in progress"
                if state == "integration-in-progress"
                else f"{ticket_id} unfinished ({state})"
            )
            for ticket_id, state in reason.tickets
        )
    if reason.kind == "integration-in-progress":
        return f"{reason.ticket_id} integration in progress"
    if reason.kind == "review":
        return f"{reason.ticket_id} awaiting review"
    if reason.kind == "accepted":
        return f"{reason.ticket_id} accepted; integration pending"
    if reason.kind == "active-execution":
        return f"{reason.ticket_id} execution in progress"
    if reason.kind == "reconciliation":
        return "reconciliation in progress"
    if reason.kind == "accepted-integration":
        return "accepted integration recovery in progress"
    if reason.kind == "repository":
        return "repository is not admissible"
    return "scheduler admission is blocked"


def _continuation_text(value: dict[str, object]) -> str:
    due = value.get("due_at_unix")
    allowance = value.get("kind") == "allowance-exhausted"
    restoration = value.get("restoration")
    if not isinstance(restoration, str) or restoration not in {"known", "unknown"}:
        restoration = "unknown/unverified"
    if allowance and restoration != "known":
        due = None
    return (f"Provider continuation: {value.get('state')} — {value.get('reason')}"
            + (f"; allowance exhausted, restoration {restoration}"
               if allowance else "")
            + (f"; due {due:.3f} Unix seconds" if type(due) in (int, float) else ""))


def _render_status_text(
    snapshot: StatusSnapshot | None,
    service_state: str,
    execution: dict[str, object],
    service_failure: dict[str, object] | None = None,
    service_metadata: dict[str, object] | None = None,
) -> str:
    lines = [f"Devlegate {__version__}  •  service {service_state}"]
    if snapshot is not None and snapshot.continuation is not None:
        lines.append(_continuation_text(snapshot.continuation))
    if service_state == "running" and service_metadata is not None:
        lifecycle = service_metadata.get("lifecycle")
        intent = lifecycle.get("intent") if isinstance(lifecycle, dict) else None
        workers = lifecycle.get("workers") if isinstance(lifecycle, dict) else None
        active = workers.get("active") if isinstance(workers, dict) else 0
        if intent in {"stop", "restart"} and active:
            action = "stop" if intent == "stop" else "restart"
            lines.append(
                f"Status: running, will {action} at checkpoint (a worker is active)"
            )
        elif intent == "restart":
            lines.append("Status: restarting")
        elif intent == "stop":
            lines.append("Status: stopping")
        else:
            lines.append("Status: running")
        lines.extend(["", f"Service version: {service_metadata['version']}"])
        if "pid" in service_metadata:
            lines.append(f"Service PID: {service_metadata['pid']}")
        if "instance_id" in service_metadata:
            lines.append(f"Service instance: {service_metadata['instance_id']}")
        if isinstance(lifecycle, dict):
            lines.append(f"Lifecycle (observed at request): {lifecycle.get('phase')}")
            lines.append(f"Ready: {'yes' if lifecycle.get('ready') else 'no'}")
            if isinstance(workers, dict):
                lines.append(f"Active workers: {workers.get('active')}")
        if (
            service_metadata["version"] != "unknown"
            and service_metadata["version"] != __version__
        ):
            lines.extend(
                [
                    "",
                    "Warning: the running service uses a different Devlegate version.",
                    "Stop and start the service to load the current Devlegate version.",
                ]
            )
    if service_failure is not None:
        if service_failure.get("state") == "unavailable":
            lines.extend(["", "Service failure:", "  Diagnostic unavailable/corrupt"])
        else:
            lines.extend(
                [
                    "",
                    "Service failure:",
                    f"  Stage: {service_failure.get('stage', '<unknown>')}",
                    f"  Error: {service_failure.get('exception_type', '<unknown>')}",
                    f"  Detail: {service_failure.get('message', '<unknown>')}",
                ]
            )
    if execution["state"] != "idle":
        lines.extend(["", _active_execution_grid(execution)])
        if execution["state"] == "unverified":
            lines.append("Live ownership evidence is unavailable.")
        elif execution["state"] == "recovery-required":
            diagnostics = tuple(
                f"{label}={execution[key]}"
                for label, key in (
                    ("phase", "phase"),
                    ("stage", "stage"),
                    ("execution", "execution_id"),
                )
                if execution.get(key) is not None
            )
            lines.append(
                "Recovery: "
                + (
                    ", ".join(diagnostics)
                    if diagnostics
                    else "operator verification required"
                )
            )
    liveness = execution.get("worker_liveness")
    if isinstance(liveness, dict):
        age = liveness.get("idle_seconds")
        suffix = f" ({age}s without output)" if isinstance(age, (int, float)) else ""
        lines.append(f"Worker output: {liveness['state']}{suffix}")
    if snapshot is None:
        return _display("\n".join(lines))
    code = snapshot.code
    control = snapshot.control
    plan = snapshot.plan
    prefix = "If the service were started, the observed scheduler decision"
    decision = f"{prefix}: {plan.action} — {plan.reason}"
    if plan.ticket_id is not None and (plan.action == "run-worker" or plan.bound):
        decision += f" (bound resume: {'yes' if plan.bound else 'no'})"

    active_ticket = execution["state"] != "idle" and plan.ticket_id == execution.get(
        "ticket_id"
    )
    workflow_section = None
    if plan.ticket_id is not None and not active_ticket:
        for name, entries in (
            ("eligible", snapshot.eligible),
            ("blocked", snapshot.blocked),
            ("review", snapshot.review),
            ("accepted", snapshot.accepted),
        ):
            if any(item[0] == plan.ticket_id for item in entries):
                workflow_section = name
                break
        if workflow_section is None:
            ticket = plan.ticket_id
            if plan.ticket_title:
                ticket += f" · {plan.ticket_title}"
            if plan.ticket_state:
                ticket += f" ({plan.ticket_state})"
            decision += f"; selected ticket: {ticket}"
    if active_ticket:
        decision += "; selected ticket is the current execution"

    def mark_selected(ticket_id: str, title: str) -> str:
        if ticket_id != plan.ticket_id or active_ticket:
            return title
        state = f", {plan.ticket_state}" if plan.ticket_state else ""
        return f"{title} (scheduler selection{state})"

    def append_decision() -> None:
        lines.append(
            textwrap.fill(
                decision,
                width=(
                    max(20, shutil.get_terminal_size(fallback=(80, 24)).columns)
                    if sys.stdout.isatty() else 10000
                ),
                break_long_words=False,
                break_on_hyphens=False,
            )
        )

    if workflow_section is None:
        if execution["state"] == "idle":
            lines.append("")
        append_decision()
    if snapshot.lifecycle_integration is not None:
        ticket_id, state = snapshot.lifecycle_integration
        lines.extend(
            [
                "",
                render_table(
                    "Lifecycle",
                    (("Integration", f"{state} {ticket_id}"),),
                ),
            ]
        )
    repository_rows = [
        (
            "Code",
            code.branch or "<detached>",
            _short_hash(code.local_head),
            f"{code.remote_ref} @ {_short_hash(code.remote_head)}",
            "clean" if code.working_tree_clean else "dirty",
        )
    ]
    if control is None:
        repository_rows.append(("Control", "missing", "-", "-", "-"))
    else:
        repository_rows.append(
            (
                "Control",
                control.branch or "<detached>",
                _short_hash(control.local_head),
                f"{control.remote_ref} @ {_short_hash(control.remote_head)}",
                "clean" if control.working_tree_clean else "dirty",
            )
        )
    lines.extend(
        [
            "",
            render_grid(
                "Repositories",
                ("Plane", "Branch", "Local", "Remote", "Tree"),
                repository_rows,
            ),
            "",
            textwrap.fill(
                "Workflow  "
                + ("  \u00b7  ".join(
                    f"{state.title()}: {count}" for state, count in snapshot.counts
                )),
                width=(
                    max(20, shutil.get_terminal_size(fallback=(80, 24)).columns)
                    if sys.stdout.isatty() else 10000
                ),
                subsequent_indent="          ",
                break_long_words=False,
                break_on_hyphens=False,
            ),
        ]
    )
    eligible = tuple(
        (ticket, mark_selected(ticket, title))
        for ticket, title in snapshot.eligible
    )
    if eligible:
        lines.extend(["", render_grid("Eligible", ("Ticket", "Title"), eligible)])
        if workflow_section == "eligible":
            append_decision()
    if snapshot.blocked:
        lines.extend(
            [
                "",
                render_grid(
                    "Blocked",
                    ("Ticket", "Title", "Reason"),
                    tuple(
                        (
                            ticket_id,
                            mark_selected(ticket_id, title),
                            _blocked_reason_text(reason),
                        )
                        for ticket_id, title, reason in snapshot.blocked
                    ),
                ),
            ]
        )
        if workflow_section == "blocked":
            append_decision()
    if snapshot.review:
        rows = tuple(
            (ticket, mark_selected(ticket, title)) for ticket, title in snapshot.review
        )
        lines.extend(["", render_grid("Review", ("Ticket", "Title"), rows)])
        if workflow_section == "review":
            append_decision()
    if snapshot.accepted:
        rows = tuple(
            (ticket, mark_selected(ticket, title))
            for ticket, title in snapshot.accepted
        )
        lines.extend(["", render_grid("Accepted", ("Ticket", "Title"), rows)])
        if workflow_section == "accepted":
            append_decision()
    if snapshot.failed_executions:
        lines.extend(
            [
                "",
                render_grid(
                    "Failed executions",
                    ("Ticket", "Retryable", "Reason"),
                    tuple(
                        (
                            failure.ticket_id,
                            "yes" if failure.retryable else "no",
                            failure.display_reason,
                        )
                        for failure in snapshot.failed_executions
                    ),
                ),
            ]
        )
    if snapshot.reconciliation and snapshot.reconciliation.get("status") == "pending":
        reconciliation = snapshot.reconciliation
        lines.extend(
            [
                "",
                render_table(
                    "Reconciliation",
                    tuple(
                        (key.replace("_", " ").title(), value)
                        for key, value in reconciliation.items()
                        if key
                        in {
                            "ticket_id",
                            "original_base",
                            "observed_product",
                            "worker_checkpoint",
                            "product_target_eligible",
                            "product_observation",
                        }
                    ),
                ),
            ]
        )
    return _display("\n".join(lines))


def _render_check_text(result: dict[str, object]) -> str:
    lines = [
        f"Devlegate {__version__} preflight",
        "",
        render_table(
            "Ready." if result["ready"] else "Not ready.",
            (("State", "ready" if result["ready"] else "not ready"),),
        ),
        "",
        render_grid(
            "Checks:",
            ("Check", "State", "Detail"),
            tuple(
                (
                    check["name"],
                    "OK" if check["passed"] else "FAIL",
                    check["detail"] or "",
                )
                for check in result["checks"]
            ),
        ),
    ]
    labels = (
        ("local_head", "local HEAD"),
        ("known_remote_head", "known remote HEAD"),
        ("ahead_behind", "ahead/behind"),
        ("todo_files", "todo files"),
        ("todo_fingerprint", "todo fingerprint"),
        ("work_generation_differs", "work generation differs from persisted"),
    )
    lines.extend(
        [
            "",
            render_table(
                "Repository diagnostics:",
                tuple(
                    (label, _display_output_value(result[key])) for key, label in labels
                ),
            ),
        ]
    )
    if result.get("dirty_files"):
        lines.extend(
            [
                "",
                render_table(
                    "Dirty working tree details:",
                    tuple(
                        (str(index), line)
                        for index, line in enumerate(result["dirty_files"], 1)
                    ),
                ),
                "",
                render_table(
                    "Dirty summary:",
                    tuple(
                        (name.replace("_", " "), count)
                        for name, count in result["dirty_summary"].items()
                    ),
                ),
            ]
        )
    if result.get("ticket_counts") is not None:
        ticket_rows = list(result["ticket_counts"].items())
        ticket_rows.append(("Runnable", result["runnable_tickets"]))
        lines.extend(["", render_table("Ticket storage:", ticket_rows)])
        if result.get("next_runnable") is not None:
            lines.extend(
                [
                    "",
                    render_table(
                        "Next runnable:",
                        (
                            ("ID", result["next_runnable"]["id"]),
                            ("Title", result["next_runnable"]["title"]),
                        ),
                    ),
                ]
            )
    lines.extend(
        [
            "",
            render_table(
                "Control diagnostics:",
                (
                    ("Control HEAD", result["control_head"]),
                    ("Remote source", result["remote_note"]),
                ),
            ),
        ]
    )
    return "\n".join(lines)


def _display_output_value(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _short_git_identity(repo: Path) -> tuple[str, str]:
    branch = _git(repo, "symbolic-ref", "--short", "HEAD", check=False)
    head = _git(repo, "rev-parse", "HEAD", check=False)
    return branch.stdout.strip() or "<detached>", head.stdout.strip()[:12]


def _startup_report(engine: ServiceEngine, mode: str) -> None:
    product_branch, product_head = _short_git_identity(engine.repo)
    control_repo = getattr(engine, "control_worktree", None)
    if isinstance(control_repo, Path) and control_repo.is_dir():
        control_branch, control_head = _short_git_identity(control_repo)
        control = f"{control_branch} @ {control_head}"
    else:
        control = f"{engine.control_branch} @ <unavailable>"
    for line in (
        "=========================================================================",
        "           D | L",
        "---< D E V L E G A T E >---",
        "          S.P.Q.R.",
        "",
        f"version : {__version__}",
        f"repo    : {engine.repo}",
        f"product : {product_branch} @ {product_head}",
        f"control : {control}",
        f"mode    : {mode}",
        f"pid     : {os.getpid()}",
        f"instance: {engine._state_key[:12]}",
        "=========================================================================",
    ):
        service_log(line)


def _logs_command(args: argparse.Namespace, target: ProjectTarget) -> int:
    try:
        if args.all:
            args.lines = None
        elif args.lines is None:
            args.lines = 100
        if args.logs_source == "service":
            unit = service_unit(target.locator.state_dir, target.locator.state_key)
            return stream_journal(unit, args.lines, args.follow)
        control_worktree = (
            target.locator.state_dir
            / "worktrees"
            / target.locator.state_key
            / "control"
        )
        if args.logs_source == "ticket":
            from devlegate.runtime import _read_env

            config = _read_env(target.env_file)

            def setting(name: str, default: str) -> str:
                return config.get(name, os.environ.get(name, default))

            workflow_paths = {
                "backlog": setting("BACKLOG_PATH", "kanban/backlog"),
                "todo": setting("TODO_PATH", "kanban/todo"),
                "review": setting("REVIEW_PATH", "kanban/review"),
                "accepted": setting("ACCEPTED_PATH", "kanban/accepted"),
                "done": setting("DONE_PATH", "kanban/done"),
                "abandoned": setting("ABANDONED_PATH", "kanban/abandoned"),
            }
            if args.follow:
                return follow_ticket(
                    target.locator.state_dir,
                    target.locator.state_key,
                    control_worktree,
                    args.ticket_id,
                    args.lines,
                    workflow_paths,
                    markers=not args.suppress_markers,
                    final_marker=True,
                )
            _, content = ticket_log(
                target.locator.state_dir,
                target.locator.state_key,
                control_worktree,
                args.ticket_id,
                args.lines,
                workflow_paths,
                markers=not args.suppress_markers,
                final_marker=True,
            )
            print("".join(content), end="")
            return 0
        if args.follow:
            resolved, owner, _ = resolve_execution(
                control_worktree,
                args.execution_id,
                target.locator.state_dir,
                target.locator.state_key,
            )
            return follow_execution(
                target.locator.state_dir,
                target.locator.state_key,
                control_worktree,
                resolved,
                args.lines,
                markers=not args.suppress_markers,
                ticket_id=owner,
            )
        resolved, content = execution_log(
            target.locator.state_dir,
            target.locator.state_key,
            control_worktree,
            args.execution_id,
            args.lines,
            markers=not args.suppress_markers,
        )
        print("".join(content), end="")
        return 0
    except LogReaderError as error:
        print(f"devlegate: {error}", file=sys.stderr)
        return 1


class DevlegateArgumentParser(ConciseArgumentParser):
    """Present syntax errors concisely while retaining argparse parsing."""

    _top_level_groups = (
        (
            "Service",
            (
                ("foreground", "run the persistent service attached to this terminal"),
                ("once", "run one service pass, then exit"),
                ("start", "start the persistent service"),
                ("stop", "stop the persistent service"),
                ("restart", "restart the persistent service"),
                ("service", "manage an explicitly registered external service"),
                ("host", "install or remove per-user host policy"),
                ("logs", "read service or execution logs"),
                ("status", "show current workflow status"),
            ),
        ),
        (
            "Project",
            (
                ("init", "initialize project-local workflow files"),
                ("render", "render project-local workflow files"),
                ("upgrade-templates", "safely upgrade managed role templates"),
                ("check", "validate setup readiness"),
                ("control", "manage workflow history"),
                ("project", "inspect and register local projects"),
            ),
        ),
        (
            "Recovery",
            (
                ("reset", "start the same ticket anew"),
                ("retry", "retry a failed or recoverable execution"),
                ("drop", "retire a blocked execution without applying it"),
                ("reconcile", "confirm conflict edits or authorize a lineage change"),
            ),
        ),
        ("Other", (("version", "show program version"),)),
    )

    def format_usage(self) -> str:
        if self.prog == "devlegate":
            return "usage: devlegate [--env FILE | @ALIAS] [COMMAND ...]\n"
        return super().format_usage()

    def format_help(self) -> str:
        if self.prog == "devlegate":
            lines = [
                "usage: devlegate [--env FILE | @ALIAS] [COMMAND ...]",
                "",
                "Run ticket-driven coding workflows in a Git repository. With no "
                "command, show this help.",
                "Use `start` to run the persistent background service.",
                "",
                "Options:",
                "  --env FILE       explicit project configuration file",
                "  @ALIAS           registered project alias",
            ]
            for title, commands in self._top_level_groups:
                lines.extend(["", f"{title}:"])
                width = max(len(name) for name, _ in commands) + 2
                lines.extend(
                    f"  {name:<{width}}{description}" for name, description in commands
                )
            lines.append("")
            return "\n".join(lines)
        result = super().format_help()
        return result


class Devlegate(ServiceEngine):
    """Legacy CLI-facing runtime surface; presentation remains here."""

    def _render_status_text(self, snapshot: StatusSnapshot) -> str:
        return _render_status_text(
            snapshot, "stopped", _execution_projection(snapshot)
        )

    def status(self, json_output: bool = False) -> int:
        snapshot = self.status_view()
        print(
            json.dumps(snapshot.as_dict(), indent=2, sort_keys=True)
            if json_output
            else _render_status_text(
                snapshot, "stopped", _execution_projection(snapshot)
            )
        )
        return 1 if snapshot.plan.action == "blocked" else 0

def build_parser() -> argparse.ArgumentParser:
    parser = DevlegateArgumentParser(
        prog="devlegate",
        description=(
            "Run ticket-driven coding workflows in a Git repository. With no "
            "command, show this help."
        ),
    )
    parser.add_argument(
        "--env",
        dest="service_env",
        metavar="FILE",
        type=Path,
        help="explicit project configuration file",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"devlegate {__version__}",
    )
    commands = parser.add_subparsers(
        dest="command",
        title="commands",
        metavar="COMMAND",
        parser_class=DevlegateArgumentParser,
    )
    commands.add_parser(
        "foreground",
        help="run the persistent service attached to this terminal",
        description="Run the persistent service attached to this terminal.",
    )
    commands.add_parser(
        "once",
        help="run one service pass attached to this terminal",
        description="Run one service pass attached to this terminal, then exit.",
    )
    commands.add_parser(
        "start",
        help="start the persistent service",
        description="Start the persistent service using the selected project.",
    )
    version_parser = commands.add_parser(
        "version",
        help="show program version",
        description="Show the concise program and version identity.",
    )
    add_output_arguments(version_parser)
    host_parser = commands.add_parser(
        "host",
        help="manage per-user Devlegate host integration",
        description="Install or remove per-user host supervision policy.",
    )
    host_commands = host_parser.add_subparsers(
        dest="host_action", required=True, parser_class=DevlegateArgumentParser
    )
    host_install_parser = host_commands.add_parser(
        "install", help="install per-user host integration"
    )
    host_install_parser.add_argument(
        "--supervisor", choices=("internal", "systemd"), required=True
    )
    add_output_arguments(host_install_parser)
    host_uninstall_parser = host_commands.add_parser(
        "uninstall", help="remove per-user host integration"
    )
    add_output_arguments(host_uninstall_parser)
    init_parser = commands.add_parser(
        "init",
        help="initialize project-local agent workflow files",
        description="Create missing project-local agent workflow files.",
    )
    init_parser.add_argument("alias", help="local project alias without @")
    init_parser.add_argument(
        "--conflicts",
        choices=("abort", "backup", "replace"),
        default="abort",
        help="how to handle existing generated files: abort, backup, or replace",
    )
    add_output_arguments(init_parser)
    render_parser = commands.add_parser(
        "render",
        help="render project-local agent workflow files",
        description="Render project-local agent workflow files from their templates.",
    )
    render_parser.add_argument(
        "--check", action="store_true", help="check freshness without writing files"
    )
    add_output_arguments(render_parser)
    upgrade_templates_parser = commands.add_parser(
        "upgrade-templates",
        help="safely upgrade managed project role templates",
        description=(
            "Replace only known unmodified Devlegate role templates and render "
            "their project artifacts."
        ),
    )
    upgrade_templates_parser.add_argument(
        "--check", action="store_true", help="check for updates without writing files"
    )
    add_output_arguments(upgrade_templates_parser)
    stop_parser = commands.add_parser(
        "stop",
        help="orderly stop the persistent workflow service",
        description="Request an orderly shutdown of the persistent service.",
    )
    stop_parser.add_argument(
        "--force", action="store_true", help="interrupt the active worker immediately"
    )
    restart_parser = commands.add_parser(
        "restart",
        help="restart the persistent workflow service at a checkpoint",
        description="Restart the self-managed service after a graceful checkpoint.",
    )
    restart_parser.add_argument(
        "--force", action="store_true", help="interrupt the active worker immediately"
    )
    check_parser = commands.add_parser(
        "check",
        help="validate setup readiness",
        description="Validate project setup without running a worker.",
    )
    add_output_arguments(check_parser)
    status_parser = commands.add_parser(
        "status",
        help="show current workflow status",
        description="Show the current workflow status.",
    )
    add_output_arguments(status_parser)
    service_parser = commands.add_parser(
        "service",
        help="manage an explicitly registered external service",
        description="Register and control a Devlegate external supervisor service.",
    )
    service_commands = service_parser.add_subparsers(
        dest="service_action", required=True, parser_class=DevlegateArgumentParser
    )
    for action in ("install", "remove", "start", "stop", "restart", "status"):
        action_parser = service_commands.add_parser(
            action,
            help=f"{action} the systemd user service",
            description=f"{action.capitalize()} the Devlegate systemd user service.",
        )
        action_parser.add_argument(
            "--supervisor",
            choices=("systemd",),
            default="systemd",
            help="external supervisor backend",
        )
    logs_parser = commands.add_parser(
        "logs",
        help="read service or execution logs",
        description="Read one explicit Devlegate operational log source.",
    )
    logs_commands = logs_parser.add_subparsers(
        dest="logs_source", required=True, parser_class=DevlegateArgumentParser
    )
    service_logs_parser = logs_commands.add_parser(
        "service", help="read the registered service journal"
    )
    execution_logs_parser = logs_commands.add_parser(
        "execution", help="read one execution log"
    )
    execution_logs_parser.add_argument("execution_id", metavar="EXECUTION")
    ticket_logs_parser = logs_commands.add_parser(
        "ticket", help="read all execution logs for one ticket"
    )
    ticket_logs_parser.add_argument("ticket_id", metavar="TICKET")

    def log_tail(value: str) -> int:
        try:
            count = int(value)
        except ValueError as error:
            raise argparse.ArgumentTypeError(
                "tail must be a non-negative integer"
            ) from error
        if count < 0:
            raise argparse.ArgumentTypeError("tail must be a non-negative integer")
        return count

    for log_parser in (service_logs_parser, execution_logs_parser, ticket_logs_parser):
        log_parser.add_argument("--follow", "-f", action="store_true")
        history = log_parser.add_mutually_exclusive_group()
        history.add_argument(
            "--tail", "-t", dest="lines", type=log_tail, metavar="N"
        )
        history.add_argument("--all", action="store_true")
    for log_parser in (execution_logs_parser, ticket_logs_parser):
        log_parser.add_argument("--suppress-markers", action="store_true")
    project_parser = commands.add_parser(
        "project",
        help="inspect and register local projects",
        description="Manage the local Devlegate project registry.",
    )
    project_commands = project_parser.add_subparsers(
        dest="project_action", required=True, parser_class=DevlegateArgumentParser
    )
    list_parser = project_commands.add_parser("list", help="list registered projects")
    add_output_arguments(list_parser)
    resolve_parser = project_commands.add_parser(
        "resolve", help="resolve a registered alias"
    )
    resolve_parser.add_argument("alias", help="registered alias, including @")
    add_output_arguments(resolve_parser)
    identify_parser = project_commands.add_parser(
        "identify", help="identify the registered project for a path"
    )
    identify_parser.add_argument("path", nargs="?", type=Path)
    add_output_arguments(identify_parser)
    alias_parser = project_commands.add_parser(
        "alias", help="register an existing project"
    )
    alias_parser.add_argument("alias", help="local project alias without @")
    alias_parser.add_argument("path", nargs="?", type=Path)
    add_output_arguments(alias_parser)
    rename_parser = project_commands.add_parser(
        "rename", help="rename a local project alias"
    )
    rename_parser.add_argument("old_alias")
    rename_parser.add_argument("new_alias")
    add_output_arguments(rename_parser)
    remove_parser = project_commands.add_parser(
        "remove", help="decommission a registered project without deleting it"
    )
    remove_parser.add_argument("alias", help="registered alias, including @")
    add_output_arguments(remove_parser)
    retry_parser = commands.add_parser(
        "retry",
        help="retry a failed or recoverable execution",
        description="Retry a failed or recoverable ticket execution.",
    )
    retry_parser.add_argument(
        "ticket_id",
        nargs="?",
        help="ticket to retry; omit it to choose from current candidates",
    )
    retry_parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "retire a proven stranded execution and retry the current ticket generation"
        ),
    )
    add_output_arguments(retry_parser)
    drop_parser = commands.add_parser(
        "drop",
        help="retire a blocked execution without applying it",
        description="Retire one blocked execution while preserving its evidence.",
    )
    drop_parser.add_argument(
        "ticket_id",
        nargs="?",
        help="ticket to drop; omit it to choose from current candidates",
    )
    add_output_arguments(drop_parser)
    workspace_parser = commands.add_parser(
        "workspace", help="inventory and prune workspaces",
    )
    workspace_commands = workspace_parser.add_subparsers(
        dest="workspace_command", required=True, parser_class=DevlegateArgumentParser,
    )
    add_output_arguments(workspace_commands.add_parser(
        "ls", help="list resource inventory",
    ))
    prune_parser = workspace_commands.add_parser(
        "prune", help="prune proven done resources",
    )
    mode = prune_parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    prune_parser.add_argument("--limit", type=int, default=100)
    prune_parser.add_argument("--request-id")
    add_output_arguments(prune_parser)
    reset_parser = commands.add_parser("reset", help="start the same ticket anew")
    reset_parser.add_argument("ticket_id")
    add_output_arguments(reset_parser)
    inspect_parser = commands.add_parser("inspect", help="inspect an exact object")
    add_output_arguments(inspect_parser)
    inspect_commands = inspect_parser.add_subparsers(
        dest="object_type", required=True, parser_class=DevlegateArgumentParser,
    )
    for object_type in ("ticket", "execution", "workspace"):
        object_parser = inspect_commands.add_parser(object_type)
        object_parser.add_argument("object_id")
        if object_type == "execution":
            object_parser.add_argument(
                "--prompt", action="store_true",
                help="show the exact retained worker prompt",
            )
        if object_type == "ticket":
            object_parser.add_argument(
                "--exact", action="store_true",
                help="independently observe exact text and path history",
            )
        add_output_arguments(object_parser)
    service_inspect = inspect_commands.add_parser(
        "service", help="observe an exact request without submitting it again",
    )
    service_inspect.add_argument("--request-id", required=True)
    add_output_arguments(service_inspect)
    telemetry = inspect_commands.add_parser(
        "telemetry", help="inspect local measured evidence",
    )
    add_output_arguments(telemetry)
    telemetry_scopes = telemetry.add_subparsers(dest="telemetry_scope", required=True)
    for scope in ("execution", "ticket", "service"):
        scope_parser = telemetry_scopes.add_parser(scope)
        if scope != "service":
            scope_parser.add_argument("object_id")
        scope_parser.add_argument("--limit", type=int, default=20,
                                  help="attempt detail page size (1–50)")
        scope_parser.add_argument("--offset", type=int, default=0,
                                  help="attempt detail offset (0–100000)")
        add_output_arguments(scope_parser)
    abandonment_recover = commands.add_parser(
        "abandonment-recover",
        help="resolve an exact uncertain abandonment analyst or publication",
    )
    abandonment_recover.add_argument("ticket_id")
    abandonment_recover.add_argument("execution_id")
    abandonment_recover.add_argument("--observed-head", required=True)
    abandonment_recover.add_argument("--terminate-analyst", action="store_true")
    add_output_arguments(abandonment_recover)
    reconcile_parser = commands.add_parser(
        "reconcile",
        help="confirm conflict edits or authorize a lineage change",
        description=(
            "The service reconciles ordinary changes automatically. Use status to "
            "see progress and blockers. These commands record explicit decisions."
        ),
    )
    reconcile_commands = reconcile_parser.add_subparsers(
        dest="reconcile_command", parser_class=DevlegateArgumentParser, required=True,
    )
    product_parser = reconcile_commands.add_parser(
        "authorize-product", help="authorize an exceptional product lineage change",
        description=(
            "Authorize transferring one retained execution onto an exact non-linear "
            "product descendant or same-parent replacement, including rewriting its "
            "proven published execution ref if necessary. See status for exact IDs."
        ),
    )
    product_parser.add_argument("ticket_id")
    product_parser.add_argument(
        "--execution", required=True, help="pending execution ID",
    )
    product_parser.add_argument("--to", required=True, help="full product commit ID")
    add_output_arguments(product_parser)
    resolve_parser = reconcile_commands.add_parser(
        "resolve", help="confirm edited source in the waiting conflict candidate",
        description="Confirm source edits in the exact candidate shown by status.",
    )
    resolve_parser.add_argument("ticket_id")
    resolve_parser.add_argument("candidate", metavar="PATH")
    add_output_arguments(resolve_parser)
    control_reconcile_parser = reconcile_commands.add_parser(
        "control",
        help="adopt an explicitly authorized divergent control history",
        description="Adopt an exact externally rewritten control history.",
    )
    control_reconcile_parser.add_argument(
        "--from", dest="from_head", required=True, help="expected local control HEAD"
    )
    control_reconcile_parser.add_argument(
        "--to",
        dest="to_head",
        required=True,
        help="expected fetched remote control HEAD",
    )
    add_output_arguments(control_reconcile_parser)
    control_parser = commands.add_parser(
        "control",
        help="manage workflow history",
        description="Manage the separate Git history that stores workflow data.",
    )
    control_commands = control_parser.add_subparsers(
        dest="control_command", parser_class=DevlegateArgumentParser
    )
    init_parser = control_commands.add_parser(
        "init",
        help="initialize workflow history",
        description="Initialize or attach the separate workflow Git history.",
    )
    add_output_arguments(init_parser)
    return parser


def _run_default_command(
    *,
    project_alias: str | None,
    service_env: Path | None,
    startup_fd: int | None,
) -> int:
    try:
        target = _project_target(alias=project_alias, env_file=service_env)
        assert target is not None
        env_file = target.env_file
        health = _healthy_service(env_file)
        if health is not None:
            _warn_service_version_mismatch(health)
            print("Devlegate service is already running.")
            return 0
        supervisor = SystemdSupervisor()
        store, established = _systemd_authority_established(target, supervisor)
        if established:
            return _start_systemd(target)
        try:
            supervisor.probe_user_manager()
        except SystemdSupervisorError:
            print("systemd user supervision unavailable; running attached")
            return _run_attached_target(
                target,
                host_mode=HostingMode.DIRECT,
                once=False,
                startup_fd=startup_fd,
            )
        try:
            return _start_systemd(target)
        except DevlegateError as error:
            try:
                supervisor.remove(
                    target.locator,
                    env_file=target.env_file,
                    name=_known_systemd_name(target, supervisor, store),
                )
            except SystemdSupervisorError as cleanup_error:
                raise DevlegateError(
                    "systemd startup failed and managed-unit cleanup failed: "
                    f"{cleanup_error}"
                ) from error
            print("systemd user supervision unavailable; running attached")
            return _run_attached_target(
                target,
                host_mode=HostingMode.DIRECT,
                once=False,
                startup_fd=startup_fd,
            )
    except KeyboardInterrupt:
        _notify_startup_failure(KeyboardInterrupt())
        return 130
    except DevlegateError as error:
        _notify_startup_failure(error)
        print(f"devlegate: {error}", file=sys.stderr)
        return 1


def _run_attached_command(
    args: argparse.Namespace,
    *,
    project_alias: str | None,
    startup_fd: int | None,
) -> int:
    try:
        target = _project_target(
            alias=project_alias,
            env_file=args.service_env,
        )
        assert target is not None
        host_mode = _host_mode()
        health = (
            None
            if os.environ.get("DEVLEGATE_RESTART_AUTHORITY_FD") is not None
            else _healthy_service(target.env_file)
        )
        if health is not None:
            _warn_service_version_mismatch(health)
            print("Devlegate service is already running.")
            return 0
        return _run_attached_target(
            target,
            host_mode=host_mode,
            once=args.command == "once",
            startup_fd=startup_fd,
        )
    except KeyboardInterrupt:
        _notify_startup_failure(KeyboardInterrupt())
        return 130
    except DevlegateError as error:
        _notify_startup_failure(error)
        print(f"devlegate: {error}", file=sys.stderr)
        return 1


class _StdoutPipeClosed(Exception):
    """A broken pipe specifically from the CLI's stdout stream."""


class _CLIStdout:
    def __init__(self, stream):
        self._stream = stream

    def __getattr__(self, name):
        return getattr(self._stream, name)

    def write(self, text):
        try:
            return self._stream.write(text)
        except BrokenPipeError as error:
            raise _StdoutPipeClosed from error

    def flush(self):
        try:
            self._stream.flush()
        except BrokenPipeError as error:
            raise _StdoutPipeClosed from error


def main() -> int:
    """Run the CLI, returning 141 when a stdout consumer closes its pipe."""
    stdout = sys.stdout
    sys.stdout = _CLIStdout(stdout)
    try:
        try:
            result = _main()
        except SystemExit:
            sys.stdout.flush()
            raise
        sys.stdout.flush()
        return result
    except _StdoutPipeClosed:
        # The original TextIOWrapper may still contain buffered output. Point its
        # descriptor at /dev/null so interpreter shutdown cannot retry the pipe.
        with open(os.devnull, "w") as null:
            os.dup2(null.fileno(), stdout.fileno())
        return 141
    finally:
        sys.stdout = stdout


def _main() -> int:
    parser = build_parser()
    argv, project_alias = _selector_argv(sys.argv[1:], parser)
    args = parser.parse_args(argv)
    if args.command == "reconcile" and args.reconcile_command in {
        "authorize-product", "resolve",
    }:
        from devlegate.tickets import is_canonical_ticket_name

        if not is_canonical_ticket_name(args.ticket_id + ".md"):
            parser.error(f"invalid ticket ID: {args.ticket_id!r}")
    args.project_alias = project_alias
    startup_fd = _startup_fd()
    match args.command:
        case None:
            if project_alias is not None or args.service_env is not None:
                parser.error(
                    "a command is required when selecting a project; "
                    "use `start` to run the service"
                )
            parser.print_help()
            return 0
        case "start":
            return _run_default_command(
                project_alias=project_alias,
                service_env=args.service_env,
                startup_fd=startup_fd,
            )
        case "version":
            if project_alias is not None or args.service_env is not None:
                parser.error("project selectors are not valid for version")
            value = runtime_identity()
            emit(
                value,
                args.output_format,
                runtime_banner(value),
            )
            return 0
        case "host":
            if project_alias is not None or args.service_env is not None:
                parser.error("project selectors are not valid for host commands")
            try:
                if args.host_action == "install":
                    return _install_host(args)
                if args.host_action == "uninstall":
                    return _uninstall_host(args)
                raise DevlegateError("unsupported host command")
            except DevlegateError as error:
                print(f"devlegate: {error}", file=sys.stderr)
                return 1
        case "foreground" | "once":
            return _run_attached_command(
                args,
                project_alias=project_alias,
                startup_fd=startup_fd,
            )
    if args.command == "control" and args.control_command is None:
        DevlegateArgumentParser(prog="devlegate control").error(
            "a control command is required"
        )
    if args.command == "service":
        try:
            return _systemd_service_command(args)
        except DevlegateError as error:
            print(f"devlegate: {error}", file=sys.stderr)
            return 1
    if args.command == "project":
        if project_alias is not None or args.service_env is not None:
            parser.error("project selectors are not valid for project commands")
        try:
            return _project_command(args)
        except DevlegateError as error:
            print(f"devlegate: {error}", file=sys.stderr)
            return 1
    if args.command == "init":
        if project_alias is not None:
            parser.error("@ALIAS is not valid for init; provide a new alias")
        if args.service_env is not None:
            parser.error("--env is not valid for init; run it from the repository root")
        try:
            alias, env_file, repo = _init_target(args.alias)
            if not env_file.exists():
                try:
                    seed_project_env(env_file)
                except AgentProtocolError as error:
                    raise DevlegateError(str(error)) from error
            devlegate = Devlegate(env_file, read_only=True, repository=repo)
            value = devlegate.init_project_result(args.conflicts)
            target = ProjectRegistry().register(alias, env_file)
            value = {
                **value,
                "command": "init",
                "alias": f"@{target.alias}",
            }
            emit(
                value,
                args.output_format,
                "Initialized and registered Devlegate project; "
                f"rendered {value['rendered']} artifacts as @{target.alias}.",
            )
            return 0
        except (DevlegateError, ProjectRegistryError) as error:
            print(f"devlegate: {error}", file=sys.stderr)
            return 1
    env_file = (args.service_env or Path.cwd() / ".env").expanduser().resolve()
    try:
        target = _project_target(alias=project_alias, env_file=args.service_env)
        assert target is not None
        env_file = target.env_file
        if args.command == "logs":
            return _logs_command(args, target)
        devlegate = None
        if args.command in {"render", "upgrade-templates", "check", "control"}:
            devlegate = Devlegate(env_file, read_only=True, repository=target.repo)
        if args.command == "render":
            value = devlegate.render_result(args.check)
            value = {**value, "command": "render"}
            emit(
                value,
                args.output_format,
                (
                    "Generated agent protocol artifacts are current."
                    if args.check
                    else f"Rendered {value['artifacts']} agent protocol artifacts "
                    f"({value['changed']} changed)."
                ),
            )
            return 0
        if args.command == "upgrade-templates":
            if not args.check and _healthy_service(env_file) is not None:
                raise DevlegateError(
                    "stop the running service before upgrading managed templates"
                )
            value = devlegate.upgrade_templates_result(args.check)
            value = {**value, "command": "upgrade-templates"}
            emit(
                value,
                args.output_format,
                (
                    "Managed role templates are current."
                    if args.check
                    else f"Upgraded {value['templates']} templates and rendered "
                    f"{value['rendered']} artifacts."
                ),
            )
            return 0
        if args.command == "control":
            value = devlegate.control_init_result()
            value = {**value, "command": "control init"}
            control_messages = {
                "already_attached": "Control worktree already attached",
                "attached_existing_remote": "Control worktree attached",
                "initialized_new_control_plane": "Control plane initialized",
            }
            emit(
                value,
                args.output_format,
                f"{control_messages[value['result']]}: {value['control_worktree']}",
            )
            return 0
        if args.command == "status":
            view = _read_only_view(env_file)
            snapshot = view.value
            if snapshot is None:
                payload = {
                    "client": {"version": __version__},
                    "service": {"state": view.service_state,
                                **(view.service_metadata or {})},
                    "diagnostics": view.diagnostics,
                    **(view.committed_workflow or {}),
                    "execution": view.observed_execution,
                }
                if view.owner_progress is not None:
                    payload["owner_progress"] = view.owner_progress
                payload["plan"] = view.owner_plan
                payload["integration"] = view.integration
                payload["reconciliation"] = view.reconciliation
                payload["continuation"] = view.continuation
                if view.live_execution is not None:
                    payload["live_execution"] = view.live_execution
                if view.worker_liveness is not None:
                    payload["worker_liveness"] = view.worker_liveness
                    if isinstance(payload["execution"], dict):
                        payload["execution"] = {
                            **payload["execution"],
                            "worker_liveness": view.worker_liveness,
                        }
                if view.reset is not None:
                    payload["reset"] = view.reset
                text = ""
                if args.output_format == "table":
                    text = _render_hosted_status_text(view)
                emit(payload, args.output_format, text)
                return 1 if (
                    view.owner_plan is not None
                    and view.owner_plan.get("action") == "blocked"
                ) else 0
            assert isinstance(snapshot, StatusSnapshot)
            execution = _execution_projection(snapshot)
            payload = {
                "client": {"version": __version__},
                "service": {"state": view.service_state},
                **snapshot.as_dict(),
            }
            if view.service_failure is not None:
                payload["service"]["failure"] = view.service_failure
            payload["execution"] = {
                **payload["execution"],
                "state": execution["state"],
                "ticket_title": execution["ticket_title"],
            }
            text = ""
            if args.output_format == "table":
                text = _render_status_text(
                    snapshot,
                    view.service_state,
                    execution,
                    view.service_failure,
                    view.service_metadata,
                )
            emit(payload, args.output_format, text)
            return (
                1
                if (
                    view.service_failure is not None
                    or snapshot.plan.action == "blocked"
                )
                else 0
            )
        if args.command == "check":
            result, check_result = devlegate.check_result()
            emit(
                check_result,
                args.output_format,
                _render_check_text(check_result),
            )
            return result
        if args.command == "stop":
            return _stop_service(env_file, args.force)
        if args.command == "restart":
            return _restart_service(env_file, force=args.force)
        if args.command == "retry":
            return _retry_daemon(
                env_file, args.ticket_id, args.output_format, args.force
            )
        if args.command == "drop":
            return _drop_daemon(env_file, args.ticket_id, args.output_format)
        if args.command == "reset":
            return _reset_daemon(env_file, args)
        if args.command == "workspace":
            return _workspace_daemon(env_file, args)
        if args.command == "inspect":
            return _inspect_daemon(env_file, args)
        if args.command == "abandonment-recover":
            return _abandonment_recover_daemon(
                env_file, args.ticket_id, args.execution_id, args.observed_head,
                args.terminate_analyst, args.output_format,
            )
        if args.command == "reconcile":
            if args.reconcile_command == "control":
                return _reconcile_control(
                    env_file, args.from_head, args.to_head, args.output_format
                )
            return _reconciliation_decision(env_file, args)
    except KeyboardInterrupt:
        _notify_startup_failure(KeyboardInterrupt())
        return 130
    except DevlegateError as error:
        _notify_startup_failure(error)
        if args.command == "check":
            print(f"Devlegate {__version__} preflight")
            print(f"FAIL  configuration: {error}\n\nNot ready.")
            return 1
        if isinstance(error, WorkflowBlockedError):
            print(f"devlegate: workflow blocked: {error}", file=sys.stderr)
        else:
            print(f"devlegate: {error}", file=sys.stderr)
        return 1
