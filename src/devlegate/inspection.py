# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Independent bounded committed and local workspace observations."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path
from typing import Literal, TypedDict

from devlegate.abandonment_evidence import (
    EvidenceError,
    _review_disposition,
)
from devlegate.change_explorer import ObservationError, observation_timeout
from devlegate.change_explorer import _git as bounded_git
from devlegate.clean_preview import (
    _blob,
    _control_identity,
    _history,
    _tree,
    observe_git,
)
from devlegate.execution_provenance import lifecycle_commit_is_exact
from devlegate.execution_result import ExecutionReport
from devlegate.execution_workspace import (
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
)
from devlegate.git import resolve_ref_commit
from devlegate.ipc_protocol import MAX_PAYLOAD_BYTES
from devlegate.project_context import load_worker_project_context
from devlegate.prompt_journal import (
    PromptJournalError,
    read_prompt_journal,
    validate_component_manifest,
)
from devlegate.resource_binding import (
    ResourceBinding,
    _safe_path,
    read_only_status_runner,
)
from devlegate.review_provenance import (
    resolve_amended_rework_review,
    resolve_rework_review,
)
from devlegate.tickets import TicketError, is_canonical_ticket_name, parse_ticket_text
from devlegate.worker_prompt import (
    assignment_prompt_component,
    project_prompt_component,
    review_prompt_component,
)

ObjectType = Literal["ticket", "execution", "workspace"]
_FAILURES = (
    ValueError, RuntimeError, OSError, subprocess.SubprocessError,
    ExecutionWorkspaceError,
)


class TicketObservation(TypedDict):
    id: str
    state: str
    type: str
    title: str
    path: str
    blob: str
    text: str
    depends_on: list[str]
    dependencies: list[dict]
    provenance: dict


class _PromptObservation(TypedDict, total=False):
    worker_prompt: dict


class ExecutionObservation(_PromptObservation):
    id: str
    ticket_id: str
    report: dict
    path: str
    blob: str
    publication: str | None
    provenance_state: str
    artifact: dict | None
    review: dict
    control_head: str


class WorkspaceObservation(TypedDict):
    ticket: dict
    resources: dict
    known_progress: dict


def validate_identity(
    object_type: str, object_id: str | None, *, include_prompt: bool = False,
    exact: bool = False,
) -> None:
    if object_type not in ("ticket", "execution", "workspace"):
        raise EvidenceError("unsupported inspection object type")
    if type(include_prompt) is not bool or (
        include_prompt and object_type != "execution"
    ):
        raise EvidenceError("inspection prompt opt-in is boolean and execution-only")
    if type(exact) is not bool or (exact and object_type != "ticket"):
        raise EvidenceError("exact inspection opt-in is boolean and ticket-only")
    if not isinstance(object_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]*", object_id,
    ):
        raise EvidenceError("inspection requires an exact canonical object ID")


@dataclasses.dataclass(frozen=True)
class InspectionView:
    schema: str
    object_type: ObjectType
    object_id: str
    observation: (
        TicketObservation | ExecutionObservation
        | WorkspaceObservation
    )
    blockers: tuple[str, ...] = ()
    informational: bool = True
    mutation_authorized: bool = False

    def as_dict(self) -> dict:
        value = dataclasses.asdict(self)
        value["blockers"] = list(self.blockers)
        return value


def _independent_git(repo, *args, check=True, output_bytes=False):
    # Nonzero identity probes fail closed, including check=False callers.
    raw = bounded_git(repo, *args, limit=MAX_PAYLOAD_BYTES)
    return subprocess.CompletedProcess(
        args, 0, raw if output_bytes else raw.decode("utf-8"), "",
    )


@dataclasses.dataclass(frozen=True)
class _InspectionEvidence:
    """Adapt the shared historical review verifier to the bounded read runner."""

    repo: Path

    def small(self, *args, limit=MAX_PAYLOAD_BYTES):
        return bounded_git(self.repo, *args, limit=limit)


@dataclasses.dataclass(frozen=True)
class _ExecutionInputs:
    repo: Path
    control_worktree: Path
    execution_worktree_root: Path
    state_dir: Path
    _state_key: str
    remote_name: str
    workflow: tuple[tuple[str, str], ...]

    def _workflow_paths(self):
        return dict(self.workflow)


def _capture_control(owner, *, registrations=None):
    control = owner.control_worktree
    head = _independent_git(control, "rev-parse", "HEAD").stdout.strip()
    if resolve_ref_commit(
        owner.repo, f"refs/heads/{owner.control_branch}", runner=_independent_git,
    ) != head:
        raise EvidenceError("control HEAD differs from canonical branch")
    identity = _control_identity(
        owner, control, head, committed_only=True, runner=_independent_git,
        registrations=registrations,
    )
    return head, identity


def _ticket_entries(control, workflow, head, object_id, *, runner):
    paths = [(state, f"{directory}/{object_id}.md")
             for state, directory in workflow.items()]
    tree = _tree(control, head, *(path for _, path in paths), runner=runner)
    # A pathspec can also match a directory. Only the exact canonical file
    # identifies a ticket; a directory at that coordinate is malformed evidence.
    if set(tree) - {path for _, path in paths}:
        raise EvidenceError(f"non-regular canonical evidence: {object_id}")
    return [{"state": state, "path": path, "blob": tree[path]}
            for state, path in paths if path in tree]


def _committed_ticket(control, workflow, head, object_id, *, runner=observe_git):
    """Resolve only the requested object and its direct dependency coordinates."""
    matches = _ticket_entries(control, workflow, head, object_id, runner=runner)
    if len(matches) != 1:
        raise EvidenceError("ticket has no unique canonical committed state")
    entry = matches[0]
    text = _blob(control, entry["blob"], runner=runner)
    ticket = parse_ticket_text(control / entry["path"], entry["state"], text)
    dependencies, blockers = [], []
    for dependency in ticket.depends_on:
        observation_timeout()
        resolution = {"id": dependency, "resolution": "missing", "entries": []}
        try:
            entries = _ticket_entries(
                control, workflow, head, dependency, runner=runner,
            )
            resolution["entries"] = entries
            resolution["resolution"] = (
                "ambiguous" if len(entries) > 1 else "missing"
            )
            if len(entries) == 1:
                item = entries[0]
                parse_ticket_text(
                    control / item["path"], item["state"],
                    _blob(control, item["blob"], runner=runner),
                )
                resolution["resolution"] = "resolved"
        except (EvidenceError, TicketError, UnicodeDecodeError) as error:
            resolution.update(resolution="malformed", diagnostic=str(error))
        if resolution["resolution"] != "resolved":
            blockers.append(
                f"direct dependency {dependency}: {resolution['resolution']}",
            )
        dependencies.append(resolution)
    history = runner(
        control, "log", "--format=%H", "--no-renames", head, "--",
        *(f"{p}/{object_id}.md" for p in workflow.values()),
    ).stdout.splitlines()
    return {
        "id": object_id, "state": entry["state"], "type": ticket.type,
        "title": ticket.title, "path": entry["path"], "blob": entry["blob"],
        "text": text,
        "depends_on": list(ticket.depends_on), "dependencies": dependencies,
        "provenance": {"control_head": head, "history": history},
    }, blockers


def _prompt_review(control, report, workflow, value, sections, *, runner) -> str:
    previous = value.get("reviewed_execution_id")
    fields = (previous, value.get("reviewed_checkpoint"), value.get("review_path"),
              value.get("review_publication"), value.get("review_sha256"))
    invalid = PromptJournalError("Saved prompt review binding is missing or unproven.")
    directive = value["directive"]
    review_section = sections.get("review") if sections is not None else None
    if all(field is None for field in fields):
        if directive == "rework" or review_section is not None:
            raise invalid
        return "none recorded"
    if (directive == "fresh" or (sections is not None and review_section is None)
            or not isinstance(previous, str)
            or not re.fullmatch(r"[0-9a-f]{32}", previous)
            or previous == report.execution_id):
        raise invalid
    admission = report.control_head
    path = f"executions/{report.ticket_id}/{previous}.json"
    try:
        oid = _tree(control, admission, path, runner=runner).get(path)
        if oid is None:
            raise invalid
        prior = ExecutionReport.from_dict(json.loads(
            _blob(control, oid, runner=runner),
        ))
        publication = _history(control, admission, path, oid, runner=runner)
        if (prior.ticket_id != report.ticket_id or prior.execution_id != previous
                or prior.workspace_head != fields[1] or not lifecycle_commit_is_exact(
                    control, publication, prior, todo_path=workflow["todo"],
                    review_path=workflow["review"], runner=runner,
                )):
            raise invalid
    except (*_FAILURES, ObservationError) as error:
        raise invalid from error
    for historical, resolver in ((False, resolve_rework_review),
                                 (True, resolve_amended_rework_review)):
        try:
            binding = resolver(
                control, admission, publication, prior, workflow_paths=workflow,
                runner=runner,
            )
        except (*_FAILURES, ObservationError):
            continue
        if fields[2:] != (binding.path, binding.publication, binding.sha256):
            continue
        if review_section is not None:
            title, body = review_prompt_component(
                binding.content, historical,
            )
            # Existing saved prompts included a generated provenance header.
            # Prove those exact historical bytes as well as today's undecorated
            # feedback; source identity is independently verified above.
            lines = body.splitlines(keepends=True)
            legacy = "".join([
                lines[0],
                f"Source: {binding.path} (sha256:{binding.sha256})\n\n",
                *lines[1:],
            ])
            if review_section not in (
                f"## {title}\n{body}".encode(),
                f"## {title}\n{legacy}".encode(),
            ):
                continue
        return "historical" if historical else "verified"
    raise invalid


def _prompt_assignment(control, path, oid, section) -> None:
    try:
        raw = bounded_git(control, "cat-file", "blob", oid, limit=MAX_PAYLOAD_BYTES)
        # Match the universal newlines used by the runtime's Path.read_text().
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        ticket = parse_ticket_text(control / path, "todo", text)
        body = assignment_prompt_component(ticket.body)
    except (*_FAILURES, ObservationError) as error:
        raise PromptJournalError(
            "Cannot read the admitted ticket for prompt validation."
        ) from error
    if section != f"## Assigned Work\n{body}".encode():
        raise PromptJournalError("Saved assignment differs from the admitted ticket.")


def _prompt_project(repo, admitted_base, value, sections) -> str:
    # The manifest's source details are validated privately, never returned.
    project = next(component for component in value["components"]
                   if component["kind"] == "project")["source"]
    invalid = PromptJournalError("Saved project component provenance is unproven.")
    if not isinstance(project, dict) or project.get("commit") != admitted_base:
        raise invalid
    try:
        body, expected = project_prompt_component(
            load_worker_project_context(repo, admitted_base),
        )
    except _FAILURES as error:
        raise invalid from error
    expected_section = (
        f"## Project Worker Instructions\n{body}".encode() if body else None
    )
    if project != expected or sections.get("project") != expected_section:
        raise invalid
    return "pinned"


def _observe_prompt(
    owner, report, workflow, *, proved, admission, runner,
) -> dict:
    try:
        value, prompt = read_prompt_journal(owner.state_dir, report.execution_id)
    except FileNotFoundError:
        return {"status": "missing"}
    except OSError:
        return {"status": "unavailable",
                "reason": "Cannot safely read the local prompt journal."}
    except PromptJournalError as error:
        return {"status": "unavailable", "reason": str(error)}
    try:
        if (value.get("execution_id") != report.execution_id
                or value.get("ticket_id") != report.ticket_id):
            raise PromptJournalError("Prompt journal execution or ticket mismatch.")
        if ("project_key" in value and value["project_key"] != owner._state_key
                or "project_key" not in value and admission is None):
            raise PromptJournalError("Saved prompt project is foreign or unproven.")
        if not proved or value.get("admitted_control_head") != report.control_head:
            raise PromptJournalError("Saved prompt admission does not match control.")
        sections = validate_component_manifest(value, prompt)
        project_source = None
        if sections is not None:
            if admission is None:
                raise PromptJournalError("Independent prompt admission is unproven.")
            admitted_base, ticket_blob = admission
            _prompt_assignment(
                owner.control_worktree, f"{workflow['todo']}/{report.ticket_id}.md",
                ticket_blob, sections["assignment"],
            )
            project_source = _prompt_project(owner.repo, admitted_base, value, sections)
        review_binding = _prompt_review(
            owner.control_worktree, report, workflow, value, sections, runner=runner,
        )
    except PromptJournalError as error:
        return {"status": "unavailable", "reason": str(error)}
    result = {
        "status": "present", "sha256": value["prompt_sha256"],
        "directive": value["directive"], "delivery": value["delivery"],
        "project_binding": "journal" if "project_key" in value else "local generation",
        "review_binding": review_binding,
        "manifest": "validated" if sections is not None else "absent",
    }
    if sections is None:
        result.update(text_status="unavailable", text_reason=(
            "Saved prompt has no component manifest; "
            "independent text proof is unavailable."
        ))
    else:
        result.update(components=list(sections), project_component=project_source,
                      text=value["prompt"], text_status="available")
    return result


def _execution(
    owner, head: str, object_id: str, identity: dict, *, include_prompt: bool,
    runner,
) -> tuple[ExecutionObservation, list[str]]:
    control = owner.control_worktree
    # Resolve the full ID by canonical artifact path, never by prefix, SHA,
    # runtime cursor, sorting filenames, or the latest ticket attempt.
    tree = _tree(control, head, "executions", runner=runner)
    matches = [(path, oid) for path, oid in tree.items()
               if len(Path(path).parts) == 3 and Path(path).name == f"{object_id}.json"]
    if len(matches) != 1:
        raise EvidenceError("execution has no unique canonical committed report")
    path, oid = matches[0]
    report = ExecutionReport.from_dict(json.loads(_blob(control, oid, runner=runner)))
    if report.execution_id != object_id or path != (
        f"executions/{report.ticket_id}/{object_id}.json"
    ):
        raise EvidenceError("report identity disagrees with canonical path")
    blockers = []
    publication = None
    provenance = "unproven"
    workflow = owner._workflow_paths()
    try:
        publication = _history(control, head, path, oid, runner=runner)
        if not lifecycle_commit_is_exact(
            control, publication, report, todo_path=workflow["todo"],
            review_path=workflow["review"], runner=runner,
        ):
            raise EvidenceError("report publication is not an exact lifecycle")
        provenance = "proved"
    except _FAILURES as error:
        blockers.append(str(error))
    review_path = f"reviews/{report.ticket_id}/{object_id}.md"
    reviews = _tree(control, head, review_path, runner=runner)
    review: dict = {"state": "absent"}
    if review_path in reviews:
        review_oid = reviews[review_path]
        review = {"state": "unproven", "path": review_path, "blob": review_oid,
                  "text": _blob(control, review_oid, runner=runner)}
        try:
            revision = _history(control, head, review_path, review_oid, runner=runner)
            if provenance != "proved":
                raise EvidenceError("review report publication is unproven")
            decision, binding = _review_disposition(
                _InspectionEvidence(control), report=report, publication=publication,
                revision=revision, review_oid=review_oid,
                todo_path=workflow["todo"], review_path=workflow["review"],
                backlog_path=workflow["backlog"],
                accepted_path=workflow["accepted"],
            )
            review.update(state="proved", publication=revision,
                          decision=decision, binding=binding)
        except _FAILURES as error:
            blockers.append(f"review unproven: {error}")
    else:
        # Existence of one exact-path change is sufficient to distinguish never
        # published from deleted feedback. Do not materialize historical blobs.
        if runner(
            control, "log", "-1", "--format=%H", "--full-history", head, "--",
            review_path,
        ).stdout.strip():
            review["state"] = "deleted"
            blockers.append("historical immutable review disappeared")
    artifact_observation = None
    if report.report_artifact is not None:
        artifact = report.report_artifact
        artifact_oid = tree.get(artifact)
        if artifact_oid is None:
            blockers.append("immutable checkpoint artifact is missing")
        else:
            content = runner(
                control, "cat-file", "blob", artifact_oid, output_bytes=True,
            ).stdout
            artifact_observation = {"path": artifact, "blob": artifact_oid,
                                    "state": "unproven"}
            digest_matches = hashlib.sha256(content).hexdigest() == report.report_sha256
            try:
                _history(control, head, artifact, artifact_oid, runner=runner)
            except _FAILURES as error:
                blockers.append(str(error))
            else:
                if digest_matches:
                    artifact_observation["state"] = "proved"
            if not digest_matches:
                blockers.append("checkpoint artifact digest mismatch")
    result = {
        "id": object_id, "ticket_id": report.ticket_id,
        "report": report.as_dict(), "path": path, "blob": oid,
        "publication": publication, "provenance_state": provenance,
        "artifact": artifact_observation, "review": review, "control_head": head,
    }
    if include_prompt:
        result["worker_prompt"] = _execution_prompt(
            owner, report, object_id, identity, workflow,
            proved=provenance == "proved", runner=runner,
        )
    return result, blockers


def _execution_prompt(
    owner, report, object_id, identity, workflow, *, proved, runner,
):
    """Local admission and journal proofs exist only for explicit prompt reads."""
    control = owner.control_worktree
    prompt_admission = None
    admission_error = None
    try:
        manager = ExecutionWorkspaceManager(
            owner.repo, owner.execution_worktree_root, report.ticket_id,
            runner=runner,
        )
        binding = ResourceBinding.for_generation(
            manager, object_id, report.resource_generation,
        )
        intent = binding.intent
        if (intent["generation"] != report.resource_generation
            or intent["control"] != report.control_head
            or intent["path"] != report.execution_path
            or intent["ref"] != f"refs/heads/{report.execution_branch}"
            or intent["remote"] != owner.remote_name
            or manager.branch != report.execution_branch):
            raise EvidenceError("report and independent generation disagree")
        admission_path = f"{workflow['todo']}/{report.ticket_id}.md"
        admitted_blob = _tree(
            control, report.control_head, admission_path, runner=runner,
        ).get(admission_path)
        if admitted_blob != intent["ticket_blob"]:
            raise EvidenceError("generation ticket blob differs from admission")
        # The intent belongs to this attempt (including a new resume after a
        # reconciliation). Use its admission, not the predecessor's base,
        # a later effective workspace base, or the journal's chosen commit.
        if intent["base"] != report.code_base_head:
            raise EvidenceError("report and independent generation disagree")
        if intent["common"] == identity["common"]:
            prompt_admission = intent["base"], intent["ticket_blob"]
    except ObservationError:
        # Optional local admission cannot hide independently proved committed
        # evidence. Do not expose Git diagnostics supplied by local artifacts.
        admission_error = "Independent generation admission read unavailable."
    except _FAILURES as error:
        admission_error = f"Independent generation unproven: {error}"
    prompt = _observe_prompt(
        owner, report, workflow, proved=proved,
        admission=prompt_admission, runner=runner,
    )
    if admission_error is not None:
        prompt["admission_reason"] = admission_error
    return prompt


def inspect_committed_ticket(owner, object_id: str) -> dict:
    """Independent immutable evidence; no mutable checkout or owner authority."""
    control = owner.control_worktree
    head, _identity = _capture_control(owner)
    observation, blockers = _committed_ticket(
        control, owner._workflow_paths(), head, object_id,
        runner=_independent_git,
    )
    return InspectionView(
        "devlegate.inspect-ticket.v2", "ticket", object_id, observation,
        tuple(sorted(set(blockers))),
    ).as_dict()


def inspect_committed_execution(owner, object_id: str, *, include_prompt=False) -> dict:
    """Exact committed attribution, with separately labelled local evidence."""
    inputs = _ExecutionInputs(
        owner.repo, owner.control_worktree, owner.execution_worktree_root,
        owner.state_dir, owner._state_key, owner.remote_name,
        tuple(owner._workflow_paths().items()),
    )
    head, identity = _capture_control(owner)
    observation, blockers = _execution(
        inputs, head, object_id, identity, include_prompt=include_prompt,
        runner=_independent_git,
    )
    return InspectionView(
        "devlegate.inspect-execution.v2", "execution", object_id,
        observation, tuple(sorted(set(blockers))),
    ).as_dict()


def inspect_object(
    owner, object_type: ObjectType, object_id: str | None, *,
    include_prompt: bool = False,
) -> dict:
    validate_identity(object_type, object_id, include_prompt=include_prompt)
    if object_type == "ticket":
        assert object_id is not None
        return inspect_committed_ticket(owner, object_id)
    if object_type == "execution":
        assert object_id is not None
        return inspect_committed_execution(
            owner, object_id, include_prompt=include_prompt,
        )
    if object_type == "workspace":
        assert object_id is not None
        return inspect_local_workspace(owner, object_id)
    raise EvidenceError("unsupported inspection object type")


def _workspace_git(repo, *args, check=True, input_text=None):
    _safe_path(repo)
    raw = bounded_git(
        repo, "--no-optional-locks", "-c", "core.hooksPath=/dev/null",
        "-c", "core.untrackedCache=false", *args, limit=MAX_PAYLOAD_BYTES,
        policy_config=True,
        input_bytes=None if input_text is None else input_text.encode("utf-8"),
    )
    return subprocess.CompletedProcess(args, 0, raw.decode("utf-8"), "")


def _topology_file(path):
    observation_timeout()
    _safe_path(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise EvidenceError("nonregular Git topology file")
    with os.fdopen(descriptor, "rb") as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise EvidenceError("Git topology file exceeds observation limit")
    return raw.decode("utf-8").strip()


def _workspace_topology(path, common):
    """Recognize links before running any Git command inside the requested path."""
    value = _topology_file(path / ".git")
    if not value.startswith("gitdir: "):
        raise EvidenceError("foreign workspace Git topology")
    admin = Path(value[8:])
    if not admin.is_absolute():
        admin = path / admin
    _safe_path(admin)
    admin = admin.resolve()
    if admin.parent != common / "worktrees":
        raise EvidenceError("foreign workspace administrative directory")
    if (admin / _topology_file(admin / "commondir")).resolve() != common or (
        Path(_topology_file(admin / "gitdir")) != path / ".git"
    ):
        raise EvidenceError("foreign workspace administrative links")
    return admin


def _local_ticket_state(control, workflow, head, object_id):
    entries = _ticket_entries(
        control, workflow, head, object_id, runner=_independent_git,
    )
    result = {
        "resolution": "missing" if not entries else "ambiguous",
        "state": None, "entries": entries,
    }
    if len(entries) == 1:
        entry = entries[0]
        parse_ticket_text(control / entry["path"], entry["state"],
                          _blob(control, entry["blob"], runner=_independent_git))
        result.update(resolution="resolved", state=entry["state"])
    return result


def inspect_local_workspace(owner, object_id: str) -> dict:
    """A current local sample, without history, custody or disposal eligibility."""
    head, _identity = _capture_control(owner)
    ticket = _local_ticket_state(
        owner.control_worktree, owner._workflow_paths(), head, object_id,
    )
    if ticket["resolution"] != "resolved":
        raise EvidenceError("ticket has no unique canonical committed state")
    state, ticket_path = ticket["state"], ticket["entries"][0]["path"]
    progress = owner.service_snapshot()
    relevant = progress.selected_ticket_id == object_id
    known_progress = {
        "source": "last published owner progress; may be stale",
        "ticket_id": progress.selected_ticket_id if relevant else None,
        "execution_id": progress.execution_id if relevant else None,
        "phase": progress.phase if relevant else None,
        "stage": progress.execution_stage if relevant else None,
        "worker_running": progress.worker_running if relevant else None,
    }
    admin = None

    def local_git(repo, *args, **kwargs):
        if repo == manager.path:
            if _workspace_topology(repo, common) != admin:
                raise EvidenceError(
                    "workspace administrative links changed; retry query"
                )
        elif repo != manager.repo:
            # Submodules must point into this worktree's own module hierarchy.
            # Refuse substituted clones before running even an identity probe.
            value = _topology_file(repo / ".git")
            if not value.startswith("gitdir: ") or admin is None:
                raise EvidenceError("foreign submodule Git topology")
            target = repo / value[8:]
            _safe_path(target)
            if not target.resolve().is_relative_to(admin / "modules"):
                raise EvidenceError("foreign submodule administrative directory")
        return _workspace_git(repo, *args, **kwargs)

    runner = read_only_status_runner(local_git)
    manager = ExecutionWorkspaceManager(
        owner.repo, owner.execution_worktree_root, object_id, runner=runner,
    )
    subject = ResourceBinding.store(manager).latest_workspace(object_id)
    if subject is not None:
        ResourceBinding.from_subject(manager, subject)
    resources = {
        "path": str(manager.path), "path_state": "unavailable",
        "topology": "unknown", "registration": None,
        "registration_state": "unavailable",
        "local_ref": f"refs/heads/{manager.branch}", "local_state": "unavailable",
        "local_head": None, "branch": None, "head": None,
        "locked": None, "administrative_conflicts": None, "dirty": "unknown",
    }
    blockers = []

    def path_metadata():
        _safe_path(manager.path)
        try:
            return manager.path.lstat()
        except FileNotFoundError:
            return None

    def coordinates():
        registrations = manager._registrations()
        refs = _workspace_git(
            owner.repo, "for-each-ref", "--format=%(refname) %(objectname) %(symref)",
            resources["local_ref"],
        ).stdout.splitlines()
        exact = [line for line in refs if line.split()[0] == resources["local_ref"]]
        return registrations, exact

    try:
        metadata = path_metadata()
        resources["path_state"] = "absent" if metadata is None else "present"
        registrations, refs = coordinates()
        registration = registrations.get(manager.path)
        resources.update(registration=registration,
            registration_state="observed" if registration else "absent", locked=(
            "locked" in registration if registration is not None else False
        ), local_state="observed" if refs else "absent",
            local_head=refs[0].split()[1] if refs else None)
        for path, entry in registrations.items():
            if entry.get("branch") == manager.branch and path != manager.path:
                blockers.append(f"local branch is registered at another path: {path}")
        if refs and len(refs[0].split()) != 2:
            raise EvidenceError("local execution ref is symbolic; inspect local ref")
        if metadata is None:
            resources["topology"] = "absent"
            if registration:
                blockers.append(
                    "workspace is absent with retained registration; "
                    "inspect workspace ls"
                )
        elif not stat.S_ISDIR(metadata.st_mode) or registration is None:
            resources["topology"] = "foreign"
            raise EvidenceError("present path is not a recognized registered workspace")
        else:
            common = Path(_workspace_git(
                owner.repo, "rev-parse", "--path-format=absolute", "--git-common-dir",
            ).stdout.strip())
            try:
                admin = _workspace_topology(manager.path, common)
            except EvidenceError:
                resources["topology"] = "foreign"
                raise
            resources["topology"] = "recognized"
            conflicts = [str(candidate) for root in (common, admin)
                         for candidate in root.glob("*.lock")]
            conflicts.extend(name for name in (
                "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
                "rebase-apply", "sequencer", "BISECT_LOG",
            ) if (admin / name).exists() or (admin / name).is_symlink())
            resources["administrative_conflicts"] = sorted(conflicts)
            workspace = manager._validate_existing(
                registration, "", verify_status=False,
            )
            resources.update(branch=workspace.branch, head=workspace.head)
            if resources["locked"] or conflicts or "prunable" in registration:
                raise EvidenceError(
                    "locked or conflicting Git state; finish local Git operation"
                )
            if relevant and progress.worker_running:
                raise EvidenceError(
                    "active worker in published progress; cleanliness not sampled"
                )
            workspace = manager._validate_existing(registration, "")
            manager.verify_submodules(workspace)
            resources["dirty"] = workspace.dirty
        after = path_metadata()
        def identity(value):
            return (value.st_dev, value.st_ino, value.st_mode,
                    value.st_mtime_ns, value.st_ctime_ns) if value else None
        if identity(after) != identity(metadata):
            resources.update(path_state="unavailable", topology="unknown")
            raise EvidenceError(
                "workspace path changed during observation; retry query"
            )
        if coordinates() != (registrations, refs):
            raise EvidenceError(
                "workspace or ref changed during observation; retry query"
            )
    except (*_FAILURES, ObservationError) as error:
        resources["dirty"] = "unknown"
        if "symlink" in str(error):
            resources.update(path_state="unsafe", topology="unsafe")
        blockers.append(f"local observation partial: {error}")
    return InspectionView(
        "devlegate.inspect-workspace.v3", "workspace", object_id,
        {"ticket": {"id": object_id, "state": state, "path": ticket_path,
                    "control_head": head},
         "resources": resources, "known_progress": known_progress},
        tuple(blockers),
    ).as_dict()


def local_workspace_inventory(owner, *, limit: int) -> dict:
    """One bounded local coordinate sample, never a disposal authorization.

    Registration HEADs and refs are sampled separately, not an atomic snapshot.
    No commands run inside candidate paths (which may be foreign or symlinks).
    """
    root = owner.execution_worktree_root.absolute() / "work"
    _safe_path(root)
    workflow = dict(owner._workflow_paths())
    scope = ("configured cycle slots, relevant local registrations "
             "and execution refs")
    prefix = "refs/heads/devlegate/work/"
    rows = {}
    diagnostics = []

    def recognized(value):
        return value if is_canonical_ticket_name(value + ".md") else None

    def ref_ticket(value):
        parts = value.split("/")
        if len(parts) == 1:
            return recognized(value)
        if (len(parts) == 2 and len(parts[1]) == 64
                and all(char in "0123456789abcdef" for char in parts[1])):
            return recognized(parts[0])
        return None

    def row(path, ticket_id=None):
        key = str(path)
        if key not in rows:
            if len(rows) >= 10000:
                raise EvidenceError("local inventory discovery exceeds 10000 resources")
            rows[key] = {
                "ticket_id": ticket_id, "path": key, "status": "unproven",
                "resources": {"worktree": "unknown", "local_ref": "unknown"},
                "registration_state": "absent at registration sample",
                "head": None, "branch": None,
                "local_ref": None, "local_head": None, "locked": None,
            }
        elif ticket_id and rows[key]["ticket_id"] not in (None, ticket_id):
            rows[key]["coordinate_conflict"] = True
        elif ticket_id:
            rows[key]["ticket_id"] = ticket_id
        return rows[key]

    try:
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            with os.scandir(descriptor) as entries:
                for entry in entries:
                    observation_timeout()
                    nested = False
                    if (recognized(entry.name)
                            and entry.is_dir(follow_symlinks=False)):
                        child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY
                                        | os.O_NOFOLLOW, dir_fd=descriptor)
                        try:
                            with os.scandir(child) as slots:
                                for slot in slots:
                                    observation_timeout()
                                    if ref_ticket(f"{entry.name}/{slot.name}"):
                                        item = row(root / entry.name / slot.name,
                                                   entry.name)
                                        item["directory_entry_observed"] = True
                                        nested = True
                        finally:
                            os.close(child)
                    if nested:
                        continue
                    item = row(root / entry.name, recognized(entry.name))
                    item["directory_entry_observed"] = True
        finally:
            os.close(descriptor)
    except FileNotFoundError:
        diagnostics.append("configured workspace root missing at directory sample")

    # -z avoids Git's pathname quoting and preserves the lexical registered path.
    output = _workspace_git(
        owner.repo, "worktree", "list", "--porcelain", "-z",
    ).stdout
    canonical_registrations = ExecutionWorkspaceManager._parse_worktree_porcelain(
        output, nul=True, lexical=True,
    )
    for path, registration in canonical_registrations.items():
        observation_timeout()
        branch = ("refs/heads/" + registration["branch"]
                  if "branch" in registration else "")
        ticket_id = (ref_ticket(branch[len(prefix):])
                     if branch.startswith(prefix) else None)
        if path.parent != root and not branch.startswith(prefix):
            continue
        item = row(path, (ticket_id or recognized(path.name))
                   if path.parent == root else ticket_id)
        item.update(registration_state="observed", head=registration.get("head"),
                    branch=branch or None, locked="locked" in registration)
        for field in ("locked", "prunable", "detached", "bare"):
            if field in registration:
                key = field + "_reason" if field == "locked" else field
                item[key] = registration[field]

    head, _identity = _capture_control(owner, registrations=canonical_registrations)

    refs = {}
    output = _workspace_git(
        owner.repo, "for-each-ref",
        "--format=%(refname) %(objectname) %(symref)", prefix,
    ).stdout
    for line in output.splitlines():
        observation_timeout()
        fields = line.split()
        if len(fields) not in (2, 3) or not fields[0].startswith(prefix):
            raise EvidenceError("malformed local execution ref")
        ref, oid = fields[:2]
        refs[ref] = (oid, len(fields) == 3)
        row(root / ref[len(prefix):], ref_ticket(ref[len(prefix):]))["local_ref"] = ref

    tickets = {}
    selected = sorted(rows.values(), key=lambda item: item["path"])[:limit]
    for item in selected:
        observation_timeout()
        ticket_id = item["ticket_id"]
        if ticket_id not in tickets:
            ticket = {"resolution": "unrecognized", "state": None}
            if ticket_id:
                try:
                    ticket = _local_ticket_state(
                        owner.control_worktree, workflow, head, ticket_id,
                    )
                except (*_FAILURES, ObservationError) as error:
                    ticket = {"resolution": "malformed or unavailable", "state": None,
                              "diagnostic": str(error)}
            tickets[ticket_id] = ticket
        item["ticket"] = tickets[ticket_id]
        directory_entry_observed = item.pop("directory_entry_observed", False)
        path = Path(item["path"])
        try:
            _safe_path(path.parent)
            metadata = path.lstat()
            item["resources"]["worktree"] = (
                "symlink; not followed" if stat.S_ISLNK(metadata.st_mode)
                else "present directory" if stat.S_ISDIR(metadata.st_mode)
                else "present non-directory"
            )
        except FileNotFoundError:
            item["resources"]["worktree"] = "absent at path sample"
            if directory_entry_observed:
                diagnostics.append(
                    f"workspace disappeared after directory sample: {path}"
                )
        except (OSError, EvidenceError, ExecutionWorkspaceError) as error:
            item["resources"]["worktree"] = f"unavailable: {error}"
            diagnostics.append(
                f"workspace path observation unavailable: {path}: {error}"
            )
        relative = path.relative_to(root) if path.is_relative_to(root) else None
        ref = item["local_ref"] or (
            prefix + relative.as_posix() if relative is not None and ticket_id else None
        )
        if ref in refs:
            item.update(local_ref=ref, local_head=refs[ref][0],
                        symbolic_ref=refs[ref][1])
            item["resources"]["local_ref"] = "observed"
        else:
            item["resources"]["local_ref"] = "absent at ref sample"
        item["coordinate_conflict"] = bool(item.get("coordinate_conflict") or (
            item["head"] and item["local_head"] and item["head"] != item["local_head"]
        ) or (ticket_id and item["branch"] and item["branch"] != ref))
        if (item["ticket"]["resolution"] == "resolved"
                and item["ticket"]["state"] != "done"
                and not item["coordinate_conflict"]):
            item.update(status="outside-policy", reason="committed ticket is not done")
        else:
            item["reason"] = "advisory local candidate; actual apply checks required"
    progress = owner.service_snapshot()
    return {
        "schema": "devlegate.workspace-inventory.v2", "dry_run": True,
        "control_head": head, "workspace_root": str(root), "scope": scope,
        "scan_complete": not diagnostics and len(rows) <= limit,
        "truncated": len(rows) > limit, "limit": limit,
        "diagnostics": diagnostics, "decisions": selected,
        "upstream": "unknown; not checked; remote-only resources outside local scope",
        "proof": ("topology, custody, cleanliness and administrative conflicts "
                  "not checked"),
        "consistency": ("non-atomic local samples; paths, registrations and refs "
                        "may change"),
        "known_progress": {
            "source": "last published owner progress; may be stale",
            "ticket_id": progress.selected_ticket_id,
            "execution_id": progress.execution_id,
            "phase": progress.phase, "worker_running": progress.worker_running,
        },
    }
