# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Runtime and orchestration implementation for Devlegate."""

import copy
import dataclasses
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import ExitStack, contextmanager, nullcontext
from functools import cache
from pathlib import Path
from types import SimpleNamespace

from devlegate import __version__
from devlegate.abandonment_admission import (
    AbandonmentAdmission,
    current_cycle_pins,
    observe_resources,
    require_quiescence,
)
from devlegate.abandonment_evidence import (
    EvidenceError,
    OwnerGitEvidence,
    build_abandonment_evidence,
)
from devlegate.abandonment_publication import (
    change_digests,
    first_parent_contains,
    make_transaction,
    proposal_files,
    reconcile_transaction,
    resolve_review,
    terminal_changes,
    verify_proposal,
    verify_terminal,
    verify_transaction,
)
from devlegate.abandonment_refs import (
    MissingPin,
    create_pin,
    inventory,
    require_pin,
)
from devlegate.active_transfer import (
    ActiveTransfer,
    advance_pending,
    plan_transfer,
    planned_progress,
    requires_retry,
    retain_stale_install,
)
from devlegate.agent_protocol import (
    AgentProtocolError,
    RenderContext,
    initialize_project,
    render_project,
    upgrade_project_templates,
)
from devlegate.blackboard_channel import BlackboardChannel
from devlegate.blackboard_store import BlackboardStore
from devlegate.change_channel import RevisionChannel
from devlegate.change_revisions import (
    Checkpoint,
    RevisionUnavailable,
    published_checkpoint_history,
)
from devlegate.cleanup_dependency import (
    accepted_integration_dependency_reason,
    snapshot_integration,
)
from devlegate.commit_messages import (
    checkpoint_message,
    integration_message,
    lifecycle_message,
)
from devlegate.control_git_workflow import (
    ControlGitWorkflowError,
    attach_existing_control,
    bootstrap_control,
    sync_control,
)
from devlegate.evidence_channel import EvidenceSocket
from devlegate.evidence_worker import (
    EvidenceWorkspace,
    analysis_prompt,
    validate_analysis_claim,
)
from devlegate.execution_containment import ContainmentError
from devlegate.execution_provenance import (
    ExecutionProvenanceError,
    lifecycle_commit_is_exact,
    report_publication_facts,
    resolve_accepted_execution_report,
    retained_report,
)
from devlegate.execution_result import (
    ExecutionReport,
    ExecutionReportError,
    ExecutionReportStore,
    build_execution_report,
    new_execution_id,
)
from devlegate.execution_workspace import (
    ExecutionWorkspace,
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
    WorkspaceInspection,
)
from devlegate.git import (
    GitAncestryError,
    GitObservationError,
    GitRunner,
    _is_object_id,
    add_all,
    ahead_behind,
    branch_name,
    commit_changes,
    commit_parents,
    commit_range,
    create_ref_if_absent,
    delete_branch_if_unoccupied,
    fetch_ref,
    file_history_commit,
    hash_object,
    history_commits,
    is_ancestor,
    merge_fast_forward,
    parent_commit,
    path_object,
    push_refs,
    read_object,
    read_path,
    remote_exists,
    remote_ref,
    reset_hard,
    resolve_commit,
    resolve_object,
    resolve_ref_commit,
    run_git,
    update_ref,
    working_tree_status,
    worktree_paths,
    worktree_root,
)
from devlegate.git import (
    changed_paths as git_changed_paths,
)
from devlegate.git import (
    commit as git_commit,
)
from devlegate.git import (
    merge_base as git_merge_base,
)
from devlegate.opencode_adapter import OpenCodeAdapter, PreparedBlackboard
from devlegate.operational_log import service_log
from devlegate.platform_support import HOSTED_RUNTIME_ERROR, hosted_runtime_supported
from devlegate.project_context import (
    ProjectContextError,
    load_project_context,
    load_worker_project_context,
)
from devlegate.reconciliation import (
    has_valid_evidence_identity,
    reconciliation_evidence_ref,
)
from devlegate.recovery import classify_stage
from devlegate.recovery_transactions import (
    reconcile_control_lineage,
    recover_stranded_execution,
)
from devlegate.recovery_workflow import (
    WorkflowRecoveryError,
    recover_accepted_integration,
    recover_checkpoint_publication,
    recover_lifecycle_report,
)
from devlegate.recovery_workspace import inspect_bound_workspace
from devlegate.resource_binding import ResourceBinding, ResourceProof, UnprovenResource
from devlegate.review_provenance import (
    ReviewBinding,
    ReviewProvenanceError,
    acquire_review_interval,
    advance_review_disposition,
    disposition_paths,
    require_consumed_review,
    restore_review_binding,
    retained_rework_binding,
    review_interval,
)
from devlegate.runtime_locator import (
    RuntimeLocator,
    RuntimeLocatorError,
    read_env,
    repository_root,
)
from devlegate.runtime_state_validation import (
    DevlegateError,
    _is_git_identity,
    _worker_identity_from_value,
    validate_state_invariant,
)
from devlegate.runtime_store import (
    AdmissionRequest,
    DeliveryUpdate,
    ExecutionAdmission,
    ReportPublication,
    ReviewDisposition,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)
from devlegate.status_projection import blocked_tickets
from devlegate.ticket_cycle import Reopening, latest_reopening
from devlegate.tickets import (
    WORKFLOW_STATES,
    Ticket,
    TicketError,
    TicketStore,
    is_canonical_ticket_name,
    load_ticket_store,
    validate_workflow_transition,
)
from devlegate.transfer_transaction import (
    ReworkTransfer,
    automatic_target,
    origin_digest,
    waiting_message,
)
from devlegate.worker_activity import (
    WatchdogPolicy,
    WorkerActivity,
)
from devlegate.worker_attempt import (
    NO_START_HOLD,
    NoStartDispatch,
    WorkerAttempt,
    WorkerAttemptError,
    WorkerAttemptState,
)
from devlegate.worker_egress import WorkerRunResult
from devlegate.worker_prompt import (
    WorkDirective,
    WorkerPromptInput,
    mark_worker_prompt_sent,
    render_worker_prompt,
    worker_prompt_sha256,
    write_worker_prompt_artifact,
)
from devlegate.worker_supervisor import (
    WorkerAdmissionClosed,
    WorkerProcessIdentity,
    WorkerSupervisionError,
    WorkerSupervisor,
    observe_worker_identity,
)
from devlegate.workflow_projection import (
    WorkflowProjection,
    WorkflowProjectionCache,
    working_workflow_fingerprint,
)


class AdmissionOutcomeUnknown(DevlegateError):
    """The owner may have committed authority or a domain effect."""

    code = "outcome_unknown"

    def __init__(
        self, request_id: str, detail: str | None = None, *, method: str | None = None,
    ) -> None:
        recovery = (
            f"transport request id: {request_id}; use `devlegate service status` "
            "with the same configuration for canonical domain evidence "
            if method in {"stop", "restart", "reset"} else
            "inspect with "
            f"`devlegate inspect service --request-id {request_id}` "
        )
        super().__init__(
            "service admission outcome is unknown; " + recovery +
            "before submitting another mutation"
            + (f": {detail}" if detail else "")
        )


class AdmissionRejected(DevlegateError):
    """A definite native-admission refusal with a machine-readable reason."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class WorkflowBlockedError(DevlegateError):
    """The repository cannot currently be interpreted safely for scheduling."""


class WorkspacePreparationBlockedError(DevlegateError):
    """A ticket workspace cannot be prepared without operator action."""


class ShutdownInterrupted(Exception):
    """A requested shutdown interrupted a foreground Git child."""


@dataclasses.dataclass(frozen=True)
class IterationIntent:
    """Explicit operator intent supplied to one scheduler iteration."""

    retry_ticket_id: str | None = None
    force_retry: bool = False


@dataclasses.dataclass(frozen=True)
class ExecutionAuthorization:
    """Iteration-local authorization for one retry or automatic resume."""

    ticket_id: str
    kind: str

    @property
    def is_automatic_resume(self) -> bool:
        return self.kind == "automatic_resume"

    @property
    def is_explicit_retry(self) -> bool:
        return self.kind == "explicit_retry"

    @property
    def is_zero_delta_retry(self) -> bool:
        return self.kind == "zero_delta_product_drift"

    @property
    def is_forced_retry(self) -> bool:
        return self.kind == "forced_retry"


class SnapshotChanged(Exception):
    """The observed project changed during a status snapshot attempt."""


_UNSET = object()


@dataclasses.dataclass(frozen=True)
class GitObservation:
    branch: str | None
    detached: bool
    local_head: str
    remote_ref: str
    remote_head: str | None
    working_tree_clean: bool
    working_tree_fingerprint: str

    def as_dict(self) -> dict[str, object]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class LifecyclePublication:
    """The exact own report publication and the head observed after replay."""

    head: str
    commit: str
    apply_conclusion: bool


@dataclasses.dataclass(frozen=True)
class ExecutionPlan:
    """The immutable scheduling decision for one observed project state."""

    action: str
    reason: str
    ticket_id: str | None = None
    ticket_title: str | None = None
    ticket_state: str | None = None
    bound: bool = False
    code: GitObservation | None = None
    control: GitObservation | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "action": self.action,
            "reason": self.reason,
            "ticket": (
                {
                    "id": self.ticket_id,
                    "title": self.ticket_title,
                    "state": self.ticket_state,
                }
                if self.ticket_id is not None
                else None
            ),
            "bound": self.bound,
            "observation": {
                "code": self.code.as_dict() if self.code else None,
                "control": self.control.as_dict() if self.control else None,
            },
        }


@dataclasses.dataclass(frozen=True)
class AdmissionBarrier:
    action: str
    kind: str
    reason: str
    ticket_id: str | None = None


@dataclasses.dataclass(frozen=True)
class BlockedReason:
    kind: str
    ticket_id: str | None = None
    tickets: tuple[tuple[str, str], ...] = ()

    def as_dict(self) -> dict[str, object]:
        if self.kind == "dependencies":
            return {
                "kind": self.kind,
                "tickets": [
                    {"id": ticket_id, "state": state}
                    for ticket_id, state in self.tickets
                ],
            }
        return {
            "kind": self.kind,
            **({"ticket_id": self.ticket_id} if self.ticket_id is not None else {}),
        }


@dataclasses.dataclass(frozen=True)
class StatusSnapshot:
    phase: str
    bound_ticket_id: str | None
    persisted_body_present: bool
    code: GitObservation
    control: GitObservation | None
    counts: tuple[tuple[str, int], ...]
    runnable: tuple[tuple[str, str], ...] = dataclasses.field(compare=False)
    blocked: tuple[tuple[str, str, BlockedReason], ...]
    review: tuple[tuple[str, str], ...]
    accepted: tuple[tuple[str, str], ...]
    next_ticket: tuple[str, str] | None
    plan: ExecutionPlan
    failed_executions: tuple["FailedExecution", ...] = ()
    reconciliation: dict[str, object] | None = None
    execution_stage: str | None = None
    execution_id: str | None = None
    bound_ticket_title: str | None = None
    lifecycle_integration: tuple[str, str] | None = None
    eligible: tuple[tuple[str, str], ...] = ()
    workspace_cleanup: dict[str, object] | None = None
    continuation: dict[str, object] | None = None

    def as_dict(self) -> dict[str, object]:
        cleanup = self.workspace_cleanup
        if cleanup is not None:
            cleanup = dict(cleanup)
            observed = cleanup.get("observed_at_unix")
            if isinstance(observed, (int, float)):
                cleanup["observed_at_unix"] = int(observed)
        return {
            "execution": {
                "phase": self.phase,
                "stage": self.execution_stage if self.bound_ticket_id else None,
                "execution_id": self.execution_id if self.bound_ticket_id else None,
                "bound_ticket": self.bound_ticket_id,
                "ticket_title": self.bound_ticket_title,
                "persisted_body": self.persisted_body_present,
            },
            "continuation": self.continuation,
            "observation": {
                "code": self.code.as_dict(),
                "control": self.control.as_dict() if self.control else None,
            },
            "tickets": {
                "counts": dict(self.counts),
                "eligible": [
                    {"id": ticket_id, "title": title}
                    for ticket_id, title in self.eligible
                ],
                "blocked": [
                    {
                        "id": ticket_id,
                        "title": title,
                        "reason": reason.as_dict(),
                    }
                    for ticket_id, title, reason in self.blocked
                ],
                "review": [
                    {"id": ticket_id, "title": title}
                    for ticket_id, title in self.review
                ],
                "accepted": [
                    {"id": ticket_id, "title": title}
                    for ticket_id, title in self.accepted
                ],
                "next": (
                    {"id": self.next_ticket[0], "title": self.next_ticket[1]}
                    if self.next_ticket is not None
                    else None
                ),
            },
            "plan": self.plan.as_dict(),
            "failed_executions": [
                failure.as_dict() for failure in self.failed_executions
            ],
            "reconciliation": self.reconciliation,
            "workspace_cleanup": cleanup,
            **(
                {
                    "lifecycle": {
                        "integration": {
                            "ticket_id": self.lifecycle_integration[0],
                            "state": self.lifecycle_integration[1],
                        }
                    }
                }
                if self.lifecycle_integration is not None
                else {}
            ),
        }


@dataclasses.dataclass(frozen=True)
class ServiceSnapshot:
    """Immutable, last-published observation of one live service owner."""

    lifecycle: str
    phase: str
    execution_stage: str | None
    worker_running: bool
    selected_ticket_id: str | None
    execution_id: str | None
    product: GitObservation | None
    control: GitObservation | None
    blocked_reason: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "service": {
                "lifecycle": self.lifecycle,
                "worker_running": self.worker_running,
            },
            "runtime": {
                "phase": self.phase,
                "execution_stage": self.execution_stage,
                "selected_ticket_id": self.selected_ticket_id,
                "execution_id": self.execution_id,
            },
            "observation": {
                "product": self.product.as_dict() if self.product else None,
                "control": self.control.as_dict() if self.control else None,
            },
            "blocked_reason": self.blocked_reason,
        }


@dataclasses.dataclass(frozen=True)
class FailedExecution:
    ticket_id: str
    title: str
    reason: str
    retryable: bool
    nonretryable_reason: str | None = None
    interruption_kind: str | None = None
    manual_retry_required: bool = False

    @property
    def display_reason(self) -> str:
        return (
            self.reason if self.retryable else (self.nonretryable_reason or "unknown")
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.ticket_id,
            "title": self.title,
            "reason": self.reason,
            "retryable": self.retryable,
            "nonretryable_reason": self.nonretryable_reason,
            "interruption_kind": self.interruption_kind,
            "manual_retry_required": self.manual_retry_required,
        }


@dataclasses.dataclass(frozen=True)
class RetryCandidate:
    """Read-only interactive retry option; not persisted runtime state."""

    ticket_id: str
    title: str
    reason: str
    kind: str


@dataclasses.dataclass
class OperatorCommand:
    """One process-local operator request submitted to the service owner."""

    request_id: str
    method: str
    fingerprint: str
    ticket_id: str
    onto: str | None = None
    execution_id: str | None = None
    force: bool = False
    plan_digest: str | None = None
    transfer_plan: ActiveTransfer | None = None
    retry_retained: bool = False
    no_start_dispatch: NoStartDispatch | None = None
    admission_event: threading.Event = dataclasses.field(
        default_factory=threading.Event
    )
    admission_result: dict[str, object] | None = None
    admission_error: DevlegateError | None = None
    cancelled: threading.Event = dataclasses.field(default_factory=threading.Event)
    claim_deadline: float = 0.0
    waiters: int = 0
    claimed: bool = False
    expected_retry: dict[str, str] | None = None
    cleanup_cohort: list[dict[str, str]] | None = None
    request_attachments: dict[str, int] = dataclasses.field(default_factory=dict)


def _mutation_fingerprint(method: str, payload: dict[str, str]) -> str:
    payload = json.dumps(
        {"method": method, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _retry_request_fingerprint(
    ticket_id: str, force: bool = False,
    expected: dict[str, str] | None = None,
) -> str:
    payload = {"ticket_id": ticket_id, **(expected or {})}
    if force:
        payload["force"] = "1"
    return _mutation_fingerprint("retry", payload)


def _drop_request_fingerprint(ticket_id: str, execution_id: str) -> str:
    return _mutation_fingerprint(
        "drop", {"ticket_id": ticket_id, "execution_id": execution_id}
    )


def _cleanup_workspaces_request_fingerprint(apply: bool, limit: int) -> str:
    return _mutation_fingerprint(
        "cleanup-workspaces",
        {"apply": "1" if apply else "0", "limit": str(limit)},
    )


def _control_reconcile_request_fingerprint(from_head: str, to_head: str) -> str:
    return _mutation_fingerprint(
        "reconcile-control", {"from": from_head, "to": to_head}
    )


def _read_env(path: Path) -> dict[str, str]:
    try:
        return read_env(path)
    except RuntimeLocatorError as error:
        raise DevlegateError(str(error)) from error


_git = run_git


def _log(message: str) -> None:
    service_log(message)


def _cleanup_log_text(value: object) -> str:
    """Keep useful Git diagnostics without logging paths or remote credentials."""
    text = str(value).replace("\n", " ").replace("\r", " ")
    text = re.sub(r"\b\w+://\S+", "<remote>", text)
    text = re.sub(r"(?<![\w:])/(?:[^\s:]+)", "<path>", text)
    return text[:500]


def _log_cleanup_decision(scope: str, decision: dict[str, object]) -> None:
    resources = decision.get("resources")
    detail = ""
    if isinstance(resources, dict):
        detail = " " + " ".join(
            f"{name}={_cleanup_log_text(resources.get(name, 'unknown'))}"
            for name in ("worktree", "local_ref")
        )
    ticket = _cleanup_log_text(decision.get("ticket_id", "<unknown>"))
    _log(
        f"workspace cleanup {scope} ticket={ticket} "
        f"status={_cleanup_log_text(decision.get('status', 'unknown'))}{detail} "
        f"reason={_cleanup_log_text(decision.get('reason', ''))}"
    )


OPERATOR_ADMISSION_TIMEOUT = 5.0
OPERATOR_WAITING_CAPACITY = 8
OPERATOR_WAITER_CAPACITY = 8
OBSERVATION_WAIT_SECONDS = 1.75  # Leave time for the default 2s IPC response.


def _todo_fingerprint(repo: Path, todo_path: str) -> tuple[str, int]:
    todo_dir = repo / todo_path
    entries: list[str] = []
    if todo_dir.is_dir():
        for item in todo_dir.iterdir():
            if (
                is_canonical_ticket_name(item.name)
                and item.is_file()
                and not item.is_symlink()
            ):
                digest = hashlib.sha256(item.read_bytes()).hexdigest()
                entries.append(f"{item.name}\0{digest}\n")
    entries.sort()
    return hashlib.sha256("".join(entries).encode()).hexdigest(), len(entries)


_CONFLICT_CODES = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}


def _status_summary(status: str) -> dict[str, int]:
    summary = {
        "tracked_modified": 0,
        "staged": 0,
        "untracked": 0,
        "deleted": 0,
        "renamed": 0,
        "conflicted": 0,
    }
    for line in status.splitlines():
        code = line[:2]
        if code == "??":
            summary["untracked"] += 1
            continue
        if code in _CONFLICT_CODES:
            summary["conflicted"] += 1
        if code[0] != " ":
            summary["staged"] += 1
        if code[1] != " ":
            summary["tracked_modified"] += 1
        if "D" in code:
            summary["deleted"] += 1
        if "R" in code:
            summary["renamed"] += 1
    return summary


def _status_fingerprint(status: str) -> str:
    return hashlib.sha256(status.encode()).hexdigest()


class ServiceEngine:
    """Own persistent workflow orchestration and mutable runtime operations."""

    def __init__(
        self,
        env_file: Path,
        *,
        read_only: bool = False,
        show_worker_output: bool = True,
        repository: Path | None = None,
    ) -> None:
        if not env_file.is_file():
            raise DevlegateError(
                f"configuration file not found: {env_file} "
                f"(copy devlegate's .env.example to $PWD/.env)"
            )
        if not read_only and not hosted_runtime_supported():
            raise DevlegateError(HOSTED_RUNTIME_ERROR)
        self.env_file = env_file.expanduser().resolve()
        config = _read_env(self.env_file)
        try:
            self.repo = (repository or repository_root(self.env_file.parent)).resolve()
        except RuntimeLocatorError as error:
            raise DevlegateError(str(error)) from error

        def setting(name: str, default: str) -> str:
            return config.get(name, os.environ.get(name, default))

        self.remote_name = setting("REMOTE_NAME", "origin")
        self.remote_branch = setting("REMOTE_BRANCH", "")
        self.control_branch = setting("CONTROL_BRANCH", "devlegate/control")
        self.backlog_path = setting("BACKLOG_PATH", "kanban/backlog")
        self.todo_path = setting("TODO_PATH", "kanban/todo")
        self.review_path = setting("REVIEW_PATH", "kanban/review")
        self.accepted_path = setting("ACCEPTED_PATH", "kanban/accepted")
        self.done_path = setting("DONE_PATH", "kanban/done")
        self.abandoned_path = setting("ABANDONED_PATH", "kanban/abandoned")
        self.poll_interval = setting("POLL_INTERVAL", "300") or "300"
        try:
            self._watchdog_policy = WatchdogPolicy.parse(
                setting("WORKER_IDLE_WARNING_SECONDS", "300"),
                setting("WORKER_IDLE_RECOVERY_SECONDS", "600"),
            )
        except ValueError as error:
            raise DevlegateError(str(error)) from error
        self.opencode_bin = setting("OPENCODE_BIN", "opencode")
        self.opencode_model = setting("OPENCODE_MODEL", "")
        self.opencode_agent = setting("OPENCODE_AGENT", "")
        self.read_only = read_only
        self._locator = RuntimeLocator.from_config(self.env_file, self.repo, config)
        self.state_dir = self._locator.state_dir
        self._state_key = self._locator.state_key
        self._runtime_store = SQLiteRuntimeStore(self.state_dir, self._state_key)
        self._state_file = self._runtime_store.path
        self.control_worktree = (
            self.state_dir / "worktrees" / self._state_key / "control"
        )
        self._inspection_slots = threading.BoundedSemaphore(2)
        self.execution_worktree_root = self.state_dir / "worktrees" / self._state_key
        self._state: dict[str, object] = {"phase": "idle"}
        self._dirty_fingerprint: str | None = None
        self._workflow_blocker_fingerprint: str | None = None
        self._workspace_preparation_blocker: tuple[str, str] | None = None
        self._foreground_diagnostic_fingerprint: str | None = None
        self._iteration_diagnostic: str | None = None
        self._workspace_cleanup_observation_error: str | None = None
        self._pending_integrated_cleanup: tuple[ExecutionReport, str] | None = None
        # A new owner always discovers historical resources on its first idle pass.
        self._cleanup_last_pass = float("-inf")
        self._workflow_validation_succeeded = False
        self._stop_event: threading.Event | None = None
        self._operator_command_lock = threading.RLock()
        self._state_write_lock = threading.RLock()
        self._state_write_active = threading.local()
        self._state_write_uncertain = False
        self._receipt_lock = threading.Lock()
        self._operator_waiting: list[OperatorCommand] = []
        self._operator_requests: dict[str, OperatorCommand] = {}
        self._operator_settled: dict[str, OperatorCommand] = {}
        self._operator_active = False
        self._operator_active_command: OperatorCommand | None = None
        self._scheduler_active = False
        self._startup_admission_window = True
        self._service_wake = threading.Event()
        self._service_shutdown = threading.Event()
        self._foreground_abort_requested = False
        self._lifecycle_lock = threading.RLock()
        self._lifecycle_ingress = threading.Condition()
        self._lifecycle_force_contenders = 0
        self._lifecycle_intent: str | None = None
        self._lifecycle_phase = "running"
        self._lifecycle_request_id: str | None = None
        self._lifecycle_force = False
        self._service_ready = False
        self._workers = WorkerSupervisor(
            OpenCodeAdapter(
                self.opencode_bin, self.opencode_model, self.opencode_agent,
            ),
            state_dir=self.state_dir,
            state_key=self._state_key,
            show_worker_output=show_worker_output,
        )
        self._owned_execution_id: str | None = None
        # Git observation helpers are used during startup validation.  Keep
        # their owner and interruption state valid before validation begins.
        self._host_owner_thread_id: int | None = None
        self._validate()
        self._state = self._load_state()
        self._snapshot_lock = threading.Lock()
        self._published_plan: ExecutionPlan | None = None
        cleanup = self._state.get("workspace_cleanup")
        self._published_workspace_cleanup = (
            json.loads(json.dumps(cleanup)) if isinstance(cleanup, dict) else None
        )
        self._published_live_execution: dict[str, object] | None = None
        self._published_reset: dict | None = None
        self._published_continuation: dict | None = None
        self._watchdog_view: tuple[str, WorkerActivity | None] | None = None
        self._published_retry_candidates: tuple[dict[str, str], ...] | None = None
        self._published_bound_retry: tuple[str, dict[str, str]] | None = None
        self._automatic_drop_recovery_execution: str | None = None
        self._published_snapshot = ServiceSnapshot(
            lifecycle="initialized",
            phase=str(self._state["phase"]),
            execution_stage=(
                self._state.get("execution_stage")
                if isinstance(self._state.get("execution_stage"), str)
                else None
            ),
            worker_running=False,
            selected_ticket_id=self._active_ticket_id(),
            execution_id=(
                self._state.get("execution_id")
                if str(self._state["phase"]) in {"agent_pending", "agent_running"}
                and isinstance(self._state.get("execution_id"), str)
                else None
            ),
            product=None,
            control=None,
            blocked_reason=None,
        )

    @property
    def ipc_socket_path(self) -> Path:
        """Return the project-specific daemon IPC socket path."""
        return self._locator.socket_path

    def wake(self) -> None:
        """Wake the owner loop for an internal command or shutdown request."""
        self._service_wake.set()

    def request_lifecycle(
        self, intent: str, request_id: str, *, force: bool = False
    ) -> dict[str, object]:
        """Accept one process-local lifecycle intent and close worker admission."""
        if intent not in {"stop", "restart"}:
            raise DevlegateError(f"unsupported lifecycle intent: {intent}")
        from devlegate.ipc_protocol import mutation_retransmission

        if mutation_retransmission.get():
            with self._lifecycle_lock:
                if self._lifecycle_request_id != request_id:
                    raise AdmissionOutcomeUnknown(request_id, method=intent)
        if force:
            with self._lifecycle_ingress:
                self._lifecycle_force_contenders += 1
                self._lifecycle_ingress.notify_all()
        try:
            self._claim_lifecycle_intent(intent, request_id, force=force)
            if force:
                # Close ingress before waiting for admitted native settlement.
                # A failed/uncertain write never grants supervisor permission.
                with self._state_write_lock:
                    with self._lifecycle_lock:
                        escalate = (not self._lifecycle_force
                                    and self._lifecycle_phase != "settling")
                    if escalate:
                        try:
                            self._record_forced_lifecycle_abort()
                        except (DevlegateError, OSError) as error:
                            if self._state_write_uncertain:
                                raise AdmissionOutcomeUnknown(
                                    request_id, str(error), method=intent,
                                ) from error
                            raise
                        with self._lifecycle_lock:
                            self._lifecycle_force = True
                        self._publish_force_permission()
                        self.wake()
            return self.lifecycle_status_payload()
        finally:
            if force:
                with self._lifecycle_ingress:
                    self._lifecycle_force_contenders -= 1
                    self._lifecycle_ingress.notify_all()

    def _claim_lifecycle_intent(
        self, intent: str, request_id: str, *, force: bool,
    ) -> None:
        from devlegate.ipc_protocol import mutation_retransmission

        deadline = time.monotonic() + OPERATOR_ADMISSION_TIMEOUT
        while True:
            with self._operator_command_lock, self._lifecycle_ingress:
                defer = (not force and self._lifecycle_force_contenders
                         and self._lifecycle_intent is None)
                if not defer:
                    with self._lifecycle_lock:
                        if (mutation_retransmission.get()
                                and self._lifecycle_request_id != request_id):
                            raise AdmissionOutcomeUnknown(request_id, method=intent)
                        if self._lifecycle_intent not in {None, intent}:
                            raise AdmissionRejected("domain_conflict",
                                f"service {self._lifecycle_intent} is already accepted",
                            )
                        if self._lifecycle_phase == "settling":
                            if self._lifecycle_intent is None:
                                raise AdmissionRejected("draining",
                                    "service owner is already exiting",
                                )
                            return
                        if self._lifecycle_intent is None:
                            self._workers.begin_drain()
                            self._lifecycle_intent = intent
                            self._lifecycle_phase = "draining"
                            self._lifecycle_request_id = request_id
                            self.wake()
                    self._reject_pending_operator_command_on_shutdown()
                    self._lifecycle_ingress.notify_all()
                    return
            # Never wait while holding the ordinary coordinator gate. Only
            # uncommitted graceful contenders defer to a registered force.
            with self._lifecycle_ingress:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AdmissionRejected("lifecycle_priority",
                        "forced lifecycle contender has priority; "
                        "request was not admitted",
                    )
                if (self._lifecycle_force_contenders
                        and self._lifecycle_intent is None):
                    self._lifecycle_ingress.wait(remaining)

    def _publish_force_permission(self) -> None:
        stop_event = self._stop_event
        if stop_event is not None:
            request_abort = getattr(stop_event, "request", None)
            if callable(request_abort):
                request_abort("operator_abort", source="force")
            else:
                stop_event.kind = "operator_abort"
                stop_event.source = "force"
                stop_event.set()

    def _record_forced_lifecycle_abort(self) -> None:
        """Durably record forced worker interruption before signalling it."""
        with self._state_write_lock:
            if self._state_write_uncertain:
                raise DevlegateError(
                    "runtime state write outcome uncertain; restart required"
                )
            with self._runtime_store.owner_session():
                self._record_forced_lifecycle_abort_locked()

    def _record_forced_lifecycle_abort_locked(self) -> None:
        if self._state.get("phase") == "agent_running" and self._state.get(
            "execution_stage"
        ) in {
            "checkpointing", "post-checkpoint", "publishing",
            "post-publication", "lifecycle",
        }:
            # Force cannot reclassify an admitted checkpoint/publication effect.
            return
        if self._state.get("phase") not in {"agent_pending", "agent_running"}:
            analysis = self._state.get("abandonment_analysis")
            if isinstance(analysis, dict) and analysis.get("stage") == "running":
                admission = AbandonmentAdmission.restore(
                    self._state.get("abandonment_admission")
                ).as_dict()
                identity = analysis.get("worker_identity")
                if identity is not None and _worker_identity_from_value(
                    identity, admission["execution_id"]
                ) is None:
                    raise DevlegateError("analysis cancellation identity is unproven")
                self._save_state(
                    "idle",
                    abandonment_analysis={**analysis, "interruption": "operator_abort"},
                )
            return
        if not all(
            isinstance(self._state.get(field), str) and self._state[field]
            for field in (
                "execution_id",
                "execution_base_head",
            )
        ):
            raise DevlegateError("forced cancellation execution identity is unproven")
        fields: dict[str, object] = {}
        held_continuation = (
            self._state.get("phase") == "agent_pending"
            and self._runtime_store.no_start_eligibility(
                self._state,
            ).session_id is not None
        )
        if (not held_continuation
                and self._state.get("execution_interruption_kind") != "worker_stalled"):
            fields["execution_interruption_kind"] = "operator_abort"
        request_id = self._lifecycle_request_id
        if self._lifecycle_intent == "stop" and request_id is not None:
            # The low-level abort alone is not sufficient to infer operator
            # retry authority.
            fields["manual_retry_required"] = {
                "ticket_id": self._bound_ticket_id(),
                "execution_id": self._state.get("execution_id"),
                "generation": self._state.get("execution_base_head"),
                "request_id": request_id,
            }
        if fields:
            self._save_state(str(self._state["phase"]), **fields)

    def lifecycle_status_payload(self) -> dict[str, object]:
        with self._lifecycle_lock:
            return {
                "intent": self._lifecycle_intent or "none",
                "phase": self._lifecycle_phase,
                "ready": self._service_ready,
                "request_id": self._lifecycle_request_id,
                "workers": {"active": self._workers.active_count},
                "force": self._lifecycle_force,
            }

    def mark_service_ready(self) -> None:
        with self._lifecycle_lock:
            self._service_ready = True

    def lifecycle_intent(self) -> str | None:
        with self._lifecycle_lock:
            return self._lifecycle_intent

    def _lifecycle_drain_pending(self) -> bool:
        with self._lifecycle_lock:
            return self._lifecycle_intent is not None

    def _lifecycle_exit_ready(self) -> bool:
        return self._lifecycle_drain_pending() and not self._workers.active_count

    def settle_lifecycle(self) -> dict[str, object]:
        """Freeze admission after owner work returns, before testing retirement."""
        with self._state_write_lock, self._lifecycle_lock:
            self._lifecycle_phase = "settling"
            return self.lifecycle_status_payload()

    def require_lifecycle_retirement(self) -> None:
        """Require native retirement facts, independent of Python worker count."""
        with self._state_write_lock:
            if self._state_write_uncertain:
                raise DevlegateError("runtime state write outcome uncertain")
            identity = _worker_identity_from_value(
                self._state.get("worker_identity"), self._state.get("execution_id")
            )
            if self._workers.active_count or (
                self._state.get("worker_identity") is not None and identity is None
            ):
                raise DevlegateError("worker retirement is unproven")
            if identity is not None:
                if identity.containment_id is None:
                    raise DevlegateError("worker retirement is unproven")
                binding = self._execution_generation_binding()
                receipt = binding.worker_attempt()
                launch = self._workers.launch_evidence(
                    receipt.launch_id,
                )
                if (
                    receipt.identity != identity.as_dict()
                    or not isinstance(launch, dict)
                    or launch.get("containment") != identity.containment_id
                    or (not receipt.settled and receipt.launch_evidence != launch)
                ):
                    raise DevlegateError(
                        "worker retirement is unproven: identity differs from "
                        "the current generation"
                    )
                deadline = time.monotonic() + 2
                while True:
                    retired = (
                        self._workers.observe(identity) == "absent"
                        and observe_worker_identity(identity, exact_leader=True)
                        == "absent"
                    )
                    if retired:
                        break
                    if time.monotonic() >= deadline:
                        raise DevlegateError("worker retirement is unproven")
                    time.sleep(0.05)
            if self._state.get("phase") == "agent_running":
                stage = self._state.get("execution_stage")
                if stage not in {
                    "worker-launch", "worker-running", "post-worker",
                    "checkpointing", "post-checkpoint", "publishing",
                    "post-publication", "lifecycle",
                }:
                    raise DevlegateError(
                        "worker retirement is unproven: launch admission remains"
                    )
                binding = self._execution_generation_binding()
                if identity is None and (
                    stage != "worker-launch"
                    or binding.find_worker_attempt() is not None
                ):
                    binding.require_worker_retirement()
            analysis = self._state.get("abandonment_analysis")
            if isinstance(analysis, dict) and analysis.get("stage") == "running":
                raise DevlegateError("analysis worker retirement is unproven")

    def begin_hosted_owner(self) -> None:
        owner = threading.get_ident()
        if self._host_owner_thread_id not in {None, owner}:
            raise DevlegateError("hosted service already has an owner thread")
        self._host_owner_thread_id = owner

    def end_hosted_owner(self) -> None:
        if self._host_owner_thread_id == threading.get_ident():
            self._host_owner_thread_id = None

    def _assert_repository_owner(self) -> None:
        if (
            self._host_owner_thread_id is not None
            and self._host_owner_thread_id != threading.get_ident()
        ):
            raise DevlegateError(
                "hosted repository access is restricted to the owner thread"
            )

    def ensure_hosted_views(self) -> None:
        # Startup has not necessarily observed a coherent workflow yet. Publish
        # progress without manufacturing a guarded status observation.
        self._refresh_published_status()

    def published_status_payload(self) -> dict[str, object]:
        # Maintenance invariant: IPC/status field, meaning or attribution changes
        # must review the CLI's _render_hosted_status_text projection and its
        # behavioral/layout regressions, not only machine/transport tests.
        with self._snapshot_lock:
            progress = self._published_snapshot
            live_execution = self._published_live_execution
            watchdog = self._watchdog_view
            reset = self._published_reset
            continuation = self._published_continuation
            plan = self._published_plan
        result: dict[str, object] = {}
        result["owner_progress"] = progress.as_dict()
        # This is the owner's published progress, not a freshly guarded Git
        # observation. Keep its execution identity available while a worker is
        # running even when full diagnostics have not been collected.
        result["execution"] = {
            "phase": progress.phase,
            "stage": progress.execution_stage,
            "execution_id": progress.execution_id,
            "bound_ticket": progress.selected_ticket_id,
            "source": "owner_progress",
        }
        result["plan"] = plan.as_dict() if plan is not None else None
        result["continuation"] = (
            dict(continuation) if continuation is not None else None
        )
        # Workflow facts have their own publication boundary and attribution;
        # the guarded status snapshot is not proof of the current committed graph.
        observation = self._runtime_store.observe_published_status(
            self.control_worktree, self._workflow_paths(),
        )
        graph = observation.graph
        result["integration"] = (
            {"ticket_id": observation.integration_ticket, "state": "in-progress"}
            if observation.integration_ticket is not None else None
        )
        result["reconciliation"] = observation.reconciliation
        store = graph.store if graph is not None else None
        result["workflow_observation"] = {
            "control_head": observation.control_head,
            "freshness": observation.freshness,
            "diagnostics": list(graph.diagnostics) if graph is not None else [],
        }
        result["tickets"] = {
            "counts": ({state: sum(t.state == state for t in store.tickets)
                        for state in WORKFLOW_STATES} if store is not None else None),
            "eligible": ([{"id": t.id, "title": t.title} for t in store.runnable]
                         if store is not None else None),
            "blocked": None,
            "review": ([{"id": t.id, "title": t.title} for t in store.tickets
                        if t.state == "review"] if store is not None else None),
            "accepted": ([{"id": t.id, "title": t.title} for t in store.tickets
                          if t.state == "accepted"] if store is not None else None),
            "next": None,
        }
        result["diagnostics"] = {
            "state": "unavailable",
            "source": "guarded diagnostics not collected for status",
        }
        if reset is not None:
            result["reset"] = dict(reset)
        if live_execution is not None:
            result["live_execution"] = dict(live_execution)
        if (
            watchdog is not None and watchdog[0] == progress.execution_id
        ):
            if watchdog[1] is None:
                result["worker_liveness"] = {"state": "stalled/recovering"}
            elif progress.execution_stage == "worker-running":
                activity = watchdog[1].snapshot()
                if activity is not None:
                    idle = activity[0]
                    result["worker_liveness"] = {
                        "state": (
                            "idle/warning" if idle >= self._watchdog_policy.warning
                            else "recently active"
                        ),
                        "idle_seconds": int(idle),
                    }
        return result

    def published_retry_candidates_view(self) -> tuple[dict[str, str], ...]:
        with self._snapshot_lock:
            if self._published_retry_candidates is None:
                raise DevlegateError("service retry candidates are not ready")
            return tuple(
                dict(candidate) for candidate in self._published_retry_candidates
            )

    def published_retry_target_view(self, ticket_id: str) -> tuple[dict[str, str], ...]:
        """Publish an explicit target binding without asserting retry eligibility."""
        with self._snapshot_lock:
            bound = self._published_bound_retry
            if bound is None or bound[0] != ticket_id:
                return ()
            return ({"id": ticket_id, "title": ticket_id, "kind": "bound",
                     "reason": "owner must freshly validate retry eligibility",
                     **bound[1]},)

    def published_drop_candidates_view(self) -> tuple[dict[str, str], ...]:
        with self._snapshot_lock:
            return tuple(
                dict(candidate) for candidate in self._drop_candidate_from_state()
            )

    def retry_candidates_view(self) -> tuple[dict[str, str], ...]:
        """Return retry candidates from the current owner-published view."""
        return self.published_retry_candidates_view()

    def drop_candidates_view(self) -> tuple[dict[str, str], ...]:
        """Return drop candidates from the current owner-published view."""
        return self.published_drop_candidates_view()

    def submit_retry(
        self, ticket_id: str, *, force: bool = False, request_id: str,
        expected: dict[str, str] | None = None,
    ) -> dict[str, object]:
        """Submit one retry intent and wait only for owner-side admission."""
        if expected is None:
            receipt = self._mutable_receipt(request_id)
            if (receipt is not None and receipt.get("method") == "retry"
                    and receipt.get("fingerprint") == _retry_request_fingerprint(
                        ticket_id, force,
                    )):
                # Direct owner retry has no waiting interval. Its exact native
                # no-start receipt remains readable without fresh queue binding.
                return self._submit_operator_command(
                    method="retry", ticket_id=ticket_id, request_id=request_id,
                    fingerprint=_retry_request_fingerprint(ticket_id, force),
                    force=force,
                )
        if expected is None and force:
            with self._snapshot_lock:
                bound = self._published_bound_retry
            if bound is None or bound[0] != ticket_id:
                raise DevlegateError("forced retry execution binding is unavailable")
            expected = dict(bound[1])
        if expected is None:
            candidates = self.published_retry_candidates_view()
            candidate = next((c for c in candidates if c["id"] == ticket_id), None)
            if candidate is None:
                raise DevlegateError(
                    f"ticket {ticket_id} has no published retry binding; "
                    "inspect retry candidates before retrying"
                )
            expected = {key: candidate[key] for key in (
                "expected_execution", "expected_cycle", "expected_generation",
            )}
        expected = dict(expected)
        return self._submit_operator_command(
            method="retry",
            ticket_id=ticket_id,
            request_id=request_id,
            fingerprint=_retry_request_fingerprint(ticket_id, force, expected),
            force=force,
            expected_retry=expected,
            execution_id=expected["expected_execution"],
        )

    def _retry_binding(
        self, ticket_id: str, *, execution_id: str | None = None,
    ) -> dict[str, str]:
        """Owner observation only; eligibility is proved separately at admission."""
        admission = (self._runtime_store.execution(execution_id)
                     if execution_id is not None
                     else self._runtime_store.open_cycle(ticket_id))
        if admission is None:
            raise DevlegateError(f"ticket {ticket_id} has no current execution cycle")
        if admission.ticket_id != ticket_id:
            raise AdmissionRejected("domain_conflict",
                f"retry execution {admission.execution_id} belongs to "
                f"{admission.ticket_id}, expected {ticket_id}",
            )
        resource = self._runtime_store.resource_for_execution(admission.execution_id)
        return {
            "expected_execution": admission.execution_id,
            "expected_cycle": admission.cycle_id,
            "expected_generation": resource.authorization.generation,
        }

    def _failed_retry_binding(self, ticket_id: str) -> dict[str, str]:
        failures = self._state.get("failed_executions")
        metadata = failures.get(ticket_id) if isinstance(failures, dict) else None
        execution = metadata.get("execution_id") if isinstance(metadata, dict) else None
        if not isinstance(execution, str) or not execution:
            raise AdmissionRejected("domain_conflict",
                f"failed retry binding for {ticket_id} is unknown; "
                "inspect the execution",
            )
        return self._retry_binding(ticket_id, execution_id=execution)

    def submit_drop(
        self, ticket_id: str, execution_id: str, *, request_id: str
    ) -> dict[str, object]:
        """Submit one exact execution disposition to the service owner."""
        return self._submit_operator_command(
            method="drop",
            ticket_id=ticket_id,
            execution_id=execution_id,
            request_id=request_id,
            fingerprint=_drop_request_fingerprint(ticket_id, execution_id),
        )

    def submit_abandonment_recover(
        self, ticket_id: str, execution_id: str, observed_head: str, *,
        terminate: bool = False, request_id: str,
    ) -> dict[str, object]:
        return self._submit_operator_command(
            method="abandonment-recover", ticket_id=ticket_id,
            execution_id=execution_id, onto=observed_head, force=terminate,
            request_id=request_id,
            fingerprint=_mutation_fingerprint("abandonment-recover", {
                "ticket_id": ticket_id, "execution_id": execution_id,
                "observed_head": observed_head, "terminate": "1" if terminate else "0",
            }),
        )

    def submit_reconcile_resolve(
        self, ticket_id: str, *, request_id: str, candidate: str, candidate_digest: str,
    ) -> dict[str, object]:
        if not re.fullmatch(r"[0-9a-f]{64}", candidate_digest):
            raise DevlegateError("resolution requires observed candidate content")
        return self._submit_operator_command(
            method="reconcile-resolve",
            ticket_id=ticket_id,
            onto=candidate,
            request_id=request_id,
            fingerprint=_mutation_fingerprint("reconcile-resolve", {
                "ticket_id": ticket_id, "candidate": candidate,
                "candidate_digest": candidate_digest,
            }),
            plan_digest=candidate_digest,
        )

    def submit_reconcile_authorize_product(
        self, ticket_id: str, execution_id: str, target: str, *, request_id: str
    ) -> dict[str, object]:
        if not _is_git_identity(target):
            raise DevlegateError("a full product commit ID is required")
        return self._submit_operator_command(
            method="reconcile-authorize-product",
            ticket_id=ticket_id,
            onto=target,
            execution_id=execution_id,
            request_id=request_id,
            fingerprint=_mutation_fingerprint("reconcile-authorize-product", {
                "ticket_id": ticket_id, "execution_id": execution_id, "to": target,
            }),
        )

    def submit_reconcile_control(
        self, from_head: str, to_head: str, *, request_id: str
    ) -> dict[str, object]:
        """Submit an explicit externally rewritten control-lineage acknowledgement."""
        return self._submit_operator_command(
            method="reconcile-control",
            ticket_id=from_head,
            onto=to_head,
            request_id=request_id,
            fingerprint=_control_reconcile_request_fingerprint(from_head, to_head),
        )

    def submit_cleanup_workspaces(
        self, *, apply: bool, limit: int, request_id: str
    ) -> dict[str, object]:
        """Read local candidates, or submit apply to the mutable service owner."""
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise DevlegateError("workspace cleanup limit must be 1..10000")
        if type(apply) is not bool:
            raise DevlegateError("workspace cleanup apply must be boolean")
        if not apply:
            return self.workspace_inventory(limit=limit)
        return self._submit_operator_command(
            method="cleanup-workspaces",
            ticket_id="__workspaces__",
            onto=str(limit),
            request_id=request_id,
            fingerprint=_cleanup_workspaces_request_fingerprint(apply, limit),
            force=apply,
        )

    def submit_workspace_ls(self, *, request_id: str) -> dict[str, object]:
        return self.workspace_inventory()

    def workspace_inventory(self, *, limit: int = 10000) -> dict[str, object]:
        """Use the shared independent read admission for local advisory inventory."""
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise DevlegateError("workspace inventory limit must be 1..10000")
        return self._independent_read("inventory", None, limit=limit)

    def submit_inspect(
        self, object_type: str, object_id: str | None, *, request_id: str,
        include_prompt: bool = False, exact: bool = False,
    ) -> dict:
        """Read bounded observations independently of the repository owner."""
        from devlegate.inspection import validate_identity

        validate_identity(
            object_type, object_id, include_prompt=include_prompt, exact=exact,
        )
        if object_type in ("ticket", "execution", "workspace"):
            return self._independent_read(
                object_type, object_id, include_prompt=include_prompt, exact=exact,
            )
        raise DevlegateError("unsupported inspection object type")

    def submit_telemetry_inspect(self, scope, identity=None, *, limit=20, offset=0):
        from devlegate.telemetry_inspection import validate_selector

        validate_selector(scope, identity, limit, offset)
        return self._independent_read("telemetry", {
            "scope": scope, "identity": identity, "limit": limit, "offset": offset,
        })

    def _independent_read(
        self, object_type, object_id, *, include_prompt=False, exact=False, limit=10000,
    ):
        if object_type in (
            "inventory", "ticket", "execution", "workspace", "telemetry",
        ):
            from devlegate.change_explorer import (
                ObservationError,
                ObservationExpired,
                observation_budget,
                observation_timeout,
            )
            from devlegate.inspection import (
                inspect_committed_execution,
                inspect_committed_ticket,
                inspect_local_workspace,
                local_workspace_inventory,
            )

            if not self._inspection_slots.acquire(blocking=False):
                raise DevlegateError("independent inspection capacity exhausted")
            token = None
            try:
                budget = observation_budget.get()
                deadline, cancelled = budget or (
                    time.monotonic() + OBSERVATION_WAIT_SECONDS, lambda: False,
                )
                token = observation_budget.set((
                    deadline, lambda: cancelled() or self._service_shutdown.is_set(),
                ))
                observation_timeout()
                if self._service_shutdown.is_set():
                    raise DevlegateError("service is shutting down")
                if object_type == "telemetry":
                    from devlegate.telemetry_inspection import inspect_telemetry

                    result = inspect_telemetry(
                        self.state_dir, self._state_key, **object_id,
                    )
                else:
                    result = (
                        local_workspace_inventory(self, limit=limit)
                        if object_type == "inventory"
                        else (inspect_committed_ticket(self, object_id) if exact
                              else self._inspect_current_ticket(object_id))
                        if object_type == "ticket"
                        else inspect_local_workspace(self, object_id)
                        if object_type == "workspace"
                        else inspect_committed_execution(
                            self, object_id, include_prompt=include_prompt,
                        )
                    )
                observation_timeout()
                return result
            except (ObservationError, ObservationExpired, ValueError,
                    RuntimeError, OSError, ExecutionWorkspaceError) as error:
                raise DevlegateError(
                    f"read-only observation unavailable: {error}"
                ) from error
            finally:
                if token is not None:
                    observation_budget.reset(token)
                self._inspection_slots.release()

    def _inspect_current_ticket(self, object_id: str) -> dict:
        from . import workflow_index

        observation = {"id": object_id, "control_head": None,
                       "freshness": "initializing", "resolution": "unknown",
                       "entries": [], "dependencies": []}
        if self._runtime_store.path.exists():
            connection = self._runtime_store._connect(read_only=True)
            try:
                # TODO: remove probing once the facts schema is initialized at startup.
                if connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'workflow_observation'"
                ).fetchone():
                    observation = workflow_index.current_ticket(
                        connection, self.control_worktree, object_id,
                        paths=self._workflow_paths(),
                    )
            finally:
                connection.close()
        return {"schema": "devlegate.inspect-ticket.v3", "object_type": "ticket",
                "object_id": object_id, "observation": observation,
                "informational": True, "mutation_authorized": False}

    def submit_reset(self, ticket_id: str, *, request_id: str) -> dict:
        """Submit a canonical ticket identity; transport IDs confer no authority."""
        return self._submit_operator_command(
            method="reset", ticket_id=ticket_id, request_id=request_id,
            fingerprint=_mutation_fingerprint("reset", {"ticket_id": ticket_id}),
        )

    def reset_worker_configuration(self) -> dict[str, str]:
        """Read the current worker-only settings under the existing owner."""
        config = _read_env(self.env_file)
        return {
            attribute: config.get(setting, os.environ.get(setting, default))
            for setting, attribute, default in (
                ("OPENCODE_BIN", "opencode_bin", "opencode"),
                ("OPENCODE_MODEL", "opencode_model", ""),
                ("OPENCODE_AGENT", "opencode_agent", ""),
            )
        }

    def workspace_cleanup_status(self, *, limit: int = 100) -> dict[str, object]:
        """Return the last owner-published cleanup inventory.

        Read-only IPC must not perform repository observation beside the owner
        thread. The owner publishes this observation after reconciliation.
        """
        del limit
        with self._snapshot_lock:
            cleanup = self._published_workspace_cleanup
            if cleanup is None:
                return {
                    "status": "initializing",
                    "scan_complete": False,
                    "decisions": [],
                    "reason": "workspace inventory has not been observed yet",
                }
            return json.loads(json.dumps(cleanup))

    def inspect_request(self, request_id: str) -> dict[str, object]:
        """Read committed admission separately from process-local coordination."""
        receipt = self._runtime_store.observe_request_receipt(request_id)
        progress: dict[str, object] = {"state": "unavailable"}
        # Observation must never wait behind ordinary validation or Git effects.
        if self._operator_command_lock.acquire(blocking=False):
            try:
                progress = {"state": "not_observed"}
                command = (self._operator_requests.get(request_id)
                           or self._operator_settled.get(request_id))
                if command is not None:
                    progress = {
                        "state": "claimed" if command.claimed else "queued",
                        "method": command.method, "ticket_id": command.ticket_id,
                        "execution_id": command.execution_id,
                        "canonical_request_id": command.request_id,
                        "waiters": command.waiters,
                    }
                    if command.admission_result is not None:
                        progress["state"] = "admitted"
                    elif command.admission_error is not None:
                        progress["state"] = "settled_with_error"
                        progress["reason"] = getattr(
                            command.admission_error, "code", "domain_conflict",
                        )
            finally:
                self._operator_command_lock.release()
        return {
            "schema": "devlegate.inspect-request.v1", "object_type": "service",
            "request_id": request_id, "receipt": receipt,
            "live_progress": progress, "samples_atomic": False,
            "informational": True, "mutation_authorized": False,
        }

    def _submit_operator_command(
        self,
        *,
        method: str,
        ticket_id: str,
        request_id: str,
        fingerprint: str,
        onto: str | None = None,
        execution_id: str | None = None,
        force: bool = False,
        plan_digest: str | None = None,
        expected_retry: dict[str, str] | None = None,
    ) -> dict[str, object]:
        from devlegate.ipc_protocol import mutation_retransmission

        new_command = False
        with self._operator_command_lock:
            receipt = self._mutable_receipt(request_id)
            if receipt is not None:
                if (
                    receipt.get("method") != method
                    or receipt.get("fingerprint") != fingerprint
                    or receipt.get("accepted") is not True
                ):
                    raise AdmissionRejected("request_id_collision",
                        f"request id collision: {method} request semantics differ"
                    )
                if method == "cleanup-workspaces" and isinstance(
                    receipt.get("result"), dict
                ):
                    return dict(receipt["result"])
                if method == "cleanup-workspaces":
                    # Admission was durable, but the owner may have been lost
                    # before the bounded sweep completed. Re-admit it so the
                    # operation is conservatively re-observed and replay-safe.
                    pass
                else:
                    return self._operator_ack(
                        method,
                        ticket_id,
                        onto,
                        execution_id,
                    )
            self._expire_operator_commands()
            existing = (self._operator_requests.get(request_id)
                        or self._operator_settled.get(request_id))
            if mutation_retransmission.get() and existing is None:
                raise AdmissionOutcomeUnknown(request_id, method=method)
            if existing is None and method == "reset":
                existing = next((entry for entry in self._operator_requests.values()
                                 if entry.method == "reset"
                                 and entry.fingerprint == fingerprint), None)
            if existing is not None:
                if existing.method != method or existing.fingerprint != fingerprint:
                    raise AdmissionRejected("request_id_collision",
                        f"request id collision: {method} request semantics differ"
                    )
                command = existing
            else:
                if self._state_write_uncertain:
                    raise AdmissionOutcomeUnknown(
                        request_id,
                        "runtime state write outcome uncertain; restart required",
                        method=method,
                    )
                if self._operator_admission_closed():
                    raise AdmissionRejected("draining",
                        "service is draining; runtime command was not admitted",
                    )
                if len(self._operator_waiting) >= OPERATOR_WAITING_CAPACITY:
                    raise AdmissionRejected("queue_full",
                        "owner admission queue full; request was not admitted"
                    )
                command = OperatorCommand(
                    request_id=request_id,
                    method=method,
                    fingerprint=fingerprint,
                    ticket_id=ticket_id,
                    onto=onto,
                    execution_id=execution_id,
                    force=force,
                    plan_digest=plan_digest,
                    expected_retry=(dict(expected_retry) if expected_retry else None),
                    claim_deadline=time.monotonic() + OPERATOR_ADMISSION_TIMEOUT,
                )
                self._operator_waiting.append(command)
                self._operator_requests[request_id] = command
                new_command = True
            if (command.waiters >= OPERATOR_WAITER_CAPACITY
                    or (request_id not in command.request_attachments
                        and len(command.request_attachments)
                        >= OPERATOR_WAITER_CAPACITY)):
                raise AdmissionRejected("waiter_limit",
                    "owner admission waiter limit reached; request was not attached"
                )
            command.waiters += 1
            command.request_attachments[request_id] = (
                command.request_attachments.get(request_id, 0) + 1
            )
            if request_id != command.request_id:
                self._operator_requests[request_id] = command
        if new_command:
            self.wake()
        try:
            command.admission_event.wait(
                max(0, command.claim_deadline - time.monotonic()),
            )
            with self._operator_command_lock:
                self._expire_operator_commands()
                if command.admission_event.is_set():
                    return self._admission_result(command)
                receipt = self._mutable_receipt(command.request_id)
                if (not self._state_write_uncertain and receipt is not None
                        and receipt.get("fingerprint") == command.fingerprint
                        and receipt.get("accepted") is True
                        and command.method not in {"cleanup-workspaces", "reset"}):
                    return self._operator_ack(
                        command.method, command.ticket_id, command.onto,
                        command.execution_id,
                    )
                raise AdmissionOutcomeUnknown(command.request_id, method=command.method)
        finally:
            with self._operator_command_lock:
                command.waiters -= 1
                count = command.request_attachments[request_id] - 1
                # Detached RESET aliases still identify this exact intent until
                # settlement. Bound distinct associations as well as waiters;
                # cycling disconnected aliases must not grow an active intent.
                command.request_attachments[request_id] = count
                self._forget_operator_command(command)

    def _forget_operator_command(self, command: OperatorCommand) -> None:
        if (not command.waiters and command.admission_event.is_set()
                and command is not self._operator_active_command):
            identities = command.request_attachments.keys() | {command.request_id}
            for request_id in identities:
                self._operator_requests.pop(request_id, None)
                self._retain_operator_result(request_id, command)

    def _retain_operator_result(
        self, request_id: str, command: OperatorCommand,
    ) -> None:
        self._operator_settled[request_id] = command
        while len(self._operator_settled) > (
            OPERATOR_WAITING_CAPACITY * OPERATOR_WAITER_CAPACITY
        ):
            del self._operator_settled[next(iter(self._operator_settled))]

    def _expire_operator_commands(self) -> None:
        """Called under the same gate as claim; expiry cannot cancel a claim."""
        now = time.monotonic()
        for command in tuple(self._operator_waiting):
            cancelled = command.cancelled.is_set()
            if now >= command.claim_deadline or cancelled:
                self._operator_waiting.remove(command)
                command.cancelled.set()
                reason = "cancelled" if cancelled else "expired"
                command.admission_error = AdmissionRejected(
                    f"{reason}_before_claim",
                    f"owner admission {reason} before claim; request was not admitted",
                )
                command.admission_event.set()
                self._forget_operator_command(command)

    def _validate_retry_admission(self, ticket_id: str, force: bool = False) -> None:
        """Validate retry admission on the owner thread."""
        if force:
            self._validate_force_retry_admission(ticket_id)
            return
        if self.service_snapshot().worker_running:
            raise DevlegateError("service worker is already running")
        if self._state.get("phase") == "agent_running":
            execution_ticket = self._bound_ticket_id()
            if execution_ticket != ticket_id:
                raise DevlegateError(
                    f"ticket {ticket_id} does not match the persisted interrupted "
                    "execution"
                )
            stage = self._state.get("execution_stage")
            if stage not in {"worker-running", "post-worker"}:
                raise DevlegateError("persisted execution is not currently retryable")
            identity = _worker_identity_from_value(
                self._state.get("worker_identity"),
                self._state.get("execution_id"),
            )
            if stage == "worker-running" and identity is None:
                raise DevlegateError("service worker ownership cannot be proven absent")
            try:
                binding = self._execution_generation_binding()
                worker = binding.worker_attempt()
                if worker.boundary_inode is not None:
                    raise DevlegateError(
                        "known worker return awaits retirement/publication",
                    )
                if (identity is not None
                        and self.recovery_worker_observation(identity) != "absent"):
                    raise DevlegateError("service worker is already running")
                if stage == "post-worker":
                    binding.require_worker_retirement()
            except (
                ContainmentError, ExecutionWorkspaceError,
                WorkerSupervisionError, OSError,
            ) as error:
                raise DevlegateError(str(error)) from error
            return
        candidate_ids = {
            candidate.ticket_id for candidate in self._interactive_retry_candidates()
        }
        if ticket_id not in candidate_ids:
            raise DevlegateError(f"ticket {ticket_id} is not currently retryable")

    def _validate_force_retry_admission(self, ticket_id: str) -> None:
        state = self._state
        if state.get("phase") != "agent_running" or state.get(
            "execution_stage"
        ) not in {
            "worker-launch",
            "worker-running",
        }:
            raise DevlegateError(
                "forced retry requires a stranded worker-running execution"
            )
        if self._bound_ticket_id(state) != ticket_id:
            raise DevlegateError("requested ticket does not match the active execution")
        execution_id = state.get("execution_id")
        if not isinstance(execution_id, str) or not execution_id:
            raise DevlegateError("forced retry requires an exact execution identity")
        identity = _worker_identity_from_value(
            state.get("worker_identity"), execution_id
        )
        if identity is None:
            raise DevlegateError("worker ownership is not proven absent")
        try:
            self._require_execution_generation(clean=False)
            worker_receipt = self._execution_generation_binding().worker_attempt()
            if worker_receipt.boundary_inode is not None:
                raise DevlegateError(
                    "known worker return awaits retirement/publication",
                )
            observation = self.recovery_worker_observation(identity)
        except (
            ContainmentError, ExecutionWorkspaceError, WorkerSupervisionError, OSError,
        ) as error:
            raise DevlegateError(str(error)) from error
        if (observation != "absent"
                or observe_worker_identity(identity, exact_leader=True) != "absent"):
            raise DevlegateError(
                f"worker ownership is {observation}; forced retry requires absent"
            )
        if worker_receipt.identity != state.get("worker_identity"):
            raise DevlegateError(
                "worker launch evidence does not match runtime process identity"
            )
        admitted_product = state.get("local_head")
        if not isinstance(admitted_product, str) or not admitted_product:
            raise DevlegateError(
                "forced retry product admission identity is incomplete"
            )
        product = self._observe_product_generation(admitted_product)
        if not product["stable"]:
            if product.get("classification") == "unobservable":
                raise DevlegateError(
                    "product remote could not be observed; "
                    "retry when connectivity returns"
                )
            raise DevlegateError(
                "product generation changed; use normal product reconciliation"
            )
        admitted_control = self._execution_admission().admitted_control
        if not isinstance(admitted_control, str) or not admitted_control:
            raise DevlegateError(
                "forced retry control admission identity is incomplete"
            )
        current_head, _remote_head = self._sync_control()
        try:
            control_is_ancestor = is_ancestor(
                self.control_worktree,
                admitted_control,
                current_head,
                runner=self._git_runtime,
            )
        except GitAncestryError as error:
            raise DevlegateError(
                "control history diverged; use explicit control reconciliation"
            ) from error
        if not control_is_ancestor:
            raise DevlegateError(
                "control history diverged; use explicit control reconciliation"
            )
        reopening = self._ticket_reopening(current_head, ticket_id)
        if reopening and not reopening.includes(
            self.control_worktree, admitted_control, runner=self._git_runtime,
        ):
            raise DevlegateError("stranded execution predates the reopening")
        ticket_store = self._ticket_store(head=current_head, require_clean=True)
        ticket = ticket_store.by_id.get(ticket_id)
        if (
            ticket is None
            or ticket.state != "todo"
            or ticket not in ticket_store.runnable
        ):
            raise DevlegateError(f"ticket {ticket_id} is not currently runnable")
        old_body = self._admitted_ticket().body
        if ticket.body == old_body:
            raise DevlegateError(
                "current ticket body is unchanged; use ordinary retry/recovery"
            )
        branch = state.get("execution_branch")
        path = state.get("execution_path")
        base = state.get("execution_base_head")
        if not all(isinstance(value, str) and value for value in (branch, path, base)):
            raise DevlegateError("persisted execution workspace identity is incomplete")
        manager = self._execution_generation_binding().manager
        if branch != manager.branch or Path(path) != manager.path:
            raise DevlegateError("retained execution workspace topology is invalid")
        inspection = manager.inspect(base)
        if inspection.classification != "REUSABLE" and inspection.reason != (
            "execution worktree is dirty"
        ):
            raise DevlegateError(
                f"retained execution workspace is not reusable: {inspection.reason}"
            )
        registrations = manager._registrations()
        registration = registrations.get(manager.path.resolve())
        if registration is None or not manager.path.is_dir():
            raise DevlegateError("retained execution workspace is not registered")
        try:
            workspace = manager._validate_existing(registration, base)
            manager.verify_submodules(workspace)
        except (ExecutionWorkspaceError, OSError) as error:
            raise DevlegateError(
                f"retained execution workspace integrity could not be proven: {error}"
            ) from error

    def _force_retry_transition(
        self,
        ticket_id: str,
        request_id: str,
        receipt: dict[str, object],
        receipts: dict[str, object],
    ) -> None:
        """Checkpoint and retire a proven stranded execution before retry."""
        try:
            self._require_execution_generation(clean=False)
        except (ExecutionWorkspaceError, OSError) as error:
            raise WorkflowBlockedError(str(error)) from error
        binding = self._execution_generation_binding()
        state = self._state
        execution_id = str(state["execution_id"])
        old_control = self._execution_admission().admitted_control
        current_control, _remote_head = self._sync_control()
        manager = binding.manager
        registration = manager._registrations().get(manager.path.resolve())
        if registration is None:
            raise DevlegateError("retained execution workspace is not registered")
        try:
            try:
                binding.require_worker_retirement()
            except UnprovenResource:
                worker = binding.worker_attempt()
                identity = _worker_identity_from_value(worker.identity, execution_id)
                if (identity is None or worker.identity != state.get("worker_identity")
                        or self.recovery_worker_observation(identity) != "absent"
                        or observe_worker_identity(identity, exact_leader=True)
                        != "absent"):
                    raise ExecutionWorkspaceError(
                        "forced retry worker retirement is unproven"
                    ) from None
                # Forced retry retires an independently observed lost worker;
                # normal completion records this at the supervisor return.
                self._record_worker_effect(binding.record_worker_retirement)
            workspace = manager._validate_existing(
                registration, str(state["execution_base_head"])
            )
            manager.verify_submodules(workspace)
            checkpoint = self._form_checkpoint(
                binding, dataclasses.replace(
                    workspace, head=self._require_worker_start(binding),
                ), title="forced retry recovery",
                summary=("preserve stranded worker progress before retrying "
                         "changed ticket generation"),
                purpose="force",
            )
        except (
            ContainmentError, ExecutionWorkspaceError, WorkerSupervisionError, OSError,
        ) as error:
            raise DevlegateError(
                f"forced retry workspace checkpoint failed: {error}"
            ) from error
        evidence_ref = f"refs/devlegate/recovery/force-retry/{ticket_id}/{execution_id}"
        if binding is not None:
            self._receipt_code_pin(binding, evidence_ref, checkpoint.after_head)
        existing = resolve_commit(self.repo, evidence_ref, runner=self._git_runtime)
        if existing is not None and existing != checkpoint.after_head:
            raise DevlegateError("forced retry evidence ref has conflicting identity")
        if existing is None:
            pinned = create_ref_if_absent(
                self.repo, evidence_ref, checkpoint.after_head, runner=self._git_runtime
            )
            if pinned.returncode:
                raise DevlegateError("cannot preserve forced retry evidence")
        todo_fingerprint, _ = _todo_fingerprint(self.control_worktree, self.todo_path)
        failed = self._state.get("failed_executions", {})
        if not isinstance(failed, dict):
            failed = {}
        failed = {
            **failed,
            ticket_id: {
                "execution_id": execution_id,
                "product_head": state["local_head"],
                "remote_head": state["remote_head"],
                "control_head": old_control,
                "current_control_head": current_control,
                "todo_fingerprint": todo_fingerprint,
                "interrupted": True,
                "interruption_kind": "forced_retry",
                "reason": (
                    "forced retry after lost worker and changed descendant ticket "
                    "generation"
                ),
                "checkpoint": checkpoint.after_head,
                "evidence_ref": evidence_ref,
            },
        }
        self._save_state(
            "idle",
            clear_execution=True,
            preserve_resume_required=True,
            execution_stage=None,
            failed_executions=failed,
            resume_required={
                "status": "required",
                "ticket_id": ticket_id,
                "checkpoint": checkpoint.after_head,
                "execution_id": execution_id,
                "evidence_ref": evidence_ref,
                "force_retry": True,
                "execution_base_head": state["execution_base_head"],
            },
            force_retry_authorization={
                "status": "admitted",
                "request_id": request_id,
                "ticket_id": ticket_id,
                "old_execution_id": execution_id,
                "control_head": current_control,
                "todo_fingerprint": todo_fingerprint,
                "checkpoint": checkpoint.after_head,
                "execution_base_head": state["execution_base_head"],
            },
            mutable_receipts={**receipts, request_id: receipt},
            force_retry_provenance={
                "old_execution_id": execution_id,
                "ticket_id": ticket_id,
                "admitted_control_head": old_control,
                "current_control_head": current_control,
                "product_head": state["local_head"],
                "checkpoint": checkpoint.after_head,
                "evidence_ref": evidence_ref,
                "reason": (
                    "forced retry after lost worker and changed descendant ticket "
                    "generation"
                ),
            },
            rework_provenance=None,
            handled_control_head=current_control,
            # Leave the current ticket generation unhandled so the forced
            # authorization produces the fresh execution below.
            handled_todo_fingerprint="",
        )

    def _validate_drop_admission(
        self, ticket_id: str, execution_id: str | None
    ) -> tuple[ExecutionReport, ExecutionWorkspace] | None:
        if not isinstance(execution_id, str) or not execution_id:
            raise DevlegateError("drop requires an exact execution identity")
        if self._drop_already_completed(ticket_id, execution_id):
            return
        state = self._state
        if state.get("phase") != "agent_running":
            raise DevlegateError("execution is not currently droppable")
        if self._bound_ticket_id(state) != ticket_id:
            raise DevlegateError("requested ticket does not match the active execution")
        if state.get("execution_id") != execution_id:
            raise DevlegateError("requested execution is no longer active")
        if state.get("execution_stage") != "lifecycle":
            raise DevlegateError(
                "drop is currently limited to blocked lifecycle executions"
            )
        if state.get("worker_identity") is not None:
            raise DevlegateError("cannot drop an execution with worker ownership")
        if (
            self._has_pending_reconciliation()
            or self._has_pending_accepted_integration()
        ):
            raise DevlegateError(
                "drop is unsafe while reconciliation or accepted integration is pending"
            )
        try:
            evidence = self._validate_drop_evidence(ticket_id, execution_id)
            self._require_cycle_candidate_disposal(execution_id)
            return evidence
        except (ExecutionWorkspaceError, EvidenceError, OSError) as error:
            raise DevlegateError(f"drop authority refused: {error}") from error

    def _drop_candidate_from_state(self) -> tuple[dict[str, str], ...]:
        state = self._state
        ticket_id = self._bound_ticket_id(state)
        execution_id = state.get("execution_id")
        if (
            state.get("phase") != "agent_running"
            or state.get("execution_stage") != "lifecycle"
            or state.get("worker_identity") is not None
            or not isinstance(ticket_id, str)
            or not isinstance(execution_id, str)
        ):
            return ()
        pending = state.get("pending_execution_report")
        try:
            report = ExecutionReport.from_dict(pending)
            self._report_matches_execution_binding(report)
        except (ExecutionReportError, WorkflowBlockedError):
            return ()
        if report.workspace_head is None:
            return ()
        title = self._admitted_ticket().title
        return (
            {
                "id": ticket_id,
                "title": title if isinstance(title, str) and title else ticket_id,
                "reason": "control authority withdrawn; lifecycle replay refused",
                "kind": "lifecycle",
                "execution_id": execution_id,
                "stage": "lifecycle",
            },
        )

    def _plan_product_authorization(self, command: OperatorCommand) -> ActiveTransfer:
        current = self.reconciliation_pending()
        if (
            self._state.get("phase") != "idle"
            or self._state.get("worker_identity") is not None
            or self._state.get("execution_id") != current["execution_id"]
        ):
            raise DevlegateError(
                "product authorization requires the retained execution"
            )
        if (current["ticket_id"], current["execution_id"]) != (
            command.ticket_id, command.execution_id,
        ):
            raise DevlegateError("authorization does not match the pending execution")
        if self._state.get("transfer_progress"):
            raise DevlegateError("a transfer is already admitted")
        if requires_retry(self, current):
            raise DevlegateError(
                f"interrupted execution requires retry {command.ticket_id}"
            )
        assert command.onto is not None
        try:
            return plan_transfer(self, current, command.onto, automatic=False)
        except (ExecutionWorkspaceError, EvidenceError, GitObservationError,
                GitAncestryError, OSError, subprocess.CalledProcessError) as error:
            raise DevlegateError(str(error)) from error

    def _automatic_zero_delta_authorization(
        self,
        ticket_store: TicketStore,
        execution_plan: ExecutionPlan,
        local_head: str,
        remote_head: str,
    ) -> ExecutionAuthorization | None:
        retry = self._state.get("automatic_retry")
        if not isinstance(retry, dict) or retry.get("status") not in {
            "pending_admission",
            "admitted",
        }:
            return None
        ticket_id = retry.get("ticket_id")
        original_base = retry.get("original_base")
        if not isinstance(ticket_id, str) or not isinstance(original_base, str):
            raise WorkflowBlockedError("automatic zero-delta retry identity is invalid")
        ticket = ticket_store.by_id.get(ticket_id)
        if (
            ticket is None
            or ticket.state != "todo"
            or ticket not in ticket_store.runnable
        ):
            completed = {**retry, "status": "not_admitted"}
            self._save_state(
                "idle",
                automatic_retry=None,
                last_automatic_retry=completed,
            )
            _log(
                f"automatic zero-delta retry skipped; ticket {ticket_id} "
                "is no longer executable"
            )
            return None
        if execution_plan.ticket_id != ticket_id:
            return None
        if execution_plan.action != "run-worker" or execution_plan.bound:
            return None
        if local_head != remote_head or local_head == original_base:
            raise WorkflowBlockedError(
                "automatic zero-delta retry requires one current product generation"
            )
        try:
            product_is_descendant = is_ancestor(
                self.repo, original_base, local_head, runner=self._git_runtime
            )
        except GitAncestryError as error:
            raise WorkflowBlockedError(
                "automatic zero-delta retry product history could not be observed"
            ) from error
        if not product_is_descendant:
            raise WorkflowBlockedError(
                "automatic zero-delta retry product history is not a descendant"
            )
        if retry.get("product_head") != local_head:
            retry = {**retry, "product_head": local_head}
            self._save_state("idle", automatic_retry=retry)
        return ExecutionAuthorization(ticket_id, "zero_delta_product_drift")

    def _discard_ineligible_zero_delta_retry(
        self, ticket_store: TicketStore, control_head: str,
    ) -> None:
        retry = self._state.get("automatic_retry")
        if not isinstance(retry, dict) or retry.get("status") != ("pending_admission"):
            return
        ticket_id = retry.get("ticket_id")
        if not isinstance(ticket_id, str):
            raise WorkflowBlockedError("automatic zero-delta retry identity is invalid")
        ticket = ticket_store.by_id.get(ticket_id)
        reopening = self._ticket_reopening(control_head, ticket_id)
        if (
            ticket is not None
            and ticket.state == "todo"
            and ticket in ticket_store.runnable
            and (reopening is None or reopening.includes(
                self.control_worktree, str(retry["control_head"]),
                runner=self._git_runtime,
            ))
        ):
            return
        self._save_state(
            "idle",
            automatic_retry=None,
            last_automatic_retry={**retry, "status": "not_admitted"},
        )
        _log(
            f"automatic zero-delta retry skipped; ticket {ticket_id} "
            "is no longer executable"
        )

    def _validate_control_reconcile_admission(
        self, from_head: str, to_head: str
    ) -> None:
        if self.service_snapshot().worker_running or self._state.get("phase") != "idle":
            raise DevlegateError(
                "control reconciliation requires an idle service with no live execution"
            )
        if self._state.get("delivery") is not None:
            raise DevlegateError(
                "control reconciliation is unsafe while accepted integration is pending"
            )
        reconciliation = self._state.get("reconciliation")
        if isinstance(reconciliation, dict) and reconciliation.get("status") == (
            "pending"
        ):
            raise DevlegateError(
                "control reconciliation is unsafe while product-base reconciliation "
                "is pending"
            )
        self._validate_control_worktree()
        observation = self._git_observation(self.control_worktree, self.control_branch)
        if not observation.working_tree_clean:
            raise DevlegateError("control working tree is dirty")

        local = self._resolve_commit_runtime(self.control_worktree, "HEAD")
        if local != from_head:
            raise DevlegateError(
                f"control local HEAD changed; expected {from_head}, found {local}"
            )
        fetch = fetch_ref(
            self.control_worktree,
            self.remote_name,
            self.control_branch,
            prune=True,
            runner=self._git_runtime,
        )
        if fetch.returncode:
            raise DevlegateError(
                f"cannot freshly fetch control branch: {fetch.stderr.strip()}"
            )
        remote_ref = f"{self.remote_name}/{self.control_branch}"
        observed_remote = resolve_commit(
            self.control_worktree,
            f"refs/remotes/{remote_ref}",
            runner=self._git_runtime,
        )
        if observed_remote is None:
            raise DevlegateError(f"control remote branch not found: {remote_ref}")
        if observed_remote != to_head:
            raise DevlegateError(
                f"control remote HEAD changed; expected {to_head}, "
                f"found {observed_remote}"
            )
        try:
            histories_are_related = is_ancestor(
                self.control_worktree, from_head, to_head, runner=self._git_runtime
            ) or is_ancestor(
                self.control_worktree, to_head, from_head, runner=self._git_runtime
            )
        except GitAncestryError as error:
            raise DevlegateError(
                "control history could not be observed; reconciliation is unsafe"
            ) from error
        if histories_are_related:
            raise DevlegateError(
                "control reconciliation is unnecessary; histories are not divergent"
            )

    def _validate_operator_admission(self, command: OperatorCommand) -> None:
        if self._state_write_uncertain:
            raise DevlegateError(
                "runtime state write outcome uncertain; restart required"
            )
        if command.method == "reset":
            return
        from devlegate.ticket_reset import active as reset_active

        if reset_active(self):
            raise DevlegateError("ticket reset is in progress")
        if command.method == "abandonment-recover":
            try:
                self._validate_abandonment_recovery(command)
            except (EvidenceError, GitObservationError) as error:
                raise DevlegateError(str(error)) from error
            return
        if command.method == "cleanup-workspaces":
            if command.ticket_id != "__workspaces__" or command.onto is None:
                raise DevlegateError("workspace cleanup request identity is incomplete")
            try:
                limit = int(command.onto)
            except ValueError as error:
                raise DevlegateError("workspace cleanup limit is invalid") from error
            if limit < 1:
                raise DevlegateError("workspace cleanup limit must be positive")
            command.cleanup_cohort = self._stage_workspace_cleanup_cohort(
                command, limit,
            )
            return
        if command.method == "retry":
            self._require_retry_binding(command)
            self._recover_no_start()
            eligibility = self._runtime_store.no_start_eligibility(self._state)
            if not command.force and eligibility.worker is not None:
                if (eligibility.reason != NO_START_HOLD
                        and eligibility.session_id is None
                        or eligibility.grant is not None
                        or command.ticket_id != self._bound_ticket_id()):
                    raise DevlegateError("ticket is not currently retryable")
                self._validate_retry_admission(command.ticket_id)
                self._require_execution_generation(clean=False)
                binding = self._execution_generation_binding()
                self._require_handoff_worker_retirement(binding)
                worker = eligibility.worker
                command.execution_id = worker.execution_id
                command.no_start_dispatch = NoStartDispatch(
                    worker.execution_id, self._execution_admission().cycle_id,
                    worker.generation, worker.attempt, worker.launch_id,
                    worker.start, secrets.token_hex(16),
                )
                return
            current = self._state.get("reconciliation") or {}
            if (
                not command.force and self._state.get("phase") == "idle"
                and current.get("status") == "pending"
                and current.get("ticket_id") == command.ticket_id
                and current.get("execution_id") == self._state.get("execution_id")
                and self._state.get("worker_identity") is None
                and requires_retry(self, current)
            ):
                marker = self._state.get("manual_retry_required")
                base = self._state.get("execution_base_head")
                if marker is not None and (
                    marker.get("ticket_id") != command.ticket_id
                    or marker.get("execution_id") != current["execution_id"]
                    or marker.get("generation") != current["original_base"]
                    or marker.get("generation") != base
                ):
                    raise DevlegateError(
                        "manual retry hold does not match retained execution"
                    )
                command.retry_retained = True
                command.execution_id = current["execution_id"]
                return
            self._validate_retry_admission(command.ticket_id, command.force)
            return
        if command.method == "drop":
            self._validate_drop_admission(command.ticket_id, command.execution_id)
            return
        if command.method == "reconcile-authorize-product":
            command.transfer_plan = self._plan_product_authorization(command)
            return
        if command.method == "reconcile-resolve":
            progress = self._state.get("transfer_progress") or {}
            conflict = progress.get("conflict")
            if (
                self._state.get("phase") != (
                    "idle" if progress.get("active_installation") else "agent_pending"
                )
                or self._bound_ticket_id() != command.ticket_id
                or self._state.get("worker_identity") is not None
                or not isinstance(conflict, dict)
            ):
                raise DevlegateError("ticket has no waiting transfer candidate")
            if command.onto != conflict.get("path"):
                raise DevlegateError("confirmation must name the waiting candidate")
            if progress.get("confirmation") is not None:
                raise DevlegateError("candidate confirmation is already recorded")
            product = self._observe_product_generation(conflict["identity"]["target"])
            if not product["stable"]:
                raise DevlegateError(f"stale candidate retained: {product['reason']}")
            return
        if command.method == "reconcile-control":
            if command.onto is None:
                raise DevlegateError(
                    "reconcile-control requires both control revisions"
                )
            self._validate_control_reconcile_admission(command.ticket_id, command.onto)
            return
        raise DevlegateError(f"unsupported operator command: {command.method}")

    @staticmethod
    def _operator_ack(
        method: str,
        ticket_id: str,
        onto: str | None,
        execution_id: str | None = None,
    ) -> dict[str, object]:
        if method == "cleanup-workspaces":
            return {"accepted": True, "ticket_id": ticket_id}
        if method == "retry":
            return {"accepted": True, "ticket_id": ticket_id}
        if method == "drop":
            if execution_id is None:
                raise DevlegateError("drop requires an exact execution identity")
            return {
                "accepted": True,
                "ticket_id": ticket_id,
                "execution_id": execution_id,
            }
        if method == "abandonment-recover":
            if execution_id is None or onto is None:
                raise DevlegateError(
                    "abandonment recovery requires an exact execution and head"
                )
            return {
                "accepted": True,
                "ticket_id": ticket_id,
                "execution_id": execution_id,
                "observed_head": onto,
            }
        if method == "reconcile-control":
            if onto is None:
                raise DevlegateError(
                    "reconcile-control requires both control revisions"
                )
            return {"accepted": True, "from": ticket_id, "to": onto}
        if method == "reconcile-resolve":
            return {"accepted": True, "ticket_id": ticket_id}
        if method == "reconcile-authorize-product":
            return {"accepted": True, "ticket_id": ticket_id,
                    "execution_id": execution_id, "to": onto}
        raise DevlegateError(f"unsupported operator command: {method}")

    @staticmethod
    def _admission_result(command: OperatorCommand) -> dict[str, object]:
        if command.admission_error is not None:
            raise command.admission_error
        if command.admission_result is None:
            raise DevlegateError("service did not produce an operator admission result")
        return command.admission_result

    def _mutable_receipt(self, request_id: str) -> dict[str, object] | None:
        with self._receipt_lock:
            receipts = self._state.get("mutable_receipts", {})
            if not isinstance(receipts, dict):
                raise DevlegateError("invalid mutable request receipt state")
            receipt = receipts.get(request_id)
            if receipt is None:
                return None
            if (
                not isinstance(receipt, dict)
                or not set(receipt).issubset(
                    {
                        "method",
                        "fingerprint",
                        "ticket_id",
                        "accepted",
                        "execution_id",
                        "result",
                        "cohort",
                        "no_start_dispatch",
                    }
                )
                or not {"method", "fingerprint", "ticket_id", "accepted"}.issubset(
                    receipt
                )
            ):
                raise DevlegateError("invalid mutable request receipt")
            if not all(
                isinstance(receipt[field], str) and receipt[field]
                for field in ("method", "fingerprint", "ticket_id")
            ) or not isinstance(receipt["accepted"], bool):
                raise DevlegateError("invalid mutable request receipt")
            execution_id = receipt.get("execution_id")
            if execution_id is not None and (
                not isinstance(execution_id, str) or not execution_id
            ):
                raise DevlegateError("invalid mutable request receipt execution")
            result = receipt.get("result")
            if result is not None and not isinstance(result, dict):
                raise DevlegateError("invalid mutable request receipt result")
            if "no_start_dispatch" in receipt:
                try:
                    binding = NoStartDispatch.restore(receipt["no_start_dispatch"])
                except WorkerAttemptError as error:
                    raise DevlegateError(str(error)) from error
                if (receipt["method"] != "retry" or receipt["accepted"] is not True
                        or binding.execution_id != execution_id):
                    raise DevlegateError("invalid no-start retry receipt")
            cohort = receipt.get("cohort")
            if cohort is not None and (
                not isinstance(cohort, list)
                or any(
                    not isinstance(item, dict)
                    or set(item) - {"control_head", "generation"}
                    != {"ticket_id", "path", "branch", "head"}
                    or ("generation" in item and (
                        not isinstance(item["generation"], str)
                        or re.fullmatch(r"[0-9a-f]{64}", item["generation"]) is None
                    ))
                    or ("control_head" in item and not _is_git_identity(
                        item["control_head"],
                    ))
                    or not all(
                        isinstance(item[field], str) and item[field]
                        for field in ("ticket_id", "path", "branch", "head")
                    )
                    for item in cohort
                )
            ):
                raise DevlegateError("invalid workspace cleanup cohort")
            return dict(receipt)

    def _require_retry_binding(self, command: OperatorCommand) -> None:
        if command.expected_retry is not None:
            try:
                observed = self._retry_binding(command.ticket_id)
            except (DevlegateError, RuntimeStoreError) as error:
                raise AdmissionRejected("domain_conflict",
                    f"retry binding unavailable for {command.ticket_id}; "
                    f"expected {command.expected_retry}, "
                    f"observed unavailable ({error}); "
                    "inspect retry candidates and select again",
                ) from error
            if observed != command.expected_retry:
                raise AdmissionRejected("domain_conflict",
                    f"retry binding changed for {command.ticket_id}; "
                    f"expected {command.expected_retry}, observed {observed}; "
                    "inspect retry candidates and select again"
                )

    def _record_operator_admission(self, command: OperatorCommand) -> None:
        if command.method == "drop":
            self._drop_owned(command.ticket_id, command.execution_id)
        # Publish immutable replacement maps only after native settlement.
        # Receipt readers must not wait behind Git or the writer transaction.
        with self._state_write_lock:
            receipts = self._state.get("mutable_receipts", {})
            if not isinstance(receipts, dict):
                raise DevlegateError("invalid mutable request receipt state")
            updated = dict(receipts)
            receipt = {
                "method": command.method,
                "fingerprint": command.fingerprint,
                "ticket_id": command.ticket_id,
                "accepted": True,
            }
            execution_id = getattr(command, "execution_id", None)
            if execution_id is not None:
                receipt["execution_id"] = execution_id
            if command.no_start_dispatch is not None:
                receipt["no_start_dispatch"] = dataclasses.asdict(
                    command.no_start_dispatch,
                )
            if command.method == "cleanup-workspaces":
                if command.cleanup_cohort is None:
                    raise DevlegateError("workspace cleanup cohort was not validated")
                receipt["cohort"] = command.cleanup_cohort
            if command.method == "retry" and command.force:
                self._force_retry_transition(
                    command.ticket_id, command.request_id, receipt, updated
                )
                return
            updated[command.request_id] = receipt
            transfer_progress = (
                planned_progress(command.transfer_plan)
                if command.transfer_plan else None
            )
            if command.method == "reconcile-resolve":
                # Persist the exact decision alongside its replay receipt. The
                # scheduler validates and applies it under repository ownership,
                # after admission and without the command lock.
                transfer_progress = {
                    **self._state["transfer_progress"],
                    "confirmation": {
                        "request_id": command.request_id,
                        "source_digest": command.plan_digest,
                    },
                    "resolution_error": None,
                }
            manual_retry = self._state.get("manual_retry_required")
            clear_manual_retry = (
                command.method == "retry"
                and isinstance(manual_retry, dict)
                and manual_retry.get("ticket_id") == command.ticket_id
                and (
                    self._state.get("execution_id") == manual_retry.get("execution_id")
                    or not self._state.get("execution_id")
                )
                and (
                    self._state.get("execution_base_head")
                    == manual_retry.get("generation")
                    or not self._state.get("execution_base_head")
                )
            )
            self._save_state(
                str(self._state["phase"]),
                reserve_resource=(
                    command.transfer_plan.binding if command.transfer_plan else None
                ),
                mutable_receipts=updated,
                **({"manual_retry_required": None} if clear_manual_retry else {}),
                **({"reconciliation": {
                    **self._state["reconciliation"], "retry_authorized": True,
                }} if command.retry_retained else {}),
                **({"transfer_progress": transfer_progress} if transfer_progress
                   else {}),
            )

    def _stage_workspace_cleanup_cohort(
        self, command: OperatorCommand, limit: int,
    ) -> list[dict[str, str]]:
        previous = self._mutable_receipt(command.request_id)
        if previous is not None and isinstance(previous.get("cohort"), list):
            if any("control_head" not in item for item in previous["cohort"]):
                raise DevlegateError(
                    "retained cleanup cohort has no control admission identity",
                )
            return [dict(target) for target in previous["cohort"]]
        head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
        if head is None:
            raise DevlegateError("workspace cleanup control is unavailable")
        cohort = [
            {**target, "control_head": head}
            for target in self._workspace_cleanup_cohort(limit)
        ]
        for target in cohort:
            subjects = self._runtime_store.live_resources_for_ticket(
                target["ticket_id"],
            )
            current = [subject for subject in subjects
                       if self._runtime_store.custody(
                           subject.authorization.generation,
                       )[0] in {"current", "retiring"}]
            if len(current) == 1:
                target["generation"] = current[0].authorization.generation
        return cohort

    def _workspace_cleanup_cohort(
        self, limit: int, *, rotate: bool = True
    ) -> list[dict[str, str]]:
        """Capture a bounded, independently observed execution-resource set."""
        self._workspace_cleanup_observation_error = None
        registrations = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, "T-1", runner=self._git_runtime
        )._registrations()
        # Check the configured path before resolving it. Resolving first would
        # follow a substituted work root and make an external directory look
        # like an owned execution tree.
        work_root_path = self.execution_worktree_root / "work"
        work_root_symlinked = work_root_path.is_symlink()
        work_root = work_root_path if work_root_symlinked else work_root_path.resolve()
        candidates: dict[str, dict[str, str]] = {}
        for path, registration in sorted(
            registrations.items(), key=lambda item: str(item[0])
        ):
            if work_root_symlinked:
                continue
            try:
                relative = path.relative_to(work_root)
            except ValueError:
                continue
            if len(relative.parts) != 2 or not is_canonical_ticket_name(
                f"{relative.parts[0]}.md"
            ):
                continue
            ticket_id, generation = relative.parts
            if re.fullmatch(r"[0-9a-f]{64}", generation) is None:
                continue
            branch = registration.get("branch")
            head = registration.get("head")
            if (
                not isinstance(branch, str)
                or not branch.startswith("devlegate/work/")
                or not isinstance(head, str)
            ):
                continue
            candidates[str(relative)] = {
                "ticket_id": ticket_id,
                "path": str(path),
                "branch": branch,
                "head": head,
            }
        # A failed worktree removal can leave the owned checkout after Git has
        # already dropped its registration. Inspect only the ticket/slot depth;
        # never traverse a substituted ticket directory or workspace contents.
        if work_root_symlinked:
            self._workspace_cleanup_observation_error = (
                "managed execution work root is symlinked; ownership is ambiguous"
            )
        elif work_root.is_dir():
            for ticket_path in sorted(work_root.iterdir(), key=str):
                ticket_id = ticket_path.name
                if (not is_canonical_ticket_name(f"{ticket_id}.md")
                        or not (ticket_path.is_dir() or ticket_path.is_symlink())):
                    continue
                paths = ([ticket_path] if ticket_path.is_symlink()
                         else sorted(ticket_path.iterdir(), key=str))
                for path in paths:
                    if not (path.is_dir() or path.is_symlink()):
                        continue
                    slot = str(path.relative_to(work_root))
                    candidates.setdefault(slot, {
                        "ticket_id": ticket_id,
                        "path": str(path),
                        "branch": f"devlegate/work/{slot}",
                        # A directory without a registration/ref has no
                        # trustworthy execution generation.  Keep it visible
                        # as blocked rather than treating its name as proof.
                        "head": "",
                    })
        local = self._git_runtime(
            self.repo,
            "for-each-ref",
            "--format=%(refname) %(objectname)",
            "refs/heads/devlegate/work",
            check=False,
        )
        if local.returncode:
            raise WorkflowBlockedError("local execution refs could not be observed")
        for line in local.stdout.splitlines():
            ref, _, head = line.partition(" ")
            prefix = "refs/heads/devlegate/work/"
            if not ref.startswith(prefix) or not _is_git_identity(head):
                continue
            slot = ref[len(prefix) :]
            ticket_id, separator, generation = slot.partition("/")
            if (not separator or not is_canonical_ticket_name(f"{ticket_id}.md")
                    or re.fullmatch(r"[0-9a-f]{64}", generation) is None):
                continue
            candidate = candidates.setdefault(
                slot,
                {
                    "ticket_id": ticket_id,
                    "path": str(self.execution_worktree_root / "work" / slot),
                    "branch": f"devlegate/work/{slot}",
                    "head": head,
                },
            )
            # A lost registration can be discovered first as a checkout-only
            # candidate.  Preserve that path identity, but retain an exact ref
            # head so the independently safe ref stages can still converge.
            if not candidate.get("head"):
                candidate["head"] = head
        observed = self._git_runtime(
            self.repo,
            "ls-remote",
            self.remote_name,
            "refs/heads/devlegate/work/*",
            check=False,
        )
        if observed.returncode:
            # A remote outage is a retryable observation, not proof of absence.
            self._workspace_cleanup_observation_error = (
                observed.stderr.strip()
                or "upstream execution refs could not be observed"
            )
            observed_lines: list[str] = []
        else:
            observed_lines = observed.stdout.splitlines()
        for line in observed_lines:
            fields = line.split()
            if len(fields) != 2 or not _is_git_identity(fields[0]):
                continue
            prefix = "refs/heads/devlegate/work/"
            if not fields[1].startswith(prefix):
                continue
            slot = fields[1][len(prefix) :]
            ticket_id, separator, generation = slot.partition("/")
            if (not separator or not is_canonical_ticket_name(f"{ticket_id}.md")
                    or re.fullmatch(r"[0-9a-f]{64}", generation) is None):
                continue
            candidate = candidates.setdefault(
                slot,
                {
                    "ticket_id": ticket_id,
                    "path": str(self.execution_worktree_root / "work" / slot),
                    "branch": f"devlegate/work/{slot}",
                    "head": fields[0],
                },
            )
            if not candidate.get("head"):
                candidate["head"] = fields[0]
        keys = sorted(candidates)
        for record in (self._state.get("abandonment_retirements") or {}).values():
            if record["cleanup"]["status"] == "retired":
                continue
            admission = record["admission"]
            resources = admission["resources"]
            candidates.setdefault(resources["branch"].removeprefix("devlegate/work/"), {
                "ticket_id": admission["target_id"], "path": resources["path"],
                "branch": resources["branch"],
                "head": resources["local_head"] or admission["product_head"],
            })
            keys = sorted(candidates)
        if not keys:
            return []
        cursor = self._state.get("workspace_cleanup_cursor")
        if rotate and isinstance(cursor, str) and cursor in keys:
            start = (keys.index(cursor) + 1) % len(keys)
            keys = keys[start:] + keys[:start]
        return [candidates[key] for key in keys[:limit]]

    def _admit_operator_command(self, command: OperatorCommand) -> None:
        with self._runtime_store.owner_session():
            self._admit_operator_command_in_session(command)

    def _admit_operator_command_in_session(self, command: OperatorCommand) -> None:
        recording = False
        try:
            with self._operator_command_lock:
                if command.cancelled.is_set():
                    raise AdmissionRejected("cancelled_before_claim",
                        "request cancelled before claim; request was not admitted"
                    )
                if self._operator_admission_closed():
                    raise AdmissionRejected("draining",
                        "service is draining; runtime command was not admitted"
                    )
            if command.method != "reset":
                self._validate_operator_admission(command)
            else:
                from devlegate.ticket_reset import admit

                try:
                    command.admission_result = admit(self, command.ticket_id)
                except (ValueError, RuntimeError, OSError,
                        ExecutionWorkspaceError) as error:
                    raise DevlegateError(str(error)) from error
                return
            # Preserve native effect/settlement serialization with force writes.
            # Expensive observation above never holds the coordinator gate.
            with self._state_write_lock:
                if self._operator_admission_closed():
                    raise AdmissionRejected("draining",
                        "service is draining; runtime command was not admitted"
                    )
                if command.method == "retry":
                    self._require_retry_binding(command)
                recording = True
                self._record_operator_admission(command)
            if command.method == "cleanup-workspaces":
                assert command.onto is not None
                result = self.cleanup_workspaces(
                    apply=command.force,
                    limit=int(command.onto),
                    targets=(self._mutable_receipt(command.request_id) or {}).get(
                        "cohort"
                    ),
                    completed_only=True,
                )
                command.admission_result = result
                self._state["workspace_cleanup"] = {
                    "status": "applied",
                    "limit": int(command.onto),
                    "decisions": result.get("decisions", []),
                }
                with self._receipt_lock:
                    receipts = self._state.get("mutable_receipts", {})
                    if not isinstance(receipts, dict):
                        raise DevlegateError("invalid mutable request receipt state")
                    receipt = receipts.get(command.request_id)
                    if not isinstance(receipt, dict):
                        raise DevlegateError(
                            "workspace cleanup admission receipt is missing",
                        )
                    updated = dict(receipts)
                    updated[command.request_id] = {**receipt, "result": result}
                self._save_state(
                    str(self._state["phase"]), mutable_receipts=updated,
                    workspace_cleanup=self._state["workspace_cleanup"],
                )
                return
            command.admission_result = self._operator_ack(
                command.method, command.ticket_id, command.onto,
                getattr(command, "execution_id", None),
            )
        except DevlegateError as error:
            if isinstance(error, AdmissionRejected) and not self._state_write_uncertain:
                # Native admission gates can still refuse after observation has
                # entered a domain operation, before its fresh authority exists.
                command.admission_error = error
                raise
            if not recording:
                if self._state_write_uncertain:
                    command.admission_error = AdmissionOutcomeUnknown(
                        command.request_id, str(error), method=command.method,
                    )
                elif isinstance(error, AdmissionOutcomeUnknown):
                    command.admission_error = error
                    raise
                else:
                    command.admission_error = AdmissionRejected(
                        "domain_conflict", str(error),
                    )
                raise command.admission_error from error
            command.admission_error = AdmissionOutcomeUnknown(
                command.request_id, str(error), method=command.method,
            )
            self._state_write_uncertain = True
            raise command.admission_error from error
        except (GitObservationError, GitAncestryError) as error:
            if recording:
                self._state_write_uncertain = True
            command.admission_error = (
                AdmissionOutcomeUnknown(
                    command.request_id, str(error), method=command.method,
                )
                if recording else AdmissionRejected("domain_conflict",
                    f"admission evidence unavailable: {error}; "
                    "request was not admitted",
                )
            )
            raise command.admission_error from error
        except Exception:
            if recording:
                self._state_write_uncertain = True
            command.admission_error = AdmissionOutcomeUnknown(
                command.request_id, method=command.method,
            )
            raise
        finally:
            if command.admission_result is None and command.admission_error is None:
                command.admission_error = AdmissionOutcomeUnknown(
                    command.request_id, method=command.method,
                )
            command.admission_event.set()

    def _take_operator_command(self) -> OperatorCommand | None:
        with self._operator_command_lock:
            if self._operator_active or self._scheduler_active:
                return None
            command = self._claim_waiting_operator_command()
            if command is None:
                return None
            self._operator_active = True
            self._operator_active_command = command
            return command

    def _claim_waiting_operator_command(
        self, *, reset_only: bool = False,
    ) -> OperatorCommand | None:
        """Owner-only selection under the short coordinator gate."""
        self._expire_operator_commands()
        if self._operator_admission_closed():
            self._reject_pending_operator_command_on_shutdown()
            return None
        reset = next((c for c in self._operator_waiting if c.method == "reset"), None)
        command = reset or (self._operator_waiting[0]
                            if self._operator_waiting and not reset_only else None)
        if command is not None:
            self._operator_waiting.remove(command)
            command.claimed = True
        return command

    def _claim_owner_work(
        self, allow_operator: bool
    ) -> tuple[OperatorCommand | None, bool]:
        with self._operator_command_lock:
            if self._operator_active or self._scheduler_active:
                return None, False
            command = self._claim_waiting_operator_command() if allow_operator else None
            if command is not None:
                self._operator_active = True
                self._operator_active_command = command
                return command, False
            self._scheduler_active = True
            return None, True

    def _release_operator_command(self) -> None:
        with self._operator_command_lock:
            command = self._operator_active_command
            self._operator_active = False
            self._operator_active_command = None
            if command is not None:
                self._forget_operator_command(command)

    def _release_scheduler_iteration(self) -> None:
        with self._operator_command_lock:
            self._scheduler_active = False

    def _reject_pending_operator_command_on_shutdown(self) -> None:
        with self._operator_command_lock:
            commands = tuple(self._operator_waiting)
            self._operator_waiting.clear()
            for command in commands:
                command.admission_error = AdmissionRejected("draining",
                    "service is shutting down; runtime command was not admitted"
                )
                command.admission_event.set()
                self._forget_operator_command(command)

    def _operator_command_pending(self) -> bool:
        with self._operator_command_lock:
            self._expire_operator_commands()
            return bool(self._operator_waiting)

    def _operator_admission_closed(self) -> bool:
        return (self._service_shutdown.is_set()
                or self._stop_before_admission())

    def _require_fresh_reset_admission(self) -> None:
        """Check only fresh effects; committed RESET settlement stays replayable."""
        if self._state_write_uncertain:
            raise DevlegateError(
                "reset runtime write outcome uncertain; restart required",
            )
        if self._operator_admission_closed():
            raise AdmissionRejected(
                "draining", "service is draining; reset was not admitted",
            )

    def service_snapshot(self) -> ServiceSnapshot:
        """Return the latest published snapshot without performing observation I/O."""
        with self._snapshot_lock:
            return self._published_snapshot

    def live_execution_evidence(self) -> dict[str, object] | None:
        """Return proof of this process-owned execution, if it is provable."""
        self._assert_repository_owner()
        state = self._state
        if state.get("phase") not in {"agent_pending", "agent_running"}:
            return None
        execution_id = state.get("execution_id")
        ticket_id = self._active_ticket_id(state)
        if (
            not isinstance(execution_id, str)
            or not isinstance(ticket_id, str)
            or self._owned_execution_id != execution_id
        ):
            return None
        evidence = {
            "ticket_id": ticket_id,
            "execution_id": execution_id,
            "stage": state.get("execution_stage"),
            "ownership": "current-service",
        }
        if state.get("execution_stage") != "worker-running":
            return evidence
        if not self._workers.owns(execution_id):
            return None
        identity = _worker_identity_from_value(
            state.get("worker_identity"), execution_id
        )
        if identity is None or self._workers.observe(identity) != "matching-live":
            return None
        return {**evidence, "identity_state": "matching-live"}

    def _publish_service_snapshot(
        self,
        *,
        lifecycle: str | None = None,
        worker_running: bool | None = None,
        product: GitObservation | None | object = _UNSET,
        control: GitObservation | None | object = _UNSET,
        blocked_reason: str | None | object = _UNSET,
    ) -> None:
        with self._snapshot_lock:
            current = self._published_snapshot
            phase = str(self._state.get("phase", "idle"))
            active = phase in {"agent_pending", "agent_running"}
            selected_ticket_id = self._active_ticket_id()
            execution_id = self._state.get("execution_id")
            replacement = ServiceSnapshot(
                lifecycle=current.lifecycle if lifecycle is None else lifecycle,
                phase=phase,
                execution_stage=(
                    self._state.get("execution_stage")
                    if active and isinstance(self._state.get("execution_stage"), str)
                    else None
                ),
                worker_running=(
                    current.worker_running if worker_running is None else worker_running
                ),
                selected_ticket_id=(
                    selected_ticket_id
                    if active and isinstance(selected_ticket_id, str)
                    else None
                ),
                execution_id=(
                    execution_id if active and isinstance(execution_id, str) else None
                ),
                product=(current.product if product is _UNSET else product),
                control=(current.control if control is _UNSET else control),
                blocked_reason=(
                    current.blocked_reason
                    if blocked_reason is _UNSET
                    else blocked_reason
                ),
            )
            self._published_snapshot = replacement

    def _refresh_published_status(self) -> None:
        """Publish owner progress without acquiring guarded workflow evidence."""
        self._publish_service_snapshot()
        live_execution = self.live_execution_evidence()
        continuation = self._continuation_view(self._state)
        ticket = self._bound_ticket_id()
        try:
            bound_retry = (ticket, self._retry_binding(ticket)) if ticket else None
        except (RuntimeStoreError, DevlegateError):
            bound_retry = None
        with self._snapshot_lock:
            self._published_bound_retry = bound_retry
            self._published_live_execution = live_execution
            self._published_continuation = continuation
            reset = self._state.get("ticket_reset")
            if isinstance(reset, dict):
                from devlegate.ticket_reset import response

                self._published_reset = response(reset)
            else:
                self._published_reset = None

    def _continuation_view(self, state):
        if (state.get("phase") not in {"agent_pending", "agent_running"}
                or not state.get("execution_id")):
            return None
        eligibility = self._runtime_store.no_start_eligibility(state)
        fact = self._runtime_store.worker_interruption(str(state["execution_id"]))
        restoration = {}
        if fact is not None and fact.kind == "allowance-exhausted":
            restoration["restoration"] = (
                "known" if fact.reset_at is not None else "unknown"
            )
        if eligibility.session_id is not None:
            return {
                "kind": fact.kind, "state": "held" if eligibility.reason else "ready",
                "reason": eligibility.reason or "exact-session launch checks pending",
                "due_at_unix": (fact.reset_at if restoration else eligibility.due),
                **restoration,
            }
        worker = self._runtime_store.worker_attempt(str(state.get("execution_id")))
        if (worker is not None and not worker.settled
                and self._runtime_store.worker_interruption(
                    worker.execution_id, worker.attempt,
                ) is not None):
            return {"kind": fact.kind, "state": "retirement-unproven",
                    "reason": "exact retirement must be proved before continuation",
                    "due_at_unix": fact.reset_at, **restoration}
        return None

    def _record_worker_identity(
        self, identity: WorkerProcessIdentity, *, reset_admission: dict | None = None,
    ) -> None:
        from devlegate.ticket_reset import log_progress, queued_for_worker

        binding = self._execution_generation_binding()
        self._record_worker_effect(binding.identify_worker, identity)
        reset = queued_for_worker(
            self._state, reset_admission, self._bound_ticket_id(),
            identity.execution_id,
        )
        reset_fields = {}
        if reset is not None:
            reset_fields["ticket_reset"] = {
                **reset, "status": "started", "blocker": None,
            }
        self._save_state(
            "agent_running",
            execution_stage="worker-running",
            worker_identity=identity.as_dict(),
            **reset_fields,
        )
        if reset_fields:
            log_progress(self._state["ticket_reset"], "fresh execution started")
        self._refresh_published_status()

    def _record_worker_effect(self, effect, *args, **kwargs):
        """An uncertain native owner write grants no further effect permission."""
        try:
            with self._runtime_store.owner_session():
                return effect(*args, **kwargs)
        except (ExecutionWorkspaceError, RuntimeStoreError, OSError):
            self._state_write_uncertain = True
            raise

    def _workflow_paths(self) -> dict[str, str]:
        return {
            "backlog": self.backlog_path,
            "todo": self.todo_path,
            "review": self.review_path,
            "accepted": self.accepted_path,
            "done": self.done_path,
            "abandoned": self.abandoned_path,
        }

    @contextmanager
    def _stop_context(self, stop_event: threading.Event | None):
        with self._lifecycle_lock:
            previous = self._stop_event
            self._stop_event = stop_event
            if self._lifecycle_force:
                self._publish_force_permission()
        try:
            yield
        finally:
            with self._lifecycle_lock:
                self._stop_event = previous

    def _stop_requested(self) -> bool:
        return self._stop_event is not None and self._stop_event.is_set()

    def _raise_on_shutdown_interruption(
        self, result: subprocess.CompletedProcess[str]
    ) -> None:
        """Keep an intentional signal interruption out of workflow diagnostics."""
        kind = getattr(self._stop_event, "kind", None)
        expected_signal = {
            "operator_abort": signal.SIGINT,
        }.get(kind)
        if (
            self._stop_requested()
            and expected_signal is not None
            and result.returncode == -expected_signal
        ):
            raise ShutdownInterrupted

    def _git_runtime(
        self, repo: Path, *args: str, check: bool = True, input_text: str | None = None,
        output_bytes: bool = False,
        index_file: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run Git under the foreground shutdown policy for this runtime region."""
        self._assert_repository_owner()
        if index_file is not None:
            result = _git(repo, *args, check=False, input_text=input_text,
                          output_bytes=output_bytes, index_file=index_file)
        elif output_bytes:
            result = _git(repo, *args, check=False, output_bytes=True)
        elif input_text is None:
            result = _git(repo, *args, check=False)
        else:
            result = _git(repo, *args, check=False, input_text=input_text)
        if result.returncode:
            self._raise_on_shutdown_interruption(result)
        if check:
            result.check_returncode()
        return result

    def _merge_fast_forward_runtime(
        self, repo: Path, remote_ref: str, expected_old: str, expected_new: str
    ) -> subprocess.CompletedProcess[str]:
        """Recover one admitted product fast-forward at its owning workflow.

        The merge target is the immutable commit admitted in the WAL, never the
        mutable tracking ref.  Recovery is allowed only when the interrupted
        command left the expected checkout identity and clean state intact.
        """
        self._assert_repository_owner()
        expected_branch = self.current_branch
        if repo.resolve() != self.repo.resolve():
            raise DevlegateError(
                "product fast-forward was requested for another checkout"
            )

        def observe_safe_checkout() -> str:
            branch = self._branch_runtime(repo)
            if branch != expected_branch:
                raise DevlegateError(
                    "interrupted fast-forward changed the product checkout branch"
                )
            if self._worktree_root_runtime(repo) != repo.resolve():
                raise DevlegateError(
                    "interrupted fast-forward changed the product worktree identity"
                )
            if self._status_runtime(repo):
                raise DevlegateError(
                    "interrupted fast-forward left the product checkout ambiguous"
                )
            observed = self._resolve_commit_runtime(repo, "HEAD")
            if observed is None:
                raise WorkflowBlockedError("product HEAD could not be resolved")
            return observed

        # Resolve the tracking ref before the mutation so the admitted target is
        # proven current, then merge the object id rather than the mutable ref.
        resolved_target = self._resolve_commit_runtime(repo, remote_ref)
        if resolved_target != expected_new:
            raise DevlegateError(
                "fast-forward target changed before the admitted mutation"
            )
        try:
            result = merge_fast_forward(repo, expected_new, runner=self._git_runtime)
            if result.returncode == 0 and observe_safe_checkout() != expected_new:
                raise DevlegateError(
                    "fast-forward completed without reaching the admitted target"
                )
            return result
        except ShutdownInterrupted:
            observed = observe_safe_checkout()
            if observed == expected_new:
                return subprocess.CompletedProcess(
                    ["git", "merge", "--ff-only", expected_new], 0, "", ""
                )
            if observed != expected_old:
                raise DevlegateError(
                    "interrupted fast-forward changed HEAD to an unexpected revision"
                )
            if (
                self._state.get("phase") != "merge_pending"
                or self._state.get("local_head") != expected_old
                or self._state.get("remote_head") != expected_new
            ):
                raise
            if self._resolve_commit_runtime(repo, remote_ref) != expected_new:
                raise DevlegateError(
                    "fast-forward target changed before interrupted continuation"
                )
            # Only the product WAL coordinates authorize this bounded retry.
            result = merge_fast_forward(repo, expected_new, runner=self._git_runtime)
            if result.returncode == 0 and observe_safe_checkout() != expected_new:
                raise DevlegateError(
                    "fast-forward continuation did not reach the admitted target"
                )
            return result

    def _resolve_commit_runtime(self, repo: Path, revision: str) -> str | None:
        """Resolve one commit through the runtime Git interruption seam."""
        if revision.startswith(f"{self.remote_name}/"):
            revision = f"refs/remotes/{revision}"
        return resolve_commit(repo, revision, runner=self._git_runtime)

    def _branch_runtime(self, repo: Path) -> str | None:
        """Observe the branch through the runtime interruption seam."""
        return branch_name(repo, runner=self._git_runtime)

    def _status_runtime(self, repo: Path) -> str:
        """Observe porcelain status through the runtime interruption seam."""
        return working_tree_status(repo, runner=self._git_runtime)

    def _remote_exists_runtime(self, repo: Path, remote: str) -> bool:
        return remote_exists(repo, remote, runner=self._git_runtime)

    def _remote_exists_for_status(self) -> bool:
        """Keep status diagnostics fail-closed for unreadable Git config."""
        try:
            return remote_exists(self.repo, self.remote_name, runner=_git)
        except GitObservationError:
            return False

    def _ahead_behind_runtime(
        self, repo: Path, local: str, remote: str
    ) -> tuple[int, int]:
        return ahead_behind(repo, local, remote, runner=self._git_runtime)

    def _worktree_root_runtime(self, repo: Path) -> Path:
        return worktree_root(repo, runner=self._git_runtime)

    def _is_ancestor_runtime(self, repo: Path, ancestor: str, descendant: str) -> bool:
        """Check ancestry without collapsing Git errors into a negative answer."""
        try:
            return is_ancestor(repo, ancestor, descendant, runner=self._git_runtime)
        except GitAncestryError as error:
            raise WorkflowBlockedError(str(error)) from error

    def _stop_before_admission(self) -> bool:
        """Return whether a new mutable operation must not be committed."""
        with self._lifecycle_ingress, self._lifecycle_lock:
            return (self._stop_requested() or self._lifecycle_intent is not None
                    or bool(self._lifecycle_force_contenders))

    def _committed_workflow(self, head: str) -> WorkflowProjection:
        from . import workflow_index

        self._assert_repository_owner()
        if self._runtime_store.path.exists():
            connection = self._runtime_store._acquire(read_only=True)
            try:
                available = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'workflow_observation'"
                ).fetchone()
                if available:
                    graph = workflow_index.current_graph(
                        connection, self.control_worktree, self._workflow_paths(), head,
                    )
                    if graph is not None:
                        return WorkflowProjection(head, graph)
            finally:
                self._runtime_store._release(connection)
        raise WorkflowBlockedError(
            "current committed workflow observation is unavailable or stale"
        )

    def _ticket_store(
        self, *, head: str | None = None, require_clean: bool = False,
        working_fingerprint: str | None = None, current_facts: bool = False,
        operation_projection: (
            list[tuple[dict[str, str], WorkflowProjection]] | None
        ) = None,
    ) -> TicketStore:
        """Reuse the committed graph only when fresh working evidence agrees."""
        self._assert_repository_owner()
        paths = self._workflow_paths()
        product_workflow = [
            self.repo / configured_path
            for configured_path in paths.values()
        ]
        if any(path.exists() for path in product_workflow):
            raise WorkflowBlockedError(
                "configured managed workflow path exists in the product checkout; "
                "canonical workflow belongs only to the control plane; resolve "
                "the conflicting project path explicitly"
            )
        self._validate_control_worktree()
        for state, configured_path in paths.items():
            directory = self.control_worktree / configured_path
            if not directory.is_dir():
                raise WorkflowBlockedError(
                    f"managed workflow directory is unavailable: {directory} ({state})"
                )
        try:
            control = self.control_worktree
            if head is None:
                head = self._resolve_commit_runtime(control, "HEAD")
                if head is None:
                    raise WorkflowBlockedError("control HEAD could not be resolved")
            if current_facts:
                graph = self._committed_workflow(head).graph
            else:
                # Reuse an exact matching observation, but lifecycle and recovery
                # must still work when informational freshness is unknown.
                try:
                    graph = self._committed_workflow(head).graph
                except WorkflowBlockedError:
                    if (operation_projection and operation_projection[0][0] == paths
                            and operation_projection[0][1].control_head == head):
                        graph = operation_projection[0][1].graph
                    else:
                        projection = WorkflowProjectionCache(control, paths).observe(
                            head
                        )
                        if operation_projection is not None:
                            operation_projection[:] = [(dict(paths), projection)]
                        graph = projection.graph
            fingerprint = working_fingerprint
            if require_clean or fingerprint is None:
                fingerprint = working_workflow_fingerprint(control, paths)
            if require_clean:
                if self._status_runtime(control):
                    raise WorkflowBlockedError("control working tree is dirty")
            if fingerprint == graph.working_fingerprint:
                if graph.store is None:
                    raise WorkflowBlockedError(graph.diagnostics[0])
                store = graph.store
            else:
                # Diagnostics and recovery can deliberately observe a staged or
                # working transition. Never substitute a cached valid graph.
                store = load_ticket_store(control, paths)
                if require_clean and store != graph.store:
                    raise WorkflowBlockedError(
                        "working ticket graph differs from committed control"
                    )
                # A clean checkout can have Git newline conversion. If it was
                # freshly validated and is semantically identical, use the graph.
                if require_clean:
                    assert graph.store is not None
                    store = graph.store
            if require_clean:
                ref = f"refs/heads/{self.control_branch}"
                # Only an exact match can authorize this graph. There is no
                # absence path here, and the projection verified the object.
                current = (
                    self._git_runtime(
                        self.repo, "show-ref", "--verify", ref, check=False,
                    )
                    if self._branch_runtime(control) == self.control_branch else None
                )
                if (
                    current is None or current.returncode
                    or current.stdout.split() != [head, ref]
                ):
                    raise WorkflowBlockedError(
                        "canonical control changed during workflow observation"
                    )
            self._workflow_validation_succeeded = True
            return store
        except (TicketError, GitObservationError) as error:
            raise WorkflowBlockedError(str(error)) from error
        except FileNotFoundError as error:
            raise WorkflowBlockedError(
                "managed workflow changed while it was being observed"
            ) from error

    def _validate_control_worktree(self) -> None:
        if not self.control_worktree.is_dir():
            raise WorkflowBlockedError(
                "control worktree is missing; run 'devlegate control init' "
                f"to attach {self.control_branch}"
            )
        try:
            registered_paths = set(worktree_paths(self.repo, runner=self._git_runtime))
        except GitObservationError as error:
            raise WorkflowBlockedError(str(error)) from error
        if self.control_worktree.resolve() not in registered_paths:
            raise WorkflowBlockedError(
                "control path is not a registered Git worktree for this repository"
            )
        try:
            root = self._worktree_root_runtime(self.control_worktree)
        except GitObservationError as error:
            raise WorkflowBlockedError(str(error)) from error
        if root != self.control_worktree.resolve():
            raise WorkflowBlockedError(
                "control worktree does not resolve to its configured checkout"
            )
        try:
            branch = self._branch_runtime(self.control_worktree)
        except GitObservationError as error:
            raise WorkflowBlockedError(str(error)) from error
        if branch != self.control_branch:
            raise WorkflowBlockedError(
                f"control worktree is not on configured branch {self.control_branch}"
            )

    @staticmethod
    def _repository_root() -> Path:
        try:
            return repository_root()
        except RuntimeLocatorError as error:
            raise DevlegateError(str(error)) from error

    def _validate(self) -> None:
        if not self.read_only:
            if not self.poll_interval.isdecimal():
                raise DevlegateError("POLL_INTERVAL must be an integer")
            if not self.opencode_model:
                raise DevlegateError("OPENCODE_MODEL is required")
            if shutil.which(self.opencode_bin) is None:
                raise DevlegateError(
                    f"OpenCode executable not found: {self.opencode_bin}"
                )
        try:
            self.current_branch = self._branch_runtime(self.repo)
        except GitObservationError as error:
            raise DevlegateError(
                f"cannot observe control branch {self.control_branch!r}: {error}"
            ) from error
        if self.current_branch is None:
            if not self.read_only:
                raise DevlegateError("detached HEAD is not supported")
        self.remote_branch = self.remote_branch or self.current_branch or ""
        if not self.read_only and (
            self.current_branch is None or self.current_branch != self.remote_branch
        ):
            raise DevlegateError(
                f"current branch '{self.current_branch}' does not match "
                f"REMOTE_BRANCH '{self.remote_branch}'"
            )
        if not self.read_only and not self._remote_exists_runtime(
            self.repo, self.remote_name
        ):
            raise DevlegateError(f"git remote not found: {self.remote_name}")
        if not self.read_only:
            self._validate_state_access()

    def _validate_state_access(self) -> None:
        try:
            self._probe_state_access()
        except OSError as error:
            raise DevlegateError(
                f"state directory is not writable: {self.state_dir}: {error}"
            ) from error

    def _assert_product_checkout_unchanged(
        self, expected_branch: str | None, expected_head: str
    ) -> None:
        try:
            observed_branch = self._branch_runtime(self.repo)
            observed_head = self._resolve_commit_runtime(self.repo, "HEAD")
            status = self._status_runtime(self.repo)
        except GitObservationError as error:
            raise DevlegateError(
                "cannot verify product checkout after worker execution; "
                "execution isolation cannot be proven"
            ) from error
        if (
            observed_branch != expected_branch
            or observed_head != expected_head
            or bool(status)
        ):
            raise DevlegateError(
                "product checkout changed while worker execution was active; "
                "execution isolation cannot be proven"
            )

    def _control_remote_exists(self) -> bool:
        """Observe the control ref without conflating transport failure and absence."""
        try:
            return (
                remote_ref(
                    self.repo,
                    self.remote_name,
                    f"refs/heads/{self.control_branch}",
                    runner=self._git_runtime,
                )
                is not None
            )
        except GitObservationError as error:
            raise DevlegateError(
                f"cannot observe control branch {self.control_branch!r}: {error}"
            ) from error

    def control_init_result(self) -> dict[str, object]:
        """Attach an existing control branch or bootstrap a fresh control plane."""
        try:
            if self._control_remote_exists():
                return attach_existing_control(
                    repo=self.repo,
                    control_worktree=self.control_worktree,
                    control_branch=self.control_branch,
                    remote_name=self.remote_name,
                    workflow_paths=self._workflow_paths(),
                    runner=self._git_runtime,
                )
            return bootstrap_control(
                repo=self.repo,
                control_worktree=self.control_worktree,
                control_branch=self.control_branch,
                remote_name=self.remote_name,
                workflow_paths=self._workflow_paths(),
                runner=self._git_runtime,
            )
        except (
            ControlGitWorkflowError,
            GitObservationError,
            GitAncestryError,
        ) as error:
            raise DevlegateError(str(error)) from error

    def control_init(self) -> int:
        result = self.control_init_result()
        messages = {
            "already_attached": "control worktree already attached",
            "attached_existing_remote": "attached control worktree",
            "initialized_new_control_plane": "initialized control worktree",
        }
        print(f"{messages[result['result']]}: {result['control_worktree']}")
        return 0

    def _probe_state_access(self) -> None:
        self._runtime_store.probe()

    def _lock(self):
        lock_file = self._locator.lock_path
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        handle = lock_file.open("w")
        try:
            deadline = time.monotonic() + 0.25
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    # Only shared contention gets a bounded settling window.
                    # An exclusive owner refuses immediately. Never retain the
                    # shared classification lock across a retry or treat it as
                    # admission: only the successful exclusive flock admits.
                    fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
        except BlockingIOError as error:
            handle.close()
            raise DevlegateError(
                "another devlegate instance is already running for this checkout "
                f"(runtime lock: {lock_file})"
            ) from error
        except BaseException:
            handle.close()
            raise
        return handle

    def _mutation_owner_live(self) -> bool:
        """Observe the project lock without opening it for ownership."""
        if sys.platform != "linux":
            return False
        lock_file = self._locator.lock_path
        try:
            identity = lock_file.stat()
            with open("/proc/locks", encoding="ascii") as locks:
                entries = locks.read().splitlines()
        except OSError:
            return False
        for entry in entries:
            fields = entry.split()
            if len(fields) < 6 or fields[1] != "FLOCK":
                continue
            lock_device, separator, lock_inode = fields[5].rpartition(":")
            try:
                lock_major, lock_minor = (
                    int(part, 16) for part in lock_device.split(":", 1)
                )
            except ValueError:
                continue
            if (
                separator
                and (lock_major, lock_minor)
                == (os.major(identity.st_dev), os.minor(identity.st_dev))
                and lock_inode == str(identity.st_ino)
            ):
                return True
        return False

    def _load_state(self) -> dict[str, object]:
        try:
            observation = self._runtime_store.observe_operation()
            state = observation.state
        except RuntimeStoreError as error:
            raise DevlegateError(str(error)) from error
        if not isinstance(state, dict) or not isinstance(state.get("phase"), str):
            raise DevlegateError(f"invalid state file: {self._state_file}")
        self._validate_state_invariant(state)
        if state.get("execution_id") is not None and observation.admission is None:
            raise DevlegateError("bound execution has no durable admission")
        if (state.get("phase") in {"agent_pending", "agent_running"}
                and observation.cycle_closed):
            raise DevlegateError(
                "active execution belongs to a closed implementation cycle"
            )
        self._validate_admission_binding(state, observation.admission)
        return state

    _validate_state_invariant = staticmethod(validate_state_invariant)

    def _validate_admission_binding(
        self,
        state: dict[str, object],
        admission: ExecutionAdmission | AdmissionRequest | None,
        resource: ResourceBinding | None = None,
    ) -> None:
        if state.get("execution_id") is None:
            return
        if admission is None or state["execution_id"] != admission.execution_id:
            raise DevlegateError("bound execution has no matching durable admission")
        intent = (resource.intent if resource is not None
                  else self._resource_intent(state))
        if intent is None or any(
            intent.get(field) != expected for field, expected in (
                ("ticket_id", admission.ticket_id),
                ("execution_id", admission.execution_id),
                ("control", admission.admitted_control),
                ("ticket_blob", admission.admitted_spec_blob),
                ("base", admission.admitted_base),
                ("generation", state.get("execution_resource_generation")),
                ("path", state.get("execution_path")),
                ("ref", f"refs/heads/{state.get('execution_branch')}"),
            )
        ):
            raise DevlegateError("resource generation differs from immutable admission")

    def _resource_intent(self, state=None):
        """Detached relation projection; the coordinator retains only its exact key."""
        state = self._state if state is None else state
        generation = state.get("execution_resource_generation")
        if generation is None:
            return None
        try:
            subject = self._runtime_store.resource_for_execution(state["execution_id"])
        except RuntimeStoreError as error:
            raise DevlegateError(str(error)) from error
        if subject.authorization.generation != generation:
            raise DevlegateError("resource generation execution mismatch")
        manager = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, subject.authorization.ticket_id,
            runner=self._git_runtime, runtime_store=self._runtime_store,
        )
        return ResourceBinding.from_subject(manager, subject).intent

    def _bound_ticket_id(self, state: dict[str, object] | None = None) -> str | None:
        state = self._state if state is None else state
        execution_id = state.get("execution_id")
        if execution_id is None:
            return None
        return self._execution_admission(execution_id).ticket_id

    def _active_ticket_id(self, state: dict[str, object] | None = None) -> str | None:
        state = self._state if state is None else state
        return (self._bound_ticket_id(state)
                if state.get("phase") in {"agent_pending", "agent_running"} else None)

    def _execution_admission(
        self, execution_id: str | None = None,
    ) -> ExecutionAdmission:
        identity = (execution_id if execution_id is not None
                    else self._state.get("execution_id"))
        if not isinstance(identity, str) or not identity:
            raise DevlegateError("execution has no durable admission identity")
        try:
            return self._runtime_store.execution(identity)
        except RuntimeStoreError as error:
            raise DevlegateError(str(error)) from error

    def _admission_request(
        self, binding: ResourceBinding, *, preceding_execution: str | None = None,
    ) -> AdmissionRequest:
        """Use a proved continuation source for membership, never for chronology.

        The store links the previous latest row. Resource transfer and review
        sources retain their independent, potentially different identities.
        """
        intent = binding.intent
        cycle = (
            self._execution_admission(preceding_execution).cycle_id
            if preceding_execution is not None else (
                intent.get("cycle_id")
                if intent.get("cycle_id") != intent["execution_id"] else None
            )
        )
        return AdmissionRequest(
            execution_id=intent["execution_id"], ticket_id=binding.manager.ticket_id,
            admitted_control=intent["control"],
            admitted_spec_blob=intent["ticket_blob"],
            admitted_base=intent["base"], cycle_id=cycle,
        )

    def _admitted_ticket(self, execution_id: str | None = None) -> Ticket:
        """Read the original assignment, never its mutable workflow placement."""
        from . import workflow_index
        from .tickets import bind_ticket_content

        admission = self._execution_admission(execution_id)
        path = self.control_worktree / self.todo_path / f"{admission.ticket_id}.md"
        connection = self._runtime_store._acquire(read_only=True)
        try:
            content = workflow_index.specification(
                connection, admission.admitted_spec_blob,
            )
        finally:
            self._runtime_store._release(connection)
        if content is not None:
            return bind_ticket_content(path, "todo", content)
        return WorkflowProjectionCache(
            self.control_worktree, self._workflow_paths(),
        ).ticket_from_blob(admission.admitted_spec_blob, path, "todo")

    def _save_state(
        self,
        phase: str,
        *,
        clear_execution: bool = False,
        preserve_resume_required: bool = False,
        clear_pre_worker_generation: bool = False,
        admission: AdmissionRequest | None = None,
        resource: ResourceBinding | None = None,
        reserve_resource: ResourceBinding | None = None,
        close_cycles: tuple[str, ...] = (),
        cycle_discard: tuple[str, str, str] | None = None,
        release_resources: tuple[str, ...] = (),
        cancel_resources: tuple[str, ...] = (),
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        delivery_update: DeliveryUpdate | None = None,
        worker_return: tuple[WorkerAttempt, int, tuple[int, int]] | None = None,
        worker_interruption=None,
        worker_admission: WorkerAttempt | None = None,
        **fields: object,
    ) -> None:
        if getattr(self._state_write_active, "saving", False):
            raise DevlegateError("reentrant runtime state save")
        with self._state_write_lock, self._runtime_store.owner_session():
            if self._state_write_uncertain:
                raise DevlegateError(
                    "runtime state write outcome uncertain; restart required"
                )
            self._state_write_active.saving = True
            try:
                previous_failures = self._state.get("failed_executions")
                self._save_state_locked(
                    phase,
                    clear_execution=clear_execution,
                    preserve_resume_required=preserve_resume_required,
                    clear_pre_worker_generation=clear_pre_worker_generation,
                    admission=admission,
                    resource=resource,
                    reserve_resource=reserve_resource,
                    close_cycles=close_cycles,
                    cycle_discard=cycle_discard,
                    release_resources=release_resources,
                    cancel_resources=cancel_resources,
                    publications=publications,
                    dispositions=dispositions,
                    delivery_update=delivery_update,
                    worker_return=worker_return,
                    worker_interruption=worker_interruption,
                    worker_admission=worker_admission,
                    **fields,
                )
                if self._state.get("failed_executions") != previous_failures:
                    # The prior scheduler sample predates this failure change.
                    # Do not present its candidate list as a current discovery.
                    with self._snapshot_lock:
                        self._published_retry_candidates = None
                if "workspace_cleanup" in fields:
                    cleanup = self._state.get("workspace_cleanup")
                    with self._snapshot_lock:
                        self._published_workspace_cleanup = (
                            json.loads(json.dumps(cleanup))
                            if isinstance(cleanup, dict) else None
                        )
            finally:
                self._state_write_active.saving = False

    def _save_state_locked(
        self,
        phase: str,
        *,
        clear_execution: bool,
        preserve_resume_required: bool,
        clear_pre_worker_generation: bool,
        expected_store_revision: str | None = None,
        admission: AdmissionRequest | None = None,
        resource: ResourceBinding | None = None,
        reserve_resource: ResourceBinding | None = None,
        close_cycles: tuple[str, ...] = (),
        cycle_discard: tuple[str, str, str] | None = None,
        release_resources: tuple[str, ...] = (),
        cancel_resources: tuple[str, ...] = (),
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        delivery_update: DeliveryUpdate | None = None,
        worker_return: tuple[WorkerAttempt, int, tuple[int, int]] | None = None,
        worker_interruption=None,
        worker_admission: WorkerAttempt | None = None,
        **fields: object,
    ) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        state: dict[str, object] = {**self._state, "phase": phase, **fields}
        if phase == "idle":
            state.pop("worker_prompt_sha256", None)
            state.pop("worker_prompt_directive", None)
            state.pop("pending_execution_report", None)
            state.pop("execution_interruption_kind", None)
            state["worker_identity"] = None
        if clear_execution:
            fields_to_clear = (
                "execution_base_head",
                "execution_resource_generation",
                "execution_branch",
                "execution_path",
                "execution_id",
                "execution_start_head",
                "resume_required",
                "worker_prompt_sha256",
                "worker_prompt_directive",
            )
            for field in fields_to_clear:
                if field in fields or (
                    field == "resume_required" and preserve_resume_required
                ):
                    continue
                state.pop(field, None)
        if clear_pre_worker_generation:
            for field in (
                "execution_stage",
                "execution_start_head",
                "execution_interruption_kind",
                "resume_required",
            ):
                state.pop(field, None)
        # A completion prepared before the abort must not turn an accepted
        # forced interruption into a normal completion. Recovery after restart
        # can resolve the persisted interruption using its usual evidence.
        if self._lifecycle_force and self._state.get(
            "execution_interruption_kind"
        ) == "operator_abort":
            failures = state.get("failed_executions")
            failure = (
                failures.get(self._bound_ticket_id())
                if isinstance(failures, dict)
                else None
            )
            transferred = (
                phase == "idle"
                and isinstance(failure, dict)
                and failure.get("execution_id") == self._state.get("execution_id")
                and failure.get("interruption_kind") == "operator_abort"
                and (
                    self._state.get("manual_retry_required") is None
                    or failure.get("manual_retry_required") is True
                )
            )
            if not transferred and (
                state.get("execution_interruption_kind") != "operator_abort"
                or (
                    self._state.get("manual_retry_required") is not None
                    and state.get("manual_retry_required")
                    != self._state.get("manual_retry_required")
                )
            ):
                raise DevlegateError("forced lifecycle interruption requires recovery")
        self._validate_state_invariant(state)
        admitted = admission
        if admitted is None and state.get("execution_id") is not None:
            admitted = self._execution_admission(str(state["execution_id"]))
        self._validate_admission_binding(state, admitted, resource)
        if (phase in {"agent_pending", "agent_running"}
                and admission is None and admitted is not None):
            cycle = self._runtime_store.open_cycle(admitted.ticket_id)
            if cycle is None or cycle.cycle_id != admitted.cycle_id:
                raise DevlegateError("cannot reactivate a closed implementation cycle")
        try:
            if worker_return is not None or worker_admission is not None:
                if (admission is not None or reserve_resource is not None
                        or close_cycles or release_resources or cancel_resources
                        or publications or dispositions or delivery_update is not None):
                    raise RuntimeStoreError(
                        "worker boundary is a separate owner transaction",
                    )
                persisted, revision = self._runtime_store.observe()
                if persisted != self._state:
                    raise RuntimeStoreError(
                        "runtime state changed before worker boundary",
                    )
                if worker_admission is not None:
                    if worker_return is not None:
                        raise RuntimeStoreError(
                            "cannot admit and return a worker together",
                        )
                    self._runtime_store.admit_worker_attempt(
                        state, worker_admission, expected_revision=revision,
                    )
                else:
                    self._runtime_store.record_worker_return(
                        state, worker_return, expected_revision=revision,
                        interruption=worker_interruption,
                    )
            elif (admission is not None or reserve_resource is not None
                    or close_cycles or release_resources or cancel_resources
                    or publications or dispositions or delivery_update is not None):
                persisted, revision = self._runtime_store.observe()
                if persisted != self._state:
                    raise RuntimeStoreError(
                        "runtime state changed before operational transaction"
                    )
                if (expected_store_revision is not None
                        and revision != expected_store_revision):
                    raise RuntimeStoreError(
                        "runtime state generation changed before operational commit"
                    )
                if delivery_update is not None:
                    if (admission is not None or reserve_resource is not None
                            or close_cycles or release_resources or cancel_resources
                            or publications or dispositions):
                        raise RuntimeStoreError(
                            "delivery is a separate owner transaction"
                        )
                    state = self._runtime_store.advance_delivery(
                        state, delivery_update, expected_revision=revision,
                    )
                elif admission is not None:
                    if close_cycles or release_resources or cancel_resources:
                        raise RuntimeStoreError("admission cannot also settle a cycle")
                    if publications:
                        raise RuntimeStoreError(
                            "admission cannot also record a report publication"
                        )
                    self._runtime_store.admit(
                        state, admission, expected_revision=revision,
                        dispositions=dispositions,
                        resource=(resource.authorization()
                                   if resource and (admission.cycle_id is None
                                       or resource.intent.get("installation_attempt"))
                                   else None),
                    )
                elif reserve_resource is not None:
                    if (close_cycles or release_resources or cancel_resources
                            or publications or dispositions):
                        raise RuntimeStoreError("reservation cannot settle relations")
                    self._runtime_store.reserve_resource(
                        state, reserve_resource.authorization(reserved=True),
                        expected_revision=revision,
                    )
                else:
                    self._runtime_store.settle(
                        state, close_cycles, expected_revision=revision,
                        publications=publications, dispositions=dispositions,
                        release_resources=release_resources,
                        cancel_resources=cancel_resources,
                        cycle_discard=cycle_discard,
                    )
            elif expected_store_revision is None:
                self._runtime_store.replace(
                    state, publications=publications, dispositions=dispositions,
                )
            else:
                if publications or dispositions:
                    raise RuntimeStoreError(
                        "relation settlement requires the exact observed revision"
                    )
                self._runtime_store.replace(
                    state, expected_revision=expected_store_revision,
                )
        except RuntimeStoreError as error:
            self._state_write_uncertain = True
            raise DevlegateError(str(error)) from error
        except Exception:
            self._state_write_uncertain = True
            raise
        self._state = state

    def _observe_worktree(self, status: str) -> bool:
        if status:
            fingerprint = _status_fingerprint(status)
            if fingerprint == self._dirty_fingerprint:
                return False
            self._dirty_fingerprint = fingerprint
            summary = _status_summary(status)
            _log("working tree became dirty; automatic work suspended")
            for line in status.rstrip().splitlines():
                _log(f"  {line}")
            for name in (
                "tracked_modified",
                "staged",
                "untracked",
                "deleted",
                "renamed",
                "conflicted",
            ):
                _log(f"{name.replace('_', ' ')}: {summary[name]}")
            return True
        elif self._dirty_fingerprint is not None:
            self._dirty_fingerprint = None
            _log("working tree is clean again")
            return True
        return False

    def _log_sync_failure(
        self, local_head: str, remote_ref: str, stderr: str = ""
    ) -> None:
        try:
            observed_remote = self._resolve_commit_runtime(self.repo, remote_ref)
            remote_head = observed_remote or "<unknown>"
        except GitObservationError:
            remote_head = "<unknown>"
        try:
            merge_base_value = git_merge_base(
                self.repo, local_head, remote_head, runner=self._git_runtime
            )
            merge_base = merge_base_value or "<none>"
        except GitObservationError:
            merge_base = "<none>"
        try:
            ahead_count, behind_count = self._ahead_behind_runtime(
                self.repo, local_head, remote_head
            )
            ahead = str(ahead_count)
            behind = str(behind_count)
        except GitObservationError:
            ahead = behind = "unknown"
        if ahead != "unknown" and behind != "unknown":
            if ahead != "0" and behind != "0":
                classification = "histories have diverged"
            elif ahead != "0":
                classification = "local branch is ahead of remote"
            else:
                classification = "remote branch is ahead of local"
        else:
            classification = "fast-forward was rejected"
        _log("cannot fast-forward local checkout")
        _log(f"local HEAD: {local_head}")
        _log(f"remote HEAD: {remote_head}")
        _log(f"merge base: {merge_base}")
        _log(f"local ahead: {ahead}")
        _log(f"local behind: {behind}")
        _log(f"classification: {classification}")
        if stderr.strip():
            _log(f"git stderr: {stderr.strip()}")

    def _sync_control(self) -> tuple[str, str]:
        """Fetch and fast-forward the already initialized control checkout."""
        try:
            publication = self._state.get("abandonment_publication")
            if isinstance(publication, dict):
                transaction = publication.get("terminal") or publication.get("proposal")
                if transaction is not None:
                    self._publish_abandonment_transaction(transaction)
            result = sync_control(
                control_worktree=self.control_worktree,
                control_branch=self.control_branch,
                remote_name=self.remote_name,
                state=self._state,
                validate_worktree=self._validate_control_worktree,
                observe_worktree=self._git_observation,
                runner=self._git_runtime,
                resolve=self._resolve_commit_runtime,
                ancestor=self._is_ancestor_runtime,
                accepted_integration=self._observe_accepted_control_integration,
                log=_log,
            )
            self._observe_workflow_index(result[0])
            self._observe_review_dispositions(result[0])
            return result
        except (ControlGitWorkflowError, GitObservationError) as error:
            from . import workflow_index

            self._assert_repository_owner()
            with self._runtime_store._connection(read_only=False) as connection:
                workflow_index.initialize(connection)
                workflow_index.mark_unknown(connection)
            raise WorkflowBlockedError(str(error)) from error

    def _observe_workflow_index(self, head: str) -> None:
        """Publish facts for a control head already verified by the owner."""
        from . import workflow_index

        self._assert_repository_owner()
        with self._runtime_store._connection(read_only=False) as connection:
            workflow_index.initialize(connection)
            workflow_index.observe(
                connection, self.control_worktree, self._workflow_paths(), head,
                assemble_graph=False,
            )

    def _mark_workflow_index_unknown(self) -> None:
        from . import workflow_index

        self._assert_repository_owner()
        with self._runtime_store._connection(read_only=False) as connection:
            workflow_index.initialize(connection)
            workflow_index.mark_unknown(connection)

    def _observe_published_workflow_index(self, head: str) -> None:
        """Refresh diagnostics after settlement without changing effect authority.

        The lifecycle marks the prior sample unknown before doing any Git work.
        A failed derived observation must not turn an already published effect
        into a failed publication or prevent its existing settlement path.
        """
        try:
            self._observe_workflow_index(head)
        except (
            GitObservationError, RuntimeStoreError, sqlite3.Error, OSError,
        ) as error:
            _log(f"published workflow observation unavailable: {error}")

    def run_iteration(self, intent: IterationIntent | None = None) -> int:
        """Execute exactly one scheduler iteration under host authority."""
        if self.read_only:
            raise DevlegateError("read-only engine cannot run an owner iteration")
        with self._runtime_store.owner_session():
            return self._run_iteration(intent)

    def _run_worker(self, *args, **kwargs):
        with self._runtime_store.suspend_owner_session():
            return self._workers.run(*args, **kwargs)

    def _run_iteration(self, intent: IterationIntent | None) -> int:
        from devlegate.ticket_reset import active as reset_active
        from devlegate.ticket_reset import advance as advance_ticket_reset

        if reset_active(self):
            try:
                advance_ticket_reset(self)
            except (ValueError, RuntimeError, OSError, subprocess.SubprocessError,
                    ExecutionWorkspaceError, WorkerSupervisionError) as error:
                raise WorkflowBlockedError(f"ticket reset blocked: {error}") from error
            return 0
        intent = intent or IterationIntent()
        authorization = (
            ExecutionAuthorization(
                intent.retry_ticket_id,
                "forced_retry" if intent.force_retry else "explicit_retry",
            )
            if intent.retry_ticket_id is not None
            else None
        )
        self._owned_execution_id = None
        try:
            with ExitStack() as resources:
                return self._run_iteration_body(authorization, resources)
        except ExecutionWorkspaceError as error:
            raise WorkflowBlockedError(str(error)) from error
        finally:
            self._owned_execution_id = None

    def _run_iteration_body(
        self, authorization: ExecutionAuthorization | None, resources: ExitStack,
    ) -> int:
        from devlegate.ticket_reset import (
            ResetStop,
            bind_fresh,
            cancelling,
            log_blocked,
            log_progress,
            owns_fresh,
            poll_worker,
            queued_for_worker,
        )

        self._publish_service_snapshot(lifecycle="processing")
        reset = self._state.get("ticket_reset")
        queued_reset = reset if isinstance(reset, dict) and reset["status"] == (
            "queued"
        ) else None
        if queued_reset is not None and queued_reset["fresh_execution_id"] is not None:
            if not owns_fresh(
                self._state, queued_reset, self._bound_ticket_id(),
                self._state.get("execution_id"),
            ) or self._state["phase"] not in {"agent_pending", "agent_running"}:
                raise WorkflowBlockedError(
                    "queued reset fresh execution or generation no longer matches"
                )
        persisted_force = self._state.get("force_retry_authorization")
        if (
            authorization is None
            and isinstance(persisted_force, dict)
            and persisted_force.get("status") == "admitted"
            and isinstance(persisted_force.get("ticket_id"), str)
        ):
            authorization = ExecutionAuthorization(
                persisted_force["ticket_id"], "forced_retry"
            )
        if self._stop_requested() and self._state.get("phase") != "merge_pending":
            return 0
        self._recover_no_start()
        if self._state.get("phase") == "idle":
            settled_candidates = False
            held_tickets = tuple(self._discard_operation_tickets())
            for execution, kind, authority in (
                self._runtime_store.pending_discard_candidates(held_tickets=held_tickets)
            ):
                try:
                    settled = self._retire_discard_candidates(
                        execution, kind=kind, authority=authority,
                    )
                    settled_candidates |= settled
                    if settled and kind == "abandonment":
                        self._finish_abandonment(
                            target_id=self._execution_admission(execution).ticket_id,
                            retry=True,
                        )
                except (RuntimeStoreError, WorkflowBlockedError,
                        GitObservationError) as error:
                    _log(f"{kind.upper()} candidate cleanup retained: {error}")
            if settled_candidates:
                return 0
        self._workflow_validation_succeeded = False
        if self._state.get("phase") == "agent_pending":
            pending_intent = self._resource_intent()
            if (
                not isinstance(pending_intent, dict)
                or pending_intent.get("execution_id")
                != self._state.get("execution_id")
                or not isinstance(pending_intent.get("generation"), str)
                or not pending_intent["generation"]
            ):
                raise WorkspacePreparationBlockedError(
                    "agent_pending execution has no current generation authority"
                )
        branch = self._branch_runtime(self.repo)
        if branch is None:
            raise WorkflowBlockedError(
                f"current checkout is detached; expected branch '{self.current_branch}'"
            )
        actual_branch = branch
        if actual_branch != self.current_branch:
            raise WorkflowBlockedError(
                f"current checkout branch '{actual_branch}' does not match "
                f"expected branch '{self.current_branch}'"
            )
        if (
            self._state.get("phase") == "idle"
            and self._state.get("delivery") is not None
        ):
            # This pending operation is already durable owner progress. Reporting
            # it needs no working-workflow reconstruction or fresh Git proof.
            ticket_id = self._state["delivery"]["ticket_id"]
            reason = f"accepted integration recovery in progress: {ticket_id}"
            with self._snapshot_lock:
                self._published_plan = ExecutionPlan("none", reason)
            _log(f"no worker scheduled: {reason}")
            return self._recover_accepted_integration()
        reconciliation = self._state.get("reconciliation") or {}
        if (
            self._state.get("phase") == "idle"
            and reconciliation.get("status") == "pending"
        ):
            try:
                if queued_reset is not None:
                    raise DevlegateError("ticket reset takes priority over transfer")
                return advance_pending(self)
            except (DevlegateError, ExecutionWorkspaceError, EvidenceError,
                    GitObservationError, GitAncestryError, OSError,
                    subprocess.CalledProcessError) as error:
                raise WorkspacePreparationBlockedError(str(error)) from error
        if (
            self._state.get("phase") == "agent_pending"
            and isinstance(reconciliation, dict)
            and reconciliation.get("automatic") is True
            and reconciliation.get("resumed_execution_id")
            == self._state.get("execution_id")
            and not self._runtime_store.worker_started(
                str(self._state.get("execution_id")),
            )
        ):
            try:
                if retain_stale_install(self, reconciliation):
                    return 0
            except (DevlegateError, ExecutionWorkspaceError, EvidenceError,
                    GitObservationError, GitAncestryError, OSError,
                    subprocess.CalledProcessError) as error:
                raise WorkspacePreparationBlockedError(str(error)) from error
        if (
            self._state.get("phase") == "idle"
            and isinstance(reconciliation, dict)
            and reconciliation.get("status") == "resolving"
        ):
            try:
                return self._continue_retained_checkpoint()
            except (DevlegateError, ExecutionWorkspaceError, EvidenceError,
                    GitObservationError, GitAncestryError, OSError) as error:
                raise WorkspacePreparationBlockedError(str(error)) from error
        if self._state.get("phase") == "idle":
            self._reconcile_workspace_backlog()
        rework = self._state.get("rework_provenance")
        intent = self._resource_intent() or {}
        if (self._state.get("phase") == "agent_pending" and isinstance(rework, dict)
                and not intent.get("transfer_origin") and queued_reset is None
                and not self._runtime_store.worker_started(
                    str(self._state.get("execution_id")),
                )):
            from devlegate.reviewed_continuation import advance_stale, applies

            binding = self._execution_generation_binding()
            if applies(self, binding, rework):
                try:
                    product = self._observe_product_generation(intent["base"])
                    if not product["stable"]:
                        advance_stale(self, binding, rework, product)
                        return 0
                except (DevlegateError, ExecutionWorkspaceError, EvidenceError,
                        GitObservationError, GitAncestryError, OSError,
                        subprocess.CalledProcessError) as error:
                    raise WorkspacePreparationBlockedError(str(error)) from error
        if (self._state.get("phase") == "agent_pending" and isinstance(rework, dict)
                and intent.get("installation_attempt") and queued_reset is None
                and not self._runtime_store.worker_started(
                    str(self._state.get("execution_id")),
                )):
            try:
                product = self._observe_product_generation(rework["admitted_base_head"])
                if not product["stable"]:
                    transfer = ReworkTransfer(
                        self, self._execution_generation_binding(), rework,
                    )
                    transfer.advance_stale(rework, product)
                    return 0
            except (DevlegateError, ExecutionWorkspaceError, EvidenceError,
                    GitObservationError, GitAncestryError, OSError,
                    subprocess.CalledProcessError) as error:
                raise WorkspacePreparationBlockedError(str(error)) from error
        if self._state.get("phase") == "agent_running":
            if self._stop_requested():
                return 0
            self._recover_known_worker_return()
            if self._state.get("phase") == "agent_pending":
                return 0
            if classify_stage(self._state.get("execution_stage")) == (
                "checkpoint-publication"
            ):
                self._recover_checkpoint_publication()
                report = self._recover_lifecycle_report()
                return self._complete_execution_lifecycle(report)
            if (
                self._state.get("execution_stage") == "lifecycle"
                and self._state.get("worker_identity") is None
            ):
                dropped_ticket = self._bound_ticket_id()
                dropped_execution = self._state.get("execution_id")
                if (
                    isinstance(dropped_ticket, str)
                    and isinstance(dropped_execution, str)
                    and self._read_drop_disposition(dropped_ticket, dropped_execution)
                    is not None
                ):
                    recovery_key = f"{dropped_ticket}:{dropped_execution}"
                    if self._automatic_drop_recovery_execution != recovery_key:
                        _log(
                            f"recovering dropped execution {dropped_ticket} "
                            f"({dropped_execution[:12]})"
                        )
                        self._automatic_drop_recovery_execution = recovery_key
                    self._drop_owned(dropped_ticket, dropped_execution)
                    _log(
                        f"dropped execution cleanup complete: {dropped_ticket} "
                        f"({dropped_execution[:12]})"
                    )
                    self._automatic_drop_recovery_execution = None
                    return 0
                report = self._recover_lifecycle_report()
                return self._complete_execution_lifecycle(report)
            automatic_ticket = self._reconcile_stranded_execution()
            if automatic_ticket is None or self._stop_requested():
                return 0
            manual_retry = self._state.get("manual_retry_required")
            if isinstance(manual_retry, dict) and (
                manual_retry.get("ticket_id") == automatic_ticket
                and manual_retry.get("execution_id")
                == self._state.get("interrupted_execution_id")
            ):
                return 0
            if authorization is not None:
                raise DevlegateError(
                    "explicit retry cannot also authorize automatic resume"
                )
            authorization = ExecutionAuthorization(automatic_ticket, "automatic_resume")
        status = self._status_runtime(self.repo)
        dirty_changed = self._observe_worktree(status)
        if status:
            if dirty_changed:
                _log("working tree is dirty; refusing to pull or start the agent")
            return 1
        initial_phase = self._state.get("phase")
        # Observation may finish, but stop before a new synchronization admission.
        if self._stop_before_admission() and initial_phase != "merge_pending":
            return 0
        control_head, control_remote_head = self._sync_control()
        if self._stop_before_admission() and initial_phase != "merge_pending":
            return 0
        local_head = self._resolve_commit_runtime(self.repo, "HEAD")
        if local_head is None:
            raise WorkflowBlockedError("local HEAD could not be resolved")
        remote_ref = f"{self.remote_name}/{self.remote_branch}"
        state_phase = self._state.get("phase")
        pending_sync = state_phase in {"agent_pending", "merge_pending"}
        pending_agent_execution = state_phase == "agent_pending"
        had_remote_change = False
        local_ahead = False
        fetch = fetch_ref(
            self.repo,
            self.remote_name,
            self.remote_branch,
            prune=True,
            runner=self._git_runtime,
        )
        if fetch.returncode:
            _log(f"fetch failed: {fetch.stderr.strip() or 'unknown git error'}")
            return 1
        else:
            remote_head = self._resolve_commit_runtime(self.repo, remote_ref)
            if remote_head is None:
                _log(
                    f"remote branch not found: {remote_ref}; "
                    "git could not resolve the configured remote branch"
                )
                return 1
            persisted_head = str(self._state.get("remote_head", ""))
            rework = self._state.get("rework_provenance")
            if (
                pending_agent_execution and isinstance(rework, dict)
                and not (self._resource_intent() or {}).get(
                    "predecessor_execution"
                )
                and (remote_head != rework.get("admitted_base_head")
                     or local_head != rework.get("admitted_base_head"))
            ):
                raise WorkspacePreparationBlockedError(
                    "stale REWORK target; source and candidate retained"
                )
            if pending_sync:
                persisted_local_head = str(self._state.get("local_head", ""))
                target_head = persisted_head
                if state_phase == "merge_pending":
                    if local_head not in {persisted_local_head, target_head}:
                        raise DevlegateError(
                            "persisted merge revision does not match the local HEAD"
                        )
                elif local_head != persisted_local_head:
                    persisted_local_is_ancestor = self._is_ancestor_runtime(
                        self.repo, persisted_local_head, local_head
                    )
                    current_local_is_ancestor = self._is_ancestor_runtime(
                        self.repo, local_head, persisted_local_head
                    )
                    if current_local_is_ancestor:
                        raise DevlegateError(
                            "current local HEAD is behind the persisted execution "
                            "HEAD; refusing rollback "
                            f"(persisted {persisted_local_head[:12]}, "
                            f"current {local_head[:12]}, remote {target_head[:12]})"
                        )
                    if not persisted_local_is_ancestor:
                        raise DevlegateError(
                            "current local HEAD diverged from the persisted execution "
                            f"history (persisted {persisted_local_head[:12]}, "
                            f"current {local_head[:12]}, remote {target_head[:12]})"
                        )

                target_is_current = target_head == remote_head
                target_is_ancestor = self._is_ancestor_runtime(
                    self.repo, target_head, remote_head
                )
                if not target_is_current and not target_is_ancestor:
                    raise DevlegateError(
                        "new remote revision is not a descendant of the pending "
                        "revision"
                    )
                if target_is_ancestor:
                    target_head = remote_head
                    if target_head != persisted_head:
                        had_remote_change = True
                        _log(
                            f"superseding pending revision {persisted_head[:12]} "
                            f"with descendant {target_head[:12]}"
                        )
                local_ahead_pending = state_phase == "agent_pending" and (
                    local_head != target_head
                )
                preserve_local_ahead = False
                if local_ahead_pending:
                    local_is_ancestor = self._is_ancestor_runtime(
                        self.repo, local_head, target_head
                    )
                    remote_is_ancestor = self._is_ancestor_runtime(
                        self.repo, target_head, local_head
                    )
                    if not local_is_ancestor and not remote_is_ancestor:
                        self._log_sync_failure(local_head, remote_ref)
                        return 1
                    if remote_is_ancestor:
                        preserve_local_ahead = True
                        changed_paths = str(self._state.get("changed_paths", ""))
                        _log(
                            "resuming local-ahead pending execution; preserving "
                            f"local HEAD {local_head[:12]}"
                        )
                if local_head != target_head and not preserve_local_ahead:
                    changed_paths = git_changed_paths(
                        self.repo, local_head, target_head, runner=self._git_runtime
                    )
                    if (
                        self._stop_before_admission()
                        and initial_phase != "merge_pending"
                    ):
                        return 0
                    # A durable merge_pending record commits this drain region.
                    self._save_state(
                        "merge_pending",
                        local_head=local_head,
                        remote_head=target_head,
                        changed_paths=changed_paths,
                        control_head=control_head,
                    )
                    merge = self._merge_fast_forward_runtime(
                        self.repo, remote_ref, local_head, target_head
                    )
                    if merge.returncode:
                        self._log_sync_failure(local_head, remote_ref, merge.stderr)
                        return 1
                    local_head = self._resolve_commit_runtime(self.repo, "HEAD")
                    if local_head is None:
                        raise WorkflowBlockedError("product HEAD could not be resolved")
                    if local_head != target_head:
                        raise DevlegateError(
                            "fast-forward completed without reaching the target "
                            "revision"
                        )
                    _log(f"updated {self.current_branch} to {target_head[:12]}")
                else:
                    changed_paths = str(self._state.get("changed_paths", ""))
                remote_head = target_head
                synchronized_phase = (
                    "agent_pending" if pending_agent_execution else "idle"
                )
                synchronized_fields = {
                    "local_head": local_head,
                    "remote_head": target_head,
                    "changed_paths": changed_paths,
                    "control_head": control_head,
                }
                self._save_state(
                    synchronized_phase,
                    **synchronized_fields,
                )
                if state_phase == "merge_pending":
                    _log("resumed after completed merge")
            elif local_head == remote_head:
                changed_paths = ""
            elif self._is_ancestor_runtime(self.repo, local_head, remote_head):
                had_remote_change = True
                changed_paths = git_changed_paths(
                    self.repo, local_head, remote_head, runner=self._git_runtime
                )
                if self._stop_before_admission():
                    return 0
                self._save_state(
                    "merge_pending",
                    local_head=local_head,
                    remote_head=remote_head,
                    changed_paths=changed_paths,
                    control_head=control_head,
                )
                merge = self._merge_fast_forward_runtime(
                    self.repo, remote_ref, local_head, remote_head
                )
                if merge.returncode:
                    self._log_sync_failure(local_head, remote_ref, merge.stderr)
                    return 1
                actual_head = self._resolve_commit_runtime(self.repo, "HEAD")
                if actual_head is None:
                    raise WorkflowBlockedError("product HEAD could not be resolved")
                if actual_head != remote_head:
                    raise DevlegateError(
                        "fast-forward completed without reaching the remote revision"
                    )
                _log(
                    f"updated {self.current_branch} from {local_head[:12]} "
                    f"to {remote_head[:12]}"
                )
                local_head = actual_head
                self._save_state(
                    "idle",
                    local_head=local_head,
                    remote_head=remote_head,
                    changed_paths=changed_paths,
                )
            elif self._is_ancestor_runtime(self.repo, remote_head, local_head):
                local_ahead = True
                changed_paths = git_changed_paths(
                    self.repo, remote_head, local_head, runner=self._git_runtime
                )
                _log(
                    f"local branch is ahead of {self.remote_name}/"
                    f"{self.remote_branch}; preserving local HEAD {local_head[:12]}"
                )
            else:
                had_remote_change = True
                self._log_sync_failure(local_head, remote_ref)
                return 1
        if self._stop_before_admission():
            return 0
        ticket_store = self._ticket_store(
            head=control_head, require_clean=True, current_facts=True,
        )
        publication = self._state.get("abandonment_publication")
        if isinstance(publication, dict) and publication.get("terminal") is not None:
            self._finish_abandonment()
            return 0
        retirements = self._state.get("abandonment_retirements") or {}
        for target_id, record in retirements.items():
            status = record["cleanup"]["status"]
            if status == "retained":
                # Local worktrees/pins can outlive the terminal decision even
                # without a candidate, or after its absence was already settled.
                # Replay that independent obligation when its actual consumers
                # finish; a new remote deletion is not the wakeup authority.
                if self._discard_has_operation_consumer(target_id):
                    continue
                execution = record["cycle_execution_id"]
                if execution is not None and any(
                    not self._runtime_store.candidate(creator).absent
                    and not self._runtime_store.candidate_consumers_settled(creator)
                    for creator in self._runtime_store.cycle_candidates(execution)
                ):
                    continue
            if status in {"pending", "retained"}:
                self._finish_abandonment(target_id=target_id)
                return 0
        self._observe_abandonment_admission(ticket_store, control_head, local_head)
        if self._state.get("abandonment_admission") is not None:
            self._run_abandonment_analysis(ticket_store)
            self._advance_abandonment()
            return 0
        try:
            load_project_context(self.repo)
        except ProjectContextError as error:
            raise WorkflowBlockedError(str(error)) from error
        self._discard_ineligible_zero_delta_retry(ticket_store, control_head)
        if queued_reset is not None and queued_reset["fresh_execution_id"] is None:
            reopening = self._ticket_reopening(control_head, queued_reset["ticket_id"])
            if reopening and not reopening.includes(
                self.control_worktree, queued_reset["transaction"]["commit"],
                runner=self._git_runtime,
            ):
                # Queued without a binding: retirement and publication have
                # finished; only the superseded launch authorization remains.
                self._save_state("idle", ticket_reset=None)
                queued_reset = None
        bound_execution = pending_agent_execution
        execution_plan = self._make_execution_plan(
            self._state,
            ticket_store,
            False,
            observation={
                "code": GitObservation(
                    self.current_branch,
                    False,
                    local_head,
                    remote_ref,
                    remote_head,
                    True,
                    _status_fingerprint(""),
                ),
                "control": GitObservation(
                    self.control_branch,
                    False,
                    control_head,
                    f"{self.remote_name}/{self.control_branch}",
                    control_remote_head,
                    True,
                    _status_fingerprint(""),
                ),
            },
            include_preparation_refusals=True,
        )
        with self._snapshot_lock:
            display_plan = self._owner_display_plan(execution_plan)
            self._published_plan = display_plan
        # Retry discovery is display-only.  Reuse the scheduler's already
        # verified observations; admission still obtains its own guarded proof.
        try:
            failures, selected_failure = self._status_failures(
                self._state,
                {"code": execution_plan.code, "control": execution_plan.control},
                ticket_store,
                execution_plan,
            )
        except (DevlegateError, OSError):
            candidates = None
        else:
            if selected_failure is not None:
                reason = selected_failure.nonretryable_reason
                with self._snapshot_lock:
                    self._published_plan = self._owner_display_plan(
                        dataclasses.replace(
                            execution_plan, action="none",
                            reason=("failed execution requires explicit retry"
                                    if reason is None else
                                    f"failed execution blocks admission: {reason}"),
                        )
                    )
            candidates = tuple(
                {"id": failure.ticket_id, "title": failure.title,
                 "reason": failure.reason, "kind": "failed",
                 **self._failed_retry_binding(failure.ticket_id)}
                for failure in failures if failure.retryable
            )
            held = self._runtime_store.no_start_eligibility(self._state)
            if (execution_plan.reason == NO_START_HOLD
                    or held.session_id is not None and held.reason is not None
                    and held.reason == execution_plan.reason):
                candidates += ({"id": execution_plan.ticket_id,
                                 "title": execution_plan.ticket_title,
                                 "reason": execution_plan.reason,
                                 "kind": ("provider-continuation" if held.session_id
                                          else "no-start"),
                                 **self._retry_binding(execution_plan.ticket_id)},)
        with self._snapshot_lock:
            self._published_retry_candidates = candidates
        self._publish_service_snapshot(
            lifecycle="blocked" if display_plan.action == "blocked" else "processing",
            product=execution_plan.code,
            control=execution_plan.control,
            blocked_reason=(
                display_plan.reason if display_plan.action == "blocked" else None
            ),
        )
        # A hosted idle pass has no worker/action to present before returning.
        # Its loop-tail collection follows the durable idle save below and is
        # the required independent discovery boundary. Do not collect twice,
        # or reuse this pre-save sample as though it described the saved state.
        if not (
            self._scheduler_active
            and state_phase == "idle"
            and execution_plan.action == "none"
            and not bound_execution
            and self._state.get("delivery") is None
        ):
            self._refresh_published_status()
        automatic_authorization = self._automatic_zero_delta_authorization(
            ticket_store, execution_plan, local_head, remote_head
        )
        if automatic_authorization is not None:
            authorization = automatic_authorization
        if self._stop_before_admission():
            return 0
        if authorization is not None:
            authorized_ticket_id = authorization.ticket_id
            if execution_plan.action != "run-worker" or execution_plan.bound:
                raise DevlegateError(execution_plan.reason)
            retry_ticket = ticket_store.by_id.get(authorized_ticket_id)
            if (
                retry_ticket is None
                or retry_ticket.state != "todo"
                or retry_ticket not in ticket_store.runnable
            ):
                raise DevlegateError(
                    f"ticket {authorized_ticket_id} is no longer eligible for retry"
                )
            execution_plan = ExecutionPlan(
                "run-worker",
                (
                    "automatic resume of safely interrupted execution"
                    if authorization.is_automatic_resume
                    else (
                        "automatic retry after zero-delta product drift"
                        if authorization.is_zero_delta_retry
                        else "explicit retry of current failed execution"
                    )
                ),
                retry_ticket.id,
                retry_ticket.title,
                retry_ticket.state,
                False,
                execution_plan.code,
                execution_plan.control,
            )
            with self._snapshot_lock:
                self._published_plan = self._owner_display_plan(execution_plan)
        if execution_plan.action == "blocked":
            if pending_agent_execution and self._runtime_store.no_start_eligibility(
                self._state,
            ).reason == execution_plan.reason:
                raise WorkspacePreparationBlockedError(execution_plan.reason)
            if pending_agent_execution and execution_plan.reason.startswith(
                (
                    "control revision changed",
                    "control history diverged",
                    "control descendant",
                )
            ):
                raise WorkspacePreparationBlockedError(execution_plan.reason)
            raise DevlegateError(execution_plan.reason)
        if execution_plan.action == "integrate":
            assert execution_plan.ticket_id is not None
            assert execution_plan.control is not None
            accepted = self._accepted_execution_report(execution_plan.ticket_id)
            checkpoint = accepted.workspace_head
            if checkpoint is None:
                raise WorkflowBlockedError(
                    "accepted execution has no published checkpoint"
                )
            self._save_state("idle", delivery_update=DeliveryUpdate(
                accepted.execution_id,
                accepted_control=execution_plan.control.local_head,
            ))
            try:
                control_head, todo_fingerprint = self._integrate_accepted(
                    execution_plan.ticket_id,
                    execution_plan.code,
                    execution_plan.control,
                )
            except (DevlegateError, OSError, ExecutionReportError) as error:
                raise DevlegateError(f"accepted integration failed: {error}") from error
            self._save_state(
                "idle",
                handled_remote_head=remote_head,
                handled_control_head=control_head,
                handled_todo_fingerprint=todo_fingerprint,
            )
            self._finish_integrated_workspace_cleanup()
            with self._snapshot_lock:
                self._published_plan = None
            self._publish_service_snapshot(lifecycle="ready", worker_running=False)
            self._refresh_published_status()
            _log(f"accepted ticket {execution_plan.ticket_id} integrated")
            return 0
        if execution_plan.action == "none":
            selected_ticket = None
        else:
            assert execution_plan.ticket_id is not None
            selected_ticket = ticket_store.by_id[execution_plan.ticket_id]
            if bound_execution:
                selected_ticket = self._admitted_ticket()
        execution_id: str | None = None
        resume_required = False
        if state_phase in {"idle", "agent_pending", "merge_pending"}:
            todo_fingerprint, todo_count = _todo_fingerprint(
                self.control_worktree, self.todo_path
            )
            generation_is_same = (
                str(self._state.get("handled_remote_head", "")) == remote_head
                and str(self._state.get("handled_control_head", "")) == control_head
                and str(self._state.get("handled_todo_fingerprint", ""))
                == todo_fingerprint
            )
            if selected_ticket is None and not pending_agent_execution:
                self._save_state(
                    "idle",
                    handled_remote_head=remote_head,
                    handled_control_head=control_head,
                    handled_todo_fingerprint=todo_fingerprint,
                )
                dependency_blocked = self._dependency_blocked_tickets(ticket_store)
                if (
                    todo_count
                    and ticket_store.tickets
                    and (
                        execution_plan.reason != "no runnable tickets"
                        or dependency_blocked
                    )
                ):
                    if execution_plan.reason != "no runnable tickets":
                        _log(
                            "todo tickets are currently blocked by "
                            f"{execution_plan.reason}"
                        )
                    else:
                        _log(
                            "todo tickets are currently blocked by unfinished "
                            "dependencies"
                        )
                elif local_ahead:
                    _log(
                        "local branch is ahead; no actionable ticket files in "
                        f"{self.todo_path}"
                    )
                elif not had_remote_change:
                    _log("no remote changes")
                else:
                    _log(f"no actionable ticket files in {self.todo_path}")
                return 0
            failed = self._state.get("failed_executions", {})
            reopening = self._ticket_reopening(control_head, selected_ticket.id)
            if reopening is not None and authorization is not None and (
                authorization.is_forced_retry and isinstance(persisted_force, dict)
                and not reopening.includes(
                    self.control_worktree, persisted_force["control_head"],
                    runner=self._git_runtime,
                )
            ):
                raise WorkflowBlockedError(
                    "pending forced retry predates the reopening"
                )
            if reopening is not None and not pending_agent_execution:
                self._prepare_reopened_ticket(
                    selected_ticket.id, control_head, reopening,
                )
                failed = self._state.get("failed_executions", {})
            failed_for_ticket = (
                failed.get(selected_ticket.id) if isinstance(failed, dict) else None
            )
            transition_predecessor = None
            if authorization is None and isinstance(failed_for_ticket, dict):
                observations = self._status_git_observation()
                if self._failure_superseded(
                    selected_ticket.id, failed_for_ticket, self._state,
                    observations["control"], observations["code"],
                ):
                    transition_predecessor = failed_for_ticket.get("execution_id")
                    failed_for_ticket = None
            manual_retry = self._state.get("manual_retry_required")
            if isinstance(manual_retry, dict) and (
                manual_retry.get("ticket_id") != selected_ticket.id
                or not isinstance(failed_for_ticket, dict)
                or failed_for_ticket.get("execution_id")
                != manual_retry.get("execution_id")
                or failed_for_ticket.get("generation") != manual_retry.get("generation")
            ):
                self._save_state("idle", manual_retry_required=None)
                manual_retry = None
            resume_required = (
                isinstance(self._state.get("resume_required"), dict)
                and self._state["resume_required"].get("status") == "required"
                and self._state["resume_required"].get("ticket_id")
                == selected_ticket.id
            )
            interrupted_failure = (
                isinstance(failed_for_ticket, dict)
                and failed_for_ticket.get("interrupted") is True
            )
            if (
                authorization is None
                and execution_plan.action == "run-worker"
                and not execution_plan.bound
                and interrupted_failure
            ):
                if (
                    failed_for_ticket.get("interruption_kind")
                    in {
                        "operator_abort", "service_shutdown", "process_loss",
                        "worker_stalled",
                    }
                    and generation_is_same
                    and manual_retry is None
                ):
                    authorization = ExecutionAuthorization(
                        selected_ticket.id, "automatic_resume"
                    )
                else:
                    if isinstance(manual_retry, dict):
                        reason = "stop --force was admitted"
                    elif not generation_is_same:
                        reason = "the interrupted execution is stale"
                    else:
                        reason = (
                            "the interruption kind is not eligible for automatic "
                            "recovery"
                        )
                    _log(
                        f"interrupted execution for {selected_ticket.id} requires "
                        f"explicit retry because {reason}"
                    )
                    return 0
            if authorization is not None:
                authorized_ticket_id = authorization.ticket_id
                if not (
                    authorization.is_zero_delta_retry or authorization.is_forced_retry
                ):
                    if not isinstance(failed_for_ticket, dict) or any(
                        failed_for_ticket.get(field) != expected
                        for field, expected in (
                            ("product_head", local_head),
                            ("remote_head", remote_head),
                            ("control_head", control_head),
                            ("todo_fingerprint", todo_fingerprint),
                        )
                    ):
                        raise DevlegateError(
                            f"ticket {authorized_ticket_id} failed execution is stale; "
                            "current project state must be reviewed before retry"
                        )
                    if authorization.is_automatic_resume and (
                        failed_for_ticket.get("interrupted") is not True
                        or failed_for_ticket.get("interruption_kind")
                        not in {
                            "operator_abort", "service_shutdown", "process_loss",
                            "worker_stalled",
                        }
                    ):
                        raise DevlegateError(
                            "automatic resume requires a safely interrupted execution"
                        )
            if (
                authorization is None
                and not pending_agent_execution
                and isinstance(failed_for_ticket, dict)
                and failed_for_ticket.get("execution_id")
            ):
                _log(
                    f"execution failed for {selected_ticket.id}; automatic retry "
                    "suppressed; explicit retry is required"
                )
                # Product/control movement cannot turn an execution without a
                # durable lifecycle into ordinary new work.  It is either an
                # explicitly authorized retry or remains a failed generation.
                return 0 if generation_is_same else 1
            if authorization is not None and authorization.is_explicit_retry:
                if selected_ticket.id != authorization.ticket_id:
                    raise DevlegateError(
                        f"ticket {authorization.ticket_id} is no longer the current "
                        "runnable ticket"
                    )
            if (
                authorization is not None
                and authorization.is_automatic_resume
                and (selected_ticket.id != authorization.ticket_id)
            ):
                raise DevlegateError(
                    "automatic resume ticket is no longer the current runnable ticket"
                )
            if (
                generation_is_same
                and not pending_agent_execution
                and authorization is None
                and not resume_required
                and self._bound_ticket_id() == selected_ticket.id
            ):
                _log("no new work generation; unchanged todo is already handled")
                return 0
            existing_lineage = (
                pending_agent_execution
                and self._bound_ticket_id() == selected_ticket.id
                and isinstance(self._state.get("execution_base_head"), str)
            )
            bound_execution_control = (
                self._execution_admission().admitted_control
                if pending_agent_execution and existing_lineage
                else control_head
            )
            execution_base_head = (
                self._state["execution_base_head"]
                if existing_lineage
                else (
                    self._state.get("force_retry_authorization", {}).get(
                        "execution_base_head", local_head
                    )
                    if authorization is not None and authorization.is_forced_retry
                    else local_head
                )
            )
            automatic_retry = self._state.get("automatic_retry")
            automatic_fresh_id = (
                automatic_retry.get("fresh_execution_id")
                if authorization is not None
                and authorization.is_zero_delta_retry
                and isinstance(automatic_retry, dict)
                else None
            )
            execution_id = (
                self._state.get("execution_id")
                if pending_agent_execution
                else automatic_fresh_id or new_execution_id()
            )
            if not isinstance(execution_id, str) or not execution_id:
                raise DevlegateError("invalid persisted execution identity")
            rework_provenance = (
                self._state.get("rework_provenance")
                if pending_agent_execution
                or (
                    authorization is not None
                    and (
                        authorization.is_automatic_resume
                        or authorization.is_explicit_retry
                        or authorization.is_forced_retry
                    )
                )
                else None
            )
            if rework_provenance is not None and not isinstance(
                rework_provenance, dict
            ):
                raise WorkflowBlockedError("persisted rework provenance is malformed")
            rework_disposition: ReviewDisposition | None = None
            admitted_retry = self._state.get("automatic_retry")
            zero_delta_admitted = (
                isinstance(admitted_retry, dict)
                and admitted_retry.get("status") == "admitted"
                and admitted_retry.get("fresh_execution_id") == execution_id
            )
            active_resume = (self._state.get("reconciliation") or {}).get(
                "resumed_execution_id"
            ) == execution_id
            forced_predecessor = None
            if pending_agent_execution:
                predecessor_id = self._execution_admission().predecessor_id
                if predecessor_id is not None:
                    forced_predecessor = self._runtime_store.formation(predecessor_id)
            forced_continuation = (
                forced_predecessor is not None
                and forced_predecessor.purpose == "force"
                and forced_predecessor.stage == "completed"
                and forced_predecessor.base == execution_base_head
            )
            if (
                pending_agent_execution and rework_provenance is None
                and not zero_delta_admitted and not active_resume
                and not forced_continuation
            ):
                if self._latest_reviewed_rework_report(
                    selected_ticket.id, reopening=reopening,
                ) is not None:
                    raise WorkflowBlockedError(
                        "persisted pending rework has no current review binding; "
                        "explicitly dispose of this pre-protocol pending execution "
                        "outside the runtime before scheduling more work"
                    )
            if (
                not pending_agent_execution
                and rework_provenance is None
                and not (
                    authorization is not None and (
                        authorization.is_zero_delta_retry
                        or authorization.is_forced_retry
                    )
                )
            ):
                previous_generation = self._latest_reviewed_rework_report(
                    selected_ticket.id, reopening=reopening,
                )
                if previous_generation is not None:
                    lifecycle_commit, previous = previous_generation
                    if (
                        previous.workspace_head is None
                        or previous.execution_branch is None
                    ):
                        raise WorkflowBlockedError(
                            "latest reviewed execution lacks a reusable workspace "
                            "binding"
                        )
                    # The lifecycle commit, not report filename ordering, binds
                    # this ticket's preceding reviewed generation.
                    branch_head = resolve_ref_commit(
                        self.repo,
                        f"refs/heads/{previous.execution_branch}",
                        runner=self._git_runtime,
                    )
                    if branch_head not in {None, previous.workspace_head}:
                        raise WorkflowBlockedError(
                            "cannot prove the exact previous rework generation; "
                            "inspect its resources or explicitly reset the ticket "
                            "to discard continuation rights"
                        )
                    try:
                        reviewed_blob = path_object(
                            self.control_worktree, lifecycle_commit,
                            f"{self.review_path}/{selected_ticket.id}.md",
                            runner=self._git_runtime,
                        )
                        current_blob = path_object(
                            self.control_worktree, control_head,
                            f"{self.todo_path}/{selected_ticket.id}.md",
                            runner=self._git_runtime,
                        )
                        if reviewed_blob is None or current_blob is None:
                            raise ReviewProvenanceError(
                                "ticket specification is missing"
                            )
                        amended = reviewed_blob != current_blob
                        reused = self._reuse_rework_disposition(
                            previous,
                            reviewed_blob=reviewed_blob,
                            current_blob=current_blob,
                            amended=amended,
                            control_head=control_head,
                        )
                        if reused is None:
                            raise ReviewProvenanceError(
                                "no applicable retained review relation; the "
                                "decision must be acquired from its exact "
                                "publication before rework admission"
                            )
                        rework_disposition, review_binding = reused
                    except (ReviewProvenanceError, GitObservationError) as error:
                        raise WorkflowBlockedError(
                            "cannot bind curator feedback for "
                            f"{selected_ticket.id}: {error}"
                        ) from error
                    rework_provenance = {
                        "previous_execution_id": previous.execution_id,
                        "previous_generation": previous.resource_generation,
                        "previous_report_checkpoint": previous.workspace_head,
                        "previous_base_head": previous.code_base_head,
                        "previous_control_head": previous.control_head,
                        "admitted_base_head": execution_base_head,
                        "admitted_control_head": bound_execution_control,
                        "review": review_binding.as_dict(),
                        "amended_continuation": amended,
                    }
            resource_binding = None
            resource_predecessor = None
            if not pending_agent_execution:
                resource_manager = ExecutionWorkspaceManager(
                    self.repo, self.execution_worktree_root, selected_ticket.id,
                    runner=self._git_runtime, runtime_store=self._runtime_store,
                )
                ticket_blob = self._git_runtime(
                    self.control_worktree, "rev-parse",
                    f"{bound_execution_control}:"
                    f"{self.todo_path}/{selected_ticket.id}.md",
                ).stdout.strip()
                resource_binding = ResourceBinding.plan(
                    resource_manager, execution_id=execution_id,
                    base=execution_base_head, control=str(bound_execution_control),
                    ticket_blob=ticket_blob, remote=self.remote_name,
                )
                if authorization is not None and authorization.is_zero_delta_retry:
                    resource_binding.intent["transfer_origin"] = origin_digest({
                        "zero_delta_execution": automatic_retry["stale_execution_id"],
                        "target": execution_base_head,
                    })
                if (
                    authorization is not None
                    and not authorization.is_zero_delta_retry
                    and isinstance(failed_for_ticket, dict)
                    and isinstance(failed_for_ticket.get("execution_id"), str)
                ):
                    resource_predecessor = failed_for_ticket["execution_id"]
                elif resume_required and (
                    self._bound_ticket_id() == selected_ticket.id
                    and isinstance(self._state.get("execution_id"), str)
                ):
                    resource_predecessor = self._state["execution_id"]
                elif rework_provenance is None and isinstance(
                    transition_predecessor, str,
                ):
                    resource_predecessor = transition_predecessor
                if isinstance(resource_predecessor, str):
                    predecessor = ResourceBinding.for_execution(
                        resource_manager, resource_predecessor
                    )
                    predecessor.require_local(clean=False)
                    resource_binding.intent.update({
                        "predecessor_execution": predecessor.intent["execution_id"],
                    })
                elif rework_provenance is not None:
                    if (rework_provenance["previous_base_head"]
                            == execution_base_head):
                        from devlegate.reviewed_continuation import select

                        select(self, resource_binding, rework_provenance)
                    else:
                        resource_binding.intent["transfer_origin"] = origin_digest(
                            rework_provenance,
                        )
            self._ticket_store(head=control_head, require_clean=True)
            reset_fields = {}
            if queued_reset is not None and queued_reset["ticket_id"] == (
                selected_ticket.id
            ):
                if queued_reset["fresh_execution_id"] is None:
                    binding = resource_binding or self._execution_generation_binding()
                    try:
                        queued_reset = bind_fresh(
                            self, queued_reset, binding,
                            pending=pending_agent_execution,
                        )
                    except ValueError as error:
                        raise WorkflowBlockedError(str(error)) from error
                    reset_fields["ticket_reset"] = queued_reset
                elif not pending_agent_execution or not owns_fresh(
                    self._state, queued_reset, selected_ticket.id, execution_id,
                ):
                    raise WorkflowBlockedError(
                        "queued reset cannot admit a new execution"
                    )
            if pending_agent_execution:
                admitted = self._execution_admission(execution_id)
                admission = AdmissionRequest(
                    execution_id=admitted.execution_id, ticket_id=admitted.ticket_id,
                    admitted_control=admitted.admitted_control,
                    admitted_spec_blob=admitted.admitted_spec_blob,
                    admitted_base=admitted.admitted_base, cycle_id=admitted.cycle_id,
                )
            else:
                preceding_execution = resource_predecessor
                if authorization is not None and authorization.is_zero_delta_retry:
                    preceding_execution = automatic_retry["stale_execution_id"]
                elif rework_provenance is not None:
                    preceding_execution = rework_provenance["previous_execution_id"]
                admission = self._admission_request(
                    resource_binding, preceding_execution=preceding_execution,
                )
            self._save_state(
                "agent_pending",
                admission=admission,
                resource=resource_binding,
                dispositions=(
                    (rework_disposition,) if rework_disposition is not None else ()
                ),
                clear_execution=not pending_agent_execution,
                clear_pre_worker_generation=not pending_agent_execution,
                local_head=local_head,
                remote_head=remote_head,
                changed_paths=changed_paths,
                handled_remote_head=remote_head,
                handled_control_head=control_head,
                control_head=control_head,
                handled_todo_fingerprint=todo_fingerprint,
                execution_base_head=execution_base_head,
                execution_branch=(resource_binding.manager.branch if resource_binding
                                  else self._state.get("execution_branch")),
                execution_path=(str(resource_binding.manager.path) if resource_binding
                                else self._state.get("execution_path")),
                execution_id=execution_id,
                execution_resource_generation=(
                    resource_binding.intent["generation"]
                    if resource_binding is not None
                    else self._state.get("execution_resource_generation")
                ),
                worker_identity=None,
                rework_provenance=rework_provenance,
                resume_required=None,
                force_retry_authorization=None,
                automatic_retry=(
                    {
                        **automatic_retry,
                        "status": "admitted",
                        "fresh_execution_id": execution_id,
                    }
                    if authorization is not None
                    and authorization.is_zero_delta_retry
                    and isinstance(automatic_retry, dict)
                    else automatic_retry
                ),
                **reset_fields,
            )
            if self._stop_before_admission():
                return 0
            self._owned_execution_id = execution_id
            self._publish_service_snapshot(worker_running=False)

        if queued_reset is not None and queued_reset["ticket_id"] == selected_ticket.id:
            if not owns_fresh(
                self._state, queued_reset, selected_ticket.id, execution_id,
            ):
                raise WorkflowBlockedError(
                    "queued reset cannot launch an unbound execution"
                )
            for attribute, value in queued_reset["fresh_configuration"].items():
                setattr(self, attribute, value)
            self._workers.adapter = OpenCodeAdapter(
                self.opencode_bin, self.opencode_model, self.opencode_agent,
            )

        if execution_id is None:
            execution_id = self._state.get("execution_id")
        if (
            not isinstance(execution_id, str) or not execution_id
            or execution_id != self._state.get("execution_id")
        ):
            raise WorkspacePreparationBlockedError(
                "worker preparation requires the durable execution identity"
            )
        try:
            workspace = self._prepare_execution_workspace(execution_plan)
        except ExecutionWorkspaceError as error:
            raise WorkspacePreparationBlockedError(str(error)) from error
        self._workspace_preparation_blocker = None
        # Successful preparation supersedes the retained refusal. Publish that
        # owner progress here, rather than clearing it during preliminary planning.
        with self._snapshot_lock:
            self._published_plan = execution_plan
        self._publish_service_snapshot(lifecycle="processing", blocked_reason=None)
        _log(
            "execution workspace "
            f"{'resumed' if workspace.head != workspace.base_head else 'prepared'}: "
            f"{workspace.path} ({workspace.branch} at {workspace.head[:12]})"
        )
        directive = (
            WorkDirective.REWORK
            if isinstance(self._state.get("rework_provenance"), dict)
            else WorkDirective.FRESH
        )
        retrying_interrupted = False
        resource_intent = self._resource_intent()
        from devlegate.reviewed_continuation import applies

        reviewed_handoff = applies(
            self, self._execution_generation_binding(),
            self._state.get("rework_provenance"),
        )
        if authorization is not None and authorization.is_explicit_retry:
            failures = self._state.get("failed_executions", {})
            failure = (
                failures.get(selected_ticket.id) if isinstance(failures, dict) else None
            )
            retrying_interrupted = (
                isinstance(failure, dict) and failure.get("interrupted") is True
            )
        if (
            (bound_execution and (
                directive != WorkDirective.REWORK
                or (resource_intent.get("predecessor_execution")
                    and not resource_intent.get("installation_attempt")
                    and not reviewed_handoff)
            ))
            or resume_required
            or (self._state.get("reconciliation") or {}).get("resumed_execution_id")
            == execution_id
            or (authorization is not None and authorization.is_automatic_resume)
            or (
                authorization is not None
                and authorization.is_explicit_retry
                and (workspace.head != workspace.base_head or retrying_interrupted)
            )
            or (authorization is not None and authorization.is_forced_retry)
        ):
            directive = WorkDirective.RESUME
        review_feedback = None
        rework = self._state.get("rework_provenance")
        if isinstance(rework, dict):
            previous_execution = rework.get("previous_execution_id")
            previous_checkpoint = rework.get("previous_report_checkpoint")
            previous_control = rework.get("previous_control_head")
            if not all(
                isinstance(item, str)
                for item in (previous_execution, previous_checkpoint, previous_control)
            ):
                raise DevlegateError("persisted rework execution binding is invalid")
            try:
                review_binding = restore_review_binding(
                    rework.get("review"),
                    ticket_id=selected_ticket.id,
                    execution_id=previous_execution,
                    checkpoint=previous_checkpoint,
                    control_head=previous_control,
                )
            except ReviewProvenanceError as error:
                raise DevlegateError(str(error)) from error
            review_feedback = review_binding.content
        try:
            project_context = load_worker_project_context(
                self.repo,
                self._execution_admission().admitted_base,
            )
        except ProjectContextError as error:
            raise WorkspacePreparationBlockedError(str(error)) from error
        directory = workspace.path.lstat()

        def worker_authorized(pid: int) -> bool:
            identity = _worker_identity_from_value(
                self._state.get("worker_identity"), execution_id,
            )
            current = workspace.path.lstat()
            return (
                identity is not None
                and observe_worker_identity(identity) == "matching-live"
                and os.getsid(pid) == identity.sid
                and os.getpgid(pid) == identity.pgid
                and not workspace.path.is_symlink()
                and (current.st_dev, current.st_ino)
                == (directory.st_dev, directory.st_ino)
                and self._owned_execution_id == execution_id
                and self._state.get("phase") == "agent_running"
                and self._state.get("execution_id") == execution_id
                and self._bound_ticket_id() == workspace.ticket_id
                and self._state.get("execution_path") == str(workspace.path)
            )

        blackboard = None
        if hasattr(socket, "SO_PEERCRED"):
            try:
                board_root = resources.enter_context(
                    tempfile.TemporaryDirectory(
                        prefix="devlegate-board-", ignore_cleanup_errors=True,
                    )
                )
                store = BlackboardStore(
                    self._runtime_store, selected_ticket.id,
                )
                channel = resources.enter_context(BlackboardChannel(
                    Path(board_root) / "board.sock", store,
                    execution_id, worker_authorized,
                    lambda: self._runtime_store.reserve_blackboard_budget(
                        execution_id, selected_ticket.id,
                    ),
                ))
                blackboard = PreparedBlackboard.install(
                    channel, Path(board_root) / "opencode",
                )
            except OSError:
                pass  # An optional endpoint is not a workflow admission gate.
        revisions = self._prepare_worker_revisions(
            resources, workspace, rework, worker_authorized,
        )
        rendered = render_worker_prompt(
            WorkerPromptInput(
                assignment=selected_ticket.body,
                directive=directive,
                review_feedback=review_feedback,
                historical_review=isinstance(rework, dict)
                and rework.get("amended_continuation") is True,
                blackboard_available=blackboard is not None,
                change_explorer_available=revisions is not None,
                project=project_context,
                resumed_after_stall=self._resumed_after_worker_stall(selected_ticket.id),
            )
        )
        prompt_digest = worker_prompt_sha256(rendered.text)
        review_path = None
        review_digest = None
        review_publication = None
        reviewed_execution = None
        reviewed_checkpoint = None
        if isinstance(rework, dict) and isinstance(rework.get("review"), dict):
            review_path = rework["review"].get("path")
            review_digest = rework["review"].get("sha256")
            review_publication = rework["review"].get("publication")
            reviewed_execution = rework.get("previous_execution_id")
            reviewed_checkpoint = rework.get("previous_report_checkpoint")
        _log(
            f"worker prompt constructed: execution={execution_id} "
            f"directive={directive.value} sha256={prompt_digest}"
        )
        # Avoid prompt persistence when a lifecycle drain is already visible.
        if self._stop_before_admission():
            return 0
        started = self._runtime_store.worker_started(execution_id)
        if directive == WorkDirective.REWORK and not started:
            try:
                binding = self._execution_generation_binding()
                if binding.intent.get("transfer_origin"):
                    ReworkTransfer(self, binding, rework).require_assignment()
                else:
                    from devlegate.reviewed_continuation import require_assignment

                    require_assignment(self, binding, rework)
            except ExecutionWorkspaceError as error:
                raise WorkspacePreparationBlockedError(str(error)) from error
        elif not started and (self._state.get("reconciliation") or {}).get(
            "resumed_execution_id"
        ) == execution_id:
            product = self._observe_product_generation(workspace.base_head)
            if not product["stable"]:
                raise WorkspacePreparationBlockedError(
                    f"stale update-base target: {product['reason']}"
                )
        self._require_execution_generation(clean=not workspace.dirty)
        prompt_artifact = write_worker_prompt_artifact(
            self.state_dir,
            execution_id,
            rendered,
            ticket_id=selected_ticket.id,
            directive=directive,
            review_path=review_path if isinstance(review_path, str) else None,
            review_sha256=review_digest if isinstance(review_digest, str) else None,
            review_publication=(
                review_publication if isinstance(review_publication, str) else None
            ),
            reviewed_execution_id=(
                reviewed_execution if isinstance(reviewed_execution, str) else None
            ),
            reviewed_checkpoint=(
                reviewed_checkpoint if isinstance(reviewed_checkpoint, str) else None
            ),
            admitted_control_head=self._execution_admission().admitted_control,
            project_key=self._state_key,
        )
        _log(
            f"worker prompt persisted: execution={execution_id} sha256={prompt_digest}"
        )
        worker_returned = False
        activity = WorkerActivity()
        warning_generation: int | None = None
        policy = self._watchdog_policy
        reset_stop = ResetStop(self, selected_ticket.id, execution_id)

        def owned_queued_reset():
            return queued_for_worker(
                self._state, queued_reset, selected_ticket.id, execution_id,
            )

        def poll_worker_activity() -> None:
            nonlocal warning_generation
            poll_worker(self)
            snapshot = activity.snapshot()
            if snapshot is not None:
                idle, generation = snapshot
                if idle >= policy.warning and generation != warning_generation:
                    _log(f"worker output has been idle for {int(idle)} seconds")
                    warning_generation = generation

        def poll_stall(
            identity: WorkerProcessIdentity, stamp: list[int], eligible,
        ) -> bool:
            snapshot = activity.snapshot()
            if snapshot is None or snapshot[0] < policy.recovery:
                return False
            if self._stop_before_admission() or not eligible():
                return False
            try:
                self._require_execution_generation(clean=False)
                binding = self._execution_generation_binding()
                launch = self._workers.launch_evidence(launch_id)
                worker = binding.worker_attempt()
                if (
                    worker.launch_id != launch_id
                    or launch != worker.launch_evidence
                    or worker.identity != identity.as_dict()
                ):
                    return False
            except (ContainmentError, ExecutionWorkspaceError, DevlegateError, OSError):
                return False

            def persist(idle: float) -> bool:
                if (
                    self._stop_before_admission()
                    or self._operator_command_pending()
                    or self._state_write_uncertain
                    or self._owned_execution_id != execution_id
                    or not self._workers.owns(execution_id)
                    or self._state.get("phase") != "agent_running"
                    or self._state.get("execution_stage") != "worker-running"
                    or self._state.get("execution_id") != execution_id
                    or self._resource_intent() != binding.intent
                    or self._state.get("worker_identity") != identity.as_dict()
                    or self._state.get("execution_interruption_kind") is not None
                    or not eligible()
                ):
                    return False
                self._record_worker_effect(
                    binding.record_worker_stall, worker, idle, stamp,
                )
                self._state["execution_interruption_kind"] = "worker_stalled"
                with self._snapshot_lock:
                    self._watchdog_view = (execution_id, None)
                return True

            with self._state_write_lock:
                return activity.classify(snapshot[1], policy.recovery, persist)

        retry_fresh_launch = False
        try:
            eligibility = self._runtime_store.no_start_eligibility(self._state)
            if eligibility.reason is not None:
                raise WorkspacePreparationBlockedError(eligibility.reason)
            launch_id = (eligibility.grant.launch_id if eligibility.grant is not None
                         else secrets.token_hex(16))
            self._require_execution_generation(clean=not workspace.dirty)
            binding = self._execution_generation_binding()
            worker_admission = binding.prepare_worker_admission(
                workspace.head, launch_id, self._workers.launch_evidence(launch_id),
            )
            with self._state_write_lock:
                # Native authority and launch state commit together before spawn.
                # After this gate the supervisor owns drain-before-spawn closure;
                # an uncertain commit must remain ADMITTED on reopen.
                if self._stop_before_admission():
                    return 0
                self._save_state(
                    "agent_running",
                    worker_admission=worker_admission,
                    execution_stage="worker-launch",
                    transfer_progress=None,
                    execution_start_head=workspace.head,
                    execution_base_head=workspace.base_head,
                    execution_branch=workspace.branch,
                    execution_path=str(workspace.path),
                    execution_id=execution_id,
                    worker_prompt_sha256=prompt_digest,
                    worker_prompt_directive=directive.value,
                    worker_identity=None,
                )
                self._owned_execution_id = execution_id
            self._publish_service_snapshot(lifecycle="worker", worker_running=True)
            self._refresh_published_status()
            with self._snapshot_lock:
                self._watchdog_view = (execution_id, activity)
            try:
                worker_run = self._run_worker(
                    workspace,
                    rendered.text,
                    execution_id=execution_id,
                    launch_id=launch_id,
                    generation=str(binding.intent["generation"]),
                    session_id=eligibility.session_id,
                    stop_request=reset_stop,
                    owner_poll=poll_worker_activity,
                    revisions=revisions,
                    blackboard=blackboard,
                    stall_poll=poll_stall,
                    activity=activity,
                    identity_handler=lambda identity: self._record_worker_identity(
                        identity, reset_admission=queued_reset,
                    ),
                    interruption_handler=lambda kind: self._save_state(
                        "agent_running", execution_interruption_kind=kind
                    ),
                    prompt_delivered_handler=(
                        lambda: self._record_prompt_delivery(
                            prompt_artifact, execution_id, prompt_digest
                        )
                    ),
                )
            except WorkerAdmissionClosed:
                self._record_worker_effect(
                    self._execution_generation_binding().settle_worker,
                    launch_id, WorkerAttemptState.CLOSED,
                )
                self._save_state(
                    "agent_pending",
                    execution_stage=None,
                    execution_start_head=workspace.head,
                    pending_execution_report=None,
                    worker_identity=None,
                )
                return 0
            if (worker_run.process_started and worker_run.return_observed
                    and worker_run.boundary_stamp is not None):
                binding = self._execution_generation_binding()
                self._save_state(
                    "agent_running",
                    pending_execution_report=self._worker_return_report(
                        workspace, worker_run,
                    ).as_dict(),
                    worker_return=(binding.worker_attempt(),
                                   worker_run.process_returncode,
                                   worker_run.boundary_stamp),
                    worker_interruption=self._eligible_worker_interruption(
                        workspace, worker_run,
                    ),
                )
            worker_returned = True
        finally:
            activity.close()
            with self._snapshot_lock:
                if self._state.get("execution_interruption_kind") != "worker_stalled":
                    self._watchdog_view = None
            if revisions is not None:
                revisions.close()
            if blackboard is not None:
                blackboard.channel.close()
            self._publish_service_snapshot(lifecycle="processing", worker_running=False)
            if worker_returned and worker_run.worker_group_retired:
                binding = self._execution_generation_binding()
                worker = binding.worker_attempt()
                outcome = (WorkerAttemptState.RETIRED if worker.identity is not None
                           else WorkerAttemptState.FAST_EXIT
                           if worker_run.process_started
                           else WorkerAttemptState.LAUNCH_FAILED)
                self._record_worker_effect(
                    binding.settle_worker, launch_id, outcome,
                    worker_run.process_returncode,
                )
                reset = owned_queued_reset()
                if outcome == WorkerAttemptState.LAUNCH_FAILED:
                    # The normal owner recovery path owns no-start continuation,
                    # including a queued RESET's already admitted fresh execution.
                    self._recover_no_start()
                    retry_fresh_launch = True
                else:
                    # A fast process may exit before PID capture. Commit its
                    # proven lifetime and reset completion with post-worker state.
                    reset_fields = {} if reset is None else {
                        "ticket_reset": {**reset, "status": "started", "blocker": None},
                    }
                    if self._runtime_store.worker_interruption(
                        worker.execution_id, worker.attempt,
                    ) is not None:
                        self._recover_no_start()
                        retry_fresh_launch = (
                            self._state.get("phase") == "agent_pending"
                            and self._state.get("execution_stage") is None
                        )
                    if not retry_fresh_launch:
                        self._save_state(
                            "agent_running", execution_stage="post-worker",
                            worker_identity=None, **reset_fields,
                        )
                    if reset is not None:
                        log_progress(
                            self._state["ticket_reset"], "fresh execution started",
                        )
            self._refresh_published_status()
        if not worker_run.worker_group_retired:
            reset = owned_queued_reset()
            if reset is None and cancelling(self, selected_ticket.id, execution_id):
                reset = self._state["ticket_reset"]
            if reset is not None:
                self._save_state(
                    str(self._state["phase"]),
                    ticket_reset={**reset, "blocker": "worker retirement is unproven"},
                )
                log_blocked(
                    self, reset, "worker retirement is unproven", reset["blocker"],
                )
            raise DevlegateError(
                "worker retirement is unproven; inspect the execution log and "
                "containment before retrying"
            )
        if retry_fresh_launch:
            reason = self._runtime_store.no_start_eligibility(self._state).reason
            if reason is not None:
                self._publish_service_snapshot(
                    lifecycle="blocked", blocked_reason=reason, worker_running=False,
                )
                raise WorkspacePreparationBlockedError(reason)
            return 0
        reset = self._state.get("ticket_reset")
        if isinstance(reset, dict) and reset["status"] == "queued" and (
            reset["ticket_id"] == selected_ticket.id
        ):
            raise WorkflowBlockedError("queued reset cannot advance from this worker")
        if cancelling(self, selected_ticket.id, execution_id):
            # The durable cancellation wins even if worker completion raced the
            # signal. Never checkpoint or publish the discarded attempt.
            return 0
        if worker_run.interruption_kind == "worker_stalled":
            # Leave the retired attempt at the ordinary interrupted-worker
            # recovery boundary. The scheduler's next pass owns admission.
            return 0
        try:
            self._require_execution_generation(clean=False)
            manager = self._execution_generation_binding().manager
            manager.verify_submodules(workspace)
        except (ExecutionWorkspaceError, OSError) as error:
            self._record_post_worker_failure(
                selected_ticket.id,
                execution_id,
                local_head,
                remote_head,
                str(error),
            )
            raise DevlegateError(
                "post-worker execution integrity failed; "
                f"execution dependency integrity cannot be proven: {error}"
            ) from error
        except DevlegateError as error:
            self._record_post_worker_failure(
                selected_ticket.id,
                execution_id,
                local_head,
                remote_head,
                str(error),
            )
            raise
        execution_result = self._worker_return_report(workspace, worker_run)
        if execution_result.result.conclusion == "failed":
            self._iteration_diagnostic = (
                f"worker failed: {execution_result.result.reason}"
            )
        self._save_state(
            "agent_running",
            execution_stage="checkpointing",
            pending_execution_report=execution_result.as_dict(),
            execution_interruption_kind=worker_run.interruption_kind,
        )
        self._refresh_published_status()
        try:
            binding = self._require_checkpoint_authority()
            self._require_worker_start(
                binding, self._state.get("execution_start_head")
            )
            checkpoint = self._form_checkpoint(
                binding, workspace,
                title=selected_ticket.title,
                summary=(
                    execution_result.result.claim.summary
                    if execution_result.result.claim is not None
                    else execution_result.result.reason
                ),
            )
        except (ExecutionWorkspaceError, OSError) as error:
            raise DevlegateError(f"execution checkpoint failed: {error}") from error
        report = dataclasses.replace(
            execution_result,
            workspace_head=checkpoint.after_head,
        )
        self._save_state(
            "agent_running",
            execution_stage="post-checkpoint",
            pending_execution_report=report.as_dict(),
        )
        self._refresh_published_status()
        _log(
            "execution checkpoint "
            f"{'created' if checkpoint.commit_created else 'not needed'}: "
            f"{checkpoint.after_head[:12]}"
        )
        if self._lifecycle_drain_pending():
            self._publish_service_snapshot(
                lifecycle=(
                    "restarting" if self.lifecycle_intent() == "restart" else "stopping"
                ),
                worker_running=False,
            )
            self._refresh_published_status()
            return 0
        product = self._observe_product_generation(workspace.base_head)
        if product["classification"] == "unobservable":
            reason = (
                "product remote could not be observed; "
                "retrying when connectivity returns"
            )
            self._publish_service_snapshot(lifecycle="blocked", blocked_reason=reason)
            _log(reason)
            return 1
        if product["classification"] == "unsafe-local" and not product.get(
            "remote_head"
        ):
            reason = f"product generation is unsafe-local; {product['reason']}"
            self._publish_service_snapshot(lifecycle="blocked", blocked_reason=reason)
            _log(reason)
            return 1
        if not product["stable"]:
            if self._is_zero_delta_stale_product_drift(
                workspace.base_head, checkpoint.after_head, product
            ):
                retry = self._zero_delta_retry_payload(report, product)
                self._save_state(
                    "agent_running",
                    execution_stage="lifecycle",
                    pending_execution_report=report.as_dict(),
                    automatic_retry=retry,
                )
                self._refresh_published_status()
                return self._complete_execution_lifecycle(report)
            reconciliation_product = self._persist_product_reconciliation(
                report, product, allow_base_fallback=True
            )
            self._refresh_published_status()
            reason = (
                f"reconciliation required: ticket {selected_ticket.id}; "
                f"original base {workspace.base_head}; "
                f"observed product {reconciliation_product}; "
                f"product state {product['reason']}; "
                f"worker checkpoint {checkpoint.after_head}"
            )
            self._publish_service_snapshot(lifecycle="blocked", blocked_reason=reason)
            _log(reason)
            return 1
        self._save_state("agent_running", execution_stage="publishing")
        self._refresh_published_status()
        try:
            self._publish_execution_branch(
                workspace,
                checkpoint.after_head,
            )
            report = ExecutionReport.from_dict(self._state["pending_execution_report"])
        except (DevlegateError, OSError) as error:
            raise DevlegateError(
                f"execution branch publication failed: {error}"
            ) from error
        self._save_state("agent_running", execution_stage="post-publication")
        # This recovery marker and the following lifecycle marker have no Git
        # effect between them. Publish owner progress now, but collect the full
        # diagnostic sample only after both durable writes. In particular, do
        # not splice this stage into the preceding sample's plan/live evidence.
        self._publish_service_snapshot(worker_running=False)
        self._save_state(
            "agent_running",
            execution_stage="lifecycle",
            pending_execution_report=report.as_dict(),
            execution_interruption_kind=worker_run.interruption_kind,
        )
        self._refresh_published_status()
        try:
            publication = self._apply_execution_lifecycle(report)
        except (DevlegateError, OSError, ExecutionReportError) as error:
            raise DevlegateError(f"control-plane lifecycle failed: {error}") from error
        control_head = publication.head
        self._finalize_execution_lifecycle(
            report, publication, local_head, remote_head
        )
        if worker_run.interruption_kind is not None:
            _log(
                "execution interrupted: "
                f"{worker_run.interruption_kind.replace('_', ' ')}; "
                f"lifecycle control HEAD {control_head[:12]}"
            )
        else:
            _log(
                f"execution {report.result.conclusion}; lifecycle control HEAD "
                f"{control_head[:12]}"
            )
        if worker_run.interruption_kind is not None:
            return 0
        return 1 if report.result.conclusion == "failed" else 0

    def _reconcile_workspace_backlog(self) -> None:
        """Run one low-priority, owner-serialized cleanup pass.

        Cleanup is deliberately best effort.  Its observations and refusals are
        durable diagnostics, while a Git or remote failure must not prevent the
        normal ticket scheduler from making progress.
        """
        now = time.monotonic()
        if now - self._cleanup_last_pass < 300:
            return
        self._cleanup_last_pass = now
        try:
            # Inspect a bounded cohort first. A blocked first candidate must
            # not consume the pass when a later candidate is independently
            # proven eligible. The apply still handles one ticket per pass.
            cohort = self._workspace_cleanup_cohort(32)
            dry_run = self.cleanup_workspaces(
                apply=False,
                limit=max(1, len(cohort)),
                targets=cohort,
                historical=True,
                completed_only=True,
            )
            eligible = next(
                (
                    item
                    for item in dry_run.get("decisions", [])
                    if isinstance(item, dict) and item.get("status") == "eligible"
                ),
                None,
            )
            if isinstance(eligible, dict) and isinstance(
                eligible.get("ticket_id"), str
            ):
                selected = [
                    target
                    for target in cohort
                    if target == eligible.get("identity")
                ][:1]
                result = self.cleanup_workspaces(
                    apply=True,
                    limit=1,
                    targets=selected,
                    historical=True,
                    completed_only=True,
                )
            else:
                # Preserve one blocked/absent diagnostic and advance the
                # durable cursor when no candidate is currently eligible.
                result = self.cleanup_workspaces(
                    apply=True, limit=1, targets=cohort[:1], historical=True,
                    completed_only=True,
                )
        except ShutdownInterrupted as error:
            reason = _cleanup_log_text(str(error) or error.__class__.__name__)
            _log(f"workspace cleanup historical pass interrupted: {reason}")
            raise
        except (
            ExecutionWorkspaceError,
            GitAncestryError,
            GitObservationError,
            OSError,
            subprocess.SubprocessError,
            ValueError,
            DevlegateError,
            WorkflowBlockedError,
        ) as error:
            reason = _cleanup_log_text(str(error) or error.__class__.__name__)
            _log(f"workspace cleanup historical pass interrupted: {reason}")
            self._publish_workspace_cleanup_inventory()
            if not isinstance(self._state.get("workspace_cleanup"), dict):
                self._state["workspace_cleanup"] = {
                    "status": "blocked",
                    "scan_complete": False,
                    "decisions": [
                        {
                            "ticket_id": "__inventory__",
                            "status": "blocked",
                            "reason": str(error) or error.__class__.__name__,
                        }
                    ],
                }
                self._save_state(
                    str(self._state["phase"]),
                    workspace_cleanup=self._state["workspace_cleanup"],
                    workspace_cleanup_cursor=self._state.get(
                        "workspace_cleanup_cursor"
                    ),
                )
                self._refresh_published_status()
            return
        decisions = result.get("decisions", [])
        processed = [item["identity"] for item in decisions if "identity" in item]
        if processed:
            slot = processed[-1]["branch"].removeprefix(
                "devlegate/work/",
            )
            self._state["workspace_cleanup_cursor"] = slot
        for decision in decisions:
            if isinstance(decision, dict) and decision.get("status") == "retired":
                _log_cleanup_decision("historical", decision)
            elif (
                isinstance(decision, dict)
                and decision.get("status") in ("blocked", "skipped")
                and decision.get("reason") != "ticket is not durably done"
                and decision not in (self._state.get("workspace_cleanup") or {}).get(
                    "last_pass", []
                )
            ):
                _log_cleanup_decision("historical", decision)
        self._publish_workspace_cleanup_inventory(decisions)

    def _publish_workspace_cleanup_inventory(
        self, last_decisions: list[object] | None = None
    ) -> None:
        """Publish a complete owner-side view after a bounded mutation pass.

        The mutation pass is intentionally small for scheduler fairness.  The
        read-only inventory is separate, so its result cannot be mistaken for
        a global clean result merely because one candidate was processed.
        """
        previous = self._state.get("workspace_cleanup")
        try:
            targets = self._workspace_cleanup_cohort(10000, rotate=False)
            result = self.cleanup_workspaces(
                apply=False,
                limit=max(1, len(targets)),
                targets=targets,
                historical=True,
                completed_only=True,
            )
            decisions = result.get("decisions", [])
            blocked = [
                item
                for item in decisions
                if isinstance(item, dict)
                and (
                    (
                        item.get("status") == "blocked"
                        and item.get("reason") != "ticket is not durably done"
                    )
                    or (
                        item.get("status") in {"skipped", "unproven"}
                        and item.get("reason")
                        not in {
                            "ticket is not durably done",
                            "ticket is not durably done; execution refs are absent",
                        }
                    )
                )
            ]
            remote_unobserved = any(
                isinstance(item, dict) and item.get("ticket_id") == "__remote__"
                for item in decisions
            )
            status = "clean" if not decisions else ("blocked" if blocked else "partial")
            cleanup: dict[str, object] = {
                "status": status,
                "observed_at_unix": time.time(),
                "scan_complete": not remote_unobserved and len(targets) < 10000,
                "inventory": {
                    "candidates": len(targets),
                    "remaining": len(decisions),
                },
                "blocked": len(blocked),
                "remote_observation": "blocked" if remote_unobserved else "observed",
                "decisions": decisions,
            }
            if last_decisions:
                cleanup["last_pass"] = last_decisions
        except (
            ExecutionWorkspaceError,
            GitAncestryError,
            GitObservationError,
            OSError,
            subprocess.SubprocessError,
            ValueError,
            DevlegateError,
            WorkflowBlockedError,
        ) as error:
            cleanup = {
                "status": "blocked",
                "observed_at_unix": time.time(),
                "scan_complete": False,
                "inventory": {"candidates": 0, "remaining": 0},
                "decisions": [
                    {
                        "ticket_id": "__inventory__",
                        "status": "blocked",
                        "reason": str(error) or error.__class__.__name__,
                    }
                ],
            }
        if cleanup != previous:
            self._state["workspace_cleanup"] = cleanup
            self._save_state(
                str(self._state["phase"]),
                workspace_cleanup_cursor=self._state.get("workspace_cleanup_cursor"),
                workspace_cleanup=cleanup,
            )
        old_decisions = (
            previous.get("decisions", []) if isinstance(previous, dict) else []
        )
        for decision in cleanup.get("decisions", []):
            if (
                isinstance(decision, dict)
                and decision not in old_decisions
                and decision.get("status") in ("blocked", "skipped")
                and decision.get("reason") != "ticket is not durably done"
            ):
                _log_cleanup_decision("inventory", decision)
        if (
            isinstance(previous, dict)
            and previous.get("status") == "blocked"
            and cleanup.get("status") != "blocked"
        ):
            _log("workspace cleanup inventory health recovered")

    def _recover_accepted_integration(self) -> int:
        try:
            return recover_accepted_integration(self)
        except WorkflowRecoveryError as error:
            raise WorkflowBlockedError(str(error)) from error

    def _complete_execution_lifecycle(self, report: ExecutionReport) -> int:
        automatic_retry = self._state.get("automatic_retry")
        if isinstance(automatic_retry, dict) and automatic_retry.get("status") == (
            "pending"
        ):
            return self._resolve_zero_delta_retry(report)
        product = self._observe_product_generation(report.code_base_head)
        if self._is_zero_delta_stale_product_drift(
            report.code_base_head, report.workspace_head, product
        ):
            retry = self._zero_delta_retry_payload(report, product)
            self._save_state(
                "agent_running",
                execution_stage="lifecycle",
                pending_execution_report=report.as_dict(),
                automatic_retry=retry,
            )
            return self._resolve_zero_delta_retry(report)
        publication = self._apply_execution_lifecycle(report)
        self._finalize_execution_lifecycle(report, publication)
        return 0 if report.result.conclusion != "failed" else 1

    def _is_zero_delta_stale_product_drift(
        self,
        admitted_base: str,
        checkpoint: str | None,
        product: dict[str, object],
    ) -> bool:
        if (checkpoint != admitted_base or not product.get("target_eligible")
                or self._state.get("execution_interruption_kind")):
            return False
        local_head = product.get("local_head")
        remote_head = product.get("remote_head")
        if (
            not isinstance(local_head, str)
            or not isinstance(remote_head, str)
            or remote_head == admitted_base
            or local_head not in {admitted_base, remote_head}
        ):
            return False
        if self._runtime_store.execution_source(str(self._state.get("execution_id"))):
            return False
        execution_branch = self._state.get("execution_branch")
        if not isinstance(execution_branch, str) or not execution_branch:
            return False
        if self._observe_remote_head(execution_branch) is not None:
            return False
        return self._is_ancestor_runtime(self.repo, admitted_base, remote_head)

    @staticmethod
    def _zero_delta_retry_payload(
        report: ExecutionReport, product: dict[str, object]
    ) -> dict[str, object]:
        product_head = product.get("remote_head")
        if not isinstance(product_head, str) or not product_head:
            raise WorkflowBlockedError("zero-delta retry lacks a product generation")
        return {
            "status": "pending",
            "reason": "automatic retry after zero-delta product drift",
            "ticket_id": report.ticket_id,
            "stale_execution_id": report.execution_id,
            "original_base": report.code_base_head,
            "worker_checkpoint": report.workspace_head,
            "product_head": product_head,
            "control_head": report.control_head,
        }

    def _resolve_zero_delta_retry(self, report: ExecutionReport) -> int:
        retry = self._state.get("automatic_retry")
        if not isinstance(retry, dict) or retry.get("status") != "pending":
            raise WorkflowBlockedError("zero-delta retry state is missing")
        if any(
            retry.get(key) != value
            for key, value in (
                ("ticket_id", report.ticket_id),
                ("stale_execution_id", report.execution_id),
                ("original_base", report.code_base_head),
                ("worker_checkpoint", report.workspace_head),
            )
        ):
            raise WorkflowBlockedError("zero-delta retry identity is inconsistent")
        product = self._observe_product_generation(report.code_base_head)
        if not self._is_zero_delta_stale_product_drift(
            report.code_base_head, report.workspace_head, product
        ):
            raise WorkflowBlockedError(
                "zero-delta product drift is no longer safely provable"
            )
        publication = self._persist_historical_execution_report(report)
        ticket_store = self._ticket_store()
        ticket = ticket_store.by_id.get(report.ticket_id)
        executable = (
            ticket is not None
            and ticket.state == "todo"
            and ticket in ticket_store.runnable
        )
        # An open cycle retains its workspace even when this particular worker
        # produced no delta. Report-only attribution is independent of custody.
        product_head = str(product["remote_head"])
        if executable:
            fresh_execution_id = retry.get("fresh_execution_id")
            if not isinstance(fresh_execution_id, str) or not fresh_execution_id:
                fresh_execution_id = new_execution_id()
            next_retry = {
                **retry,
                "status": "pending_admission",
                "fresh_execution_id": fresh_execution_id,
                "product_head": product_head,
            }
            self._finalize_execution_lifecycle(
                report,
                publication,
                product_head,
                product_head,
                clear_execution=True,
                automatic_retry=next_retry,
                apply_conclusion=False,
            )
            _log(
                f"zero-delta execution {report.execution_id} became stale on "
                f"{product_head[:12]}; fresh execution admission is pending"
            )
            return 0
        completed = {
            **retry,
            "status": "not_admitted",
            "product_head": product_head,
        }
        self._finalize_execution_lifecycle(
            report,
            publication,
            product_head,
            product_head,
            clear_execution=True,
            automatic_retry=None,
            last_automatic_retry=completed,
            apply_conclusion=False,
        )
        _log(
            f"zero-delta execution {report.execution_id} retained without retry; "
            f"ticket {report.ticket_id} is no longer executable"
        )
        return 0

    def _finalize_execution_lifecycle(
        self,
        report: ExecutionReport,
        publication: LifecyclePublication,
        product_head: str | None = None,
        product_remote_head: str | None = None,
        *,
        clear_execution: bool = False,
        automatic_retry: object = _UNSET,
        last_automatic_retry: object = _UNSET,
        apply_conclusion: bool = True,
    ) -> None:
        if publication.apply_conclusion != apply_conclusion:
            raise WorkflowBlockedError(
                "lifecycle publication differs from its settlement"
            )
        control_head = publication.head
        publication_facts = self._report_publication_facts(report, publication)
        interruption_kind = self._state.get("execution_interruption_kind")
        if not isinstance(interruption_kind, str):
            interruption_kind = None
        product_head = product_head or str(self._state.get("local_head", ""))
        product_remote_head = product_remote_head or str(
            self._state.get("remote_head", "")
        )
        todo_fingerprint, _todo_count = _todo_fingerprint(
            self.control_worktree, self.todo_path
        )
        failed_executions = self._state.get("failed_executions", {})
        if not isinstance(failed_executions, dict):
            failed_executions = {}
        if apply_conclusion and report.result.conclusion == "failed":
            failure = {
                "execution_id": report.execution_id,
                "generation": self._state.get("execution_base_head"),
                "product_head": product_head,
                "remote_head": product_remote_head,
                "control_head": control_head,
                "todo_fingerprint": todo_fingerprint,
                "reason": report.result.reason,
            }
            if interruption_kind in {
                "operator_abort",
                "service_shutdown",
            }:
                failure["interrupted"] = True
                failure["interruption_kind"] = interruption_kind
                failure["reason"] = "interrupted: " + interruption_kind.replace(
                    "_", " "
                )
                if interruption_kind == "operator_abort" and self._stop_event is None:
                    self._foreground_abort_requested = True
            marker = self._state.get("manual_retry_required")
            if (
                isinstance(marker, dict)
                and marker.get("execution_id") == report.execution_id
            ):
                failure["manual_retry_required"] = True
            prior_failure = failed_executions.get(report.ticket_id)
            if (
                isinstance(prior_failure, dict)
                and prior_failure.get("interrupted") is True
            ):
                failure["interrupted_execution_id"] = prior_failure.get("execution_id")
            failed_executions = {
                **failed_executions,
                report.ticket_id: failure,
            }
        elif apply_conclusion:
            failed_executions = {
                ticket_id: metadata
                for ticket_id, metadata in failed_executions.items()
                if ticket_id != report.ticket_id
            }
        fields: dict[str, object] = {
            "handled_remote_head": product_remote_head,
            "handled_control_head": control_head,
            "handled_todo_fingerprint": todo_fingerprint,
            "failed_executions": failed_executions,
        }
        reconciliation = self._state.get("reconciliation") or {}
        if (apply_conclusion and reconciliation.get("status") == "resolving"
                and reconciliation.get("execution_id") == report.execution_id
                and reconciliation.get("worker_checkpoint") == report.workspace_head):
            fields.update(
                reconciliation={**reconciliation, "status": "resolved"},
            )
        if automatic_retry is _UNSET:
            current_retry = self._state.get("automatic_retry")
            if (
                isinstance(current_retry, dict)
                and current_retry.get("fresh_execution_id") == report.execution_id
            ):
                fields["automatic_retry"] = None
                fields["last_automatic_retry"] = {
                    **current_retry,
                    "status": "completed",
                    "completed_conclusion": report.result.conclusion,
                }
        else:
            fields["automatic_retry"] = automatic_retry
        if last_automatic_retry is not _UNSET:
            fields["last_automatic_retry"] = last_automatic_retry
        marker = self._state.get("manual_retry_required")
        if (
            isinstance(marker, dict)
            and marker.get("execution_id") == report.execution_id
        ):
            fields["manual_retry_required"] = None
        self._save_state(
            "idle",
            clear_execution=clear_execution,
            publications=(publication_facts,),
            **fields,
        )
        # Replay may have observed a reviewer commit after the exact report
        # effect, before its local acknowledgement. Now the publication row is
        # settled, acquire that interval for the newly retained subject as well.
        self._observe_review_dispositions(control_head)
        with self._snapshot_lock:
            self._published_plan = (
                ExecutionPlan("none", "failed execution requires explicit retry")
                if apply_conclusion and report.result.conclusion == "failed"
                else None
            )
            # A completed lifecycle invalidates the prior admission candidates;
            # display discovery will follow the next guarded owner observation.
            self._published_retry_candidates = None
        self._publish_service_snapshot(lifecycle="ready", worker_running=False)
        self._refresh_published_status()

    def _report_publication_facts(
        self, report: ExecutionReport, publication: LifecyclePublication,
    ) -> ReportPublication:
        """Read the exact published report tuple; never infer it from a claim."""
        admission = self._execution_admission(report.execution_id)
        if (
            report.ticket_id != admission.ticket_id
            or report.control_head != admission.admitted_control
        ):
            raise WorkflowBlockedError(
                "published report differs from its execution admission"
            )
        if (publication.apply_conclusion and report.result.conclusion != "failed"
                or report.publication_ref is not None):
            self._require_report_source(report)
        try:
            return report_publication_facts(
                self.control_worktree, report, publication.commit,
                apply_conclusion=publication.apply_conclusion,
                review_path=self.review_path, runner=self._git_runtime,
            )
        except (ExecutionProvenanceError, GitObservationError) as error:
            raise WorkflowBlockedError(str(error)) from error

    def _record_post_worker_failure(
        self,
        ticket_id: str,
        execution_id: str,
        local_head: str,
        remote_head: str,
        reason: str,
    ) -> None:
        control_head = self._execution_admission(execution_id).admitted_control
        todo_fingerprint, _todo_count = _todo_fingerprint(
            self.control_worktree, self.todo_path
        )
        failed_executions = self._state.get("failed_executions", {})
        if not isinstance(failed_executions, dict):
            failed_executions = {}
        failed_executions = {
            **failed_executions,
            ticket_id: {
                "execution_id": execution_id,
                "product_head": local_head,
                "remote_head": remote_head,
                "control_head": control_head,
                "todo_fingerprint": todo_fingerprint,
                "reason": f"post-worker dependency integrity failure: {reason}",
                "report_unavailable": True,
            },
        }
        self._save_state(
            "idle",
            handled_remote_head=remote_head,
            handled_control_head=control_head,
            handled_todo_fingerprint=todo_fingerprint,
            failed_executions=failed_executions,
        )
        self._publish_service_snapshot(lifecycle="ready", worker_running=False)
        self._refresh_published_status()

    def execution_resource_proof(self) -> ResourceProof:
        """Read-only TASK-129 snapshot, not permission for any subsequent action."""
        state = dict(self._state)
        intent = self._resource_intent(state)
        if not isinstance(intent, dict):
            return ResourceProof(
                str(self._bound_ticket_id(state) or ""),
                str(state.get("execution_id", "")), "", "unproven",
                "execution has no committed resource authorization",
            )

        def observe(repo: Path, *args: str, **kwargs):
            # In particular status must not refresh/write the Git index.
            return _git(repo, "--no-optional-locks", *args, **kwargs)

        try:
            manager = ExecutionWorkspaceManager(
                self.repo, self.execution_worktree_root,
                str(self._bound_ticket_id(state) or ""), runner=observe,
                runtime_store=self._runtime_store,
            )
            binding = ResourceBinding(manager, intent)
            if intent.get("execution_id") != state.get("execution_id"):
                raise ExecutionWorkspaceError(
                    "resource intent execution differs from runtime"
                )
            return binding.prove(
                worker_retired=state.get("execution_stage") in {
                    "post-worker", "checkpointing", "post-checkpoint", "publishing",
                    "post-publication", "lifecycle",
                },
            )
        except UnprovenResource as error:
            return ResourceProof(
                str(self._bound_ticket_id(state) or ""),
                str(state.get("execution_id", "")),
                str(intent.get("generation", "")), "unproven", str(error),
            )
        except (OSError, subprocess.SubprocessError) as error:
            return ResourceProof(
                str(self._bound_ticket_id(state) or ""),
                str(state.get("execution_id", "")),
                str(intent.get("generation", "")), "unproven",
                f"resource observation unavailable: {error}",
            )
        except (ExecutionWorkspaceError, ValueError) as error:
            return ResourceProof(
                str(self._bound_ticket_id(state) or ""),
                str(state.get("execution_id", "")),
                str(intent.get("generation", "")), "conflict", str(error),
            )

    def _require_execution_generation(self, *, clean: bool) -> None:
        self._assert_repository_owner()
        binding = self._execution_generation_binding()
        binding.require_local(clean=clean)

    def _execution_generation_binding(self) -> ResourceBinding:
        intent = self._resource_intent()
        if not isinstance(intent, dict):
            raise ExecutionWorkspaceError(
                "execution has no committed resource authorization"
            )
        if intent.get("execution_id") != self._state.get("execution_id"):
            raise ExecutionWorkspaceError("execution generation does not match runtime")
        admission = self._execution_admission()
        if self._state.get("phase") in {"agent_pending", "agent_running"}:
            cycle = self._runtime_store.open_cycle(admission.ticket_id)
            if cycle is None or cycle.cycle_id != admission.cycle_id:
                raise ExecutionWorkspaceError(
                    "execution implementation cycle is closed"
                )
        if (
            intent.get("ticket_id") != admission.ticket_id
            or intent.get("control") != admission.admitted_control
            or intent.get("ticket_blob") != admission.admitted_spec_blob
            or intent.get("base") != admission.admitted_base
        ):
            raise ExecutionWorkspaceError("resource generation differs from admission")
        manager = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root,
            admission.ticket_id, runner=self._git_runtime,
            runtime_store=self._runtime_store,
        )
        return ResourceBinding(manager, intent)

    def _prepare_execution_workspace(self, plan: ExecutionPlan) -> ExecutionWorkspace:
        admitted_binding = self._execution_generation_binding()
        if plan.ticket_id is None or plan.code is None or plan.control is None:
            raise ExecutionWorkspaceError(
                "execution plan has no complete revision binding"
            )
        self._require_retained_rework_disposition(plan.control.local_head)
        same_ticket = self._bound_ticket_id() == plan.ticket_id
        bound_base = (
            self._state.get("execution_base_head")
            if same_ticket
            and str(self._state.get("phase")) in {"agent_pending", "agent_running"}
            else None
        )
        bound_control = (
            self._execution_admission().admitted_control
            if same_ticket
            and str(self._state.get("phase"))
            in {
                "agent_pending",
                "agent_running",
            }
            else None
        )
        base_head = bound_base if isinstance(bound_base, str) else plan.code.local_head
        if isinstance(bound_control, str):
            self._adopt_validated_control_descendant(
                plan.control.local_head, plan.ticket_id, bound_control
            )
        if not isinstance(bound_base, str) and plan.code.local_head != base_head:
            raise ExecutionWorkspaceError(
                "planned code revision changed during preparation"
            )
        manager = admitted_binding.manager
        if self._state.get("execution_resource_generation") is None:
            raise ExecutionWorkspaceError(
                "historical execution has no resource generation intent; "
                "binding cannot be fabricated from matching Git state"
            )
        persisted_branch = self._state.get("execution_branch") if same_ticket else None
        persisted_path = self._state.get("execution_path") if same_ticket else None
        if isinstance(persisted_branch, str) and persisted_branch != manager.branch:
            raise ExecutionWorkspaceError(
                f"persisted execution branch {persisted_branch} does not match "
                f"expected branch {manager.branch}"
            )
        if isinstance(persisted_path, str) and Path(persisted_path) != manager.path:
            raise ExecutionWorkspaceError(
                f"persisted execution path {persisted_path} does not match "
                f"expected path {manager.path}"
            )
        rework = self._state.get("rework_provenance")
        intent = self._resource_intent()
        if intent is None:
            raise ExecutionWorkspaceError(
                "historical execution has no resource generation intent; "
                "binding cannot be fabricated from matching Git state"
            )
        elif isinstance(intent, dict):
            binding = admitted_binding
        else:
            raise ExecutionWorkspaceError("invalid resource admission intent")
        if (
            intent["execution_id"] != self._state.get("execution_id")
            or intent["base"] != base_head
            or intent["control"] != self._execution_admission().admitted_control
        ):
            raise ExecutionWorkspaceError(
                "resource intent differs from execution lineage"
            )
        previous = binding.intent.get("predecessor_execution")
        predecessor = None
        if isinstance(previous, str):
            predecessor = ResourceBinding.for_execution(manager, previous)
        from devlegate.reviewed_continuation import applies, prepare

        worker = binding.find_worker_attempt()
        if worker is not None and (worker.state in {
            WorkerAttemptState.CLOSED, WorkerAttemptState.LAUNCH_FAILED,
        } or self._runtime_store.worker_started(worker.execution_id)):
            # A rejected launch never invalidates local WIP or its installation.
            # Re-observe current custody and START instead of preparing again.
            self._require_handoff_worker_retirement(binding)
            workspace = binding.require_local(clean=False)
            if workspace.head != worker.start:
                raise ExecutionWorkspaceError("no-start execution START changed")
        elif applies(self, binding, rework):
            workspace = prepare(
                self, binding, rework, predecessor,
                validated_control=plan.control.local_head,
            )
        elif isinstance(rework, dict) and binding.intent.get("installation_attempt"):
            if (binding.installation(current=True)[2]
                    and self._runtime_store.worker_admitted(intent["execution_id"])):
                # A closed/proved-rejected launch does not undo the settled
                # installation or restore its already-released scratch candidate.
                workspace = binding.require_local(clean=True)
            else:
                workspace = ReworkTransfer(self, binding, rework).prepare()
        elif (binding.intent.get("installation_attempt")
              and isinstance(self._state.get("automatic_retry"), dict)):
            from devlegate.transfer_transaction import ZeroDeltaTransfer

            if (binding.installation(current=True)[2]
                    and self._runtime_store.worker_admitted(intent["execution_id"])):
                # Installation outlives a launch admission that never spawned.
                # Its released isolated candidate is no longer a preparation input.
                workspace = binding.require_local(clean=True)
            else:
                workspace = ZeroDeltaTransfer(
                    self, binding, self._state["automatic_retry"],
                ).prepare()
        elif binding.intent.get("installation_attempt"):
            binding.require_unlaunched_install()
            workspace = binding.require_local(clean=True)
        elif predecessor is not None:
            # Review origin is immutable context, not this generation's progress.
            # An admitted resource predecessor names the last worker generation,
            # which may be much newer than the reviewed execution.
            manager._validate_branch(base_head)
            workspace = binding.prepare_handoff(
                predecessor, require_retirement=self._require_handoff_worker_retirement,
            )
        elif isinstance(rework, dict):
            workspace = ReworkTransfer(self, binding, rework).prepare()
        else:
            workspace = binding.prepare()
        current_control = self._resolve_commit_runtime(self.control_worktree, "HEAD")
        if current_control != plan.control.local_head:
            self._adopt_validated_control_descendant(
                current_control,
                plan.ticket_id,
                str(bound_control or plan.control.local_head),
            )
        return workspace

    def _worker_return_report(self, workspace, run) -> ExecutionReport:
        binding = self._execution_generation_binding()
        return dataclasses.replace(
            build_execution_report(
                execution_id=binding.intent["execution_id"],
                ticket_id=binding.intent["ticket_id"],
                code_base_head=workspace.base_head,
                control_head=self._execution_admission().admitted_control,
                execution_branch=workspace.branch, execution_path=str(workspace.path),
                workspace_head=None, run=run,
            ),
            resource_generation=str(binding.intent["generation"]),
        )

    def _eligible_worker_interruption(self, workspace, run):
        from devlegate.provider_observation import InferenceKind
        from devlegate.worker_attempt import WorkerInterruption

        observation = run.observation
        if (not run.process_started or not run.return_observed or not run.transport_ok
                or run.report_invoked or run.claim is not None
                or run.interruption_kind is not None
                or self._state.get("execution_interruption_kind") is not None
                or self._stop_before_admission() or self._state.get("ticket_reset")
                and self._state["ticket_reset"].get("status") not in {
                    "started", "completed",
                }
                or observation.inference is None
                or observation.inference.kind not in {
                    InferenceKind.TRANSIENT, InferenceKind.TEMPORARY_ALLOWANCE,
                    InferenceKind.ALLOWANCE_EXHAUSTED,
                }
                or not observation.session_id):
            return None
        # A provider observation cannot excuse changed custody or START.
        try:
            self._require_execution_generation(clean=False)
            binding = self._execution_generation_binding()
            binding.require_current()
            worker = binding.worker_attempt()
            local = binding.require_local(clean=False)
        except (ExecutionWorkspaceError, OSError):
            # Refusing optional continuation evidence must not suppress the
            # independently observed native return. Settlement still enforces
            # exact current custody; post-worker integrity owns workspace failure.
            return None
        if (local.head != worker.start
                or workspace.head != worker.start
                or self._state.get("execution_start_head") != worker.start):
            return None
        observed_at = time.time()
        allowance = observation.inference.kind != InferenceKind.TRANSIENT
        return WorkerInterruption(
            worker.execution_id, worker.attempt, observation.session_id,
            "allowance-exhausted" if allowance else "transient", observed_at,
            observation.inference.allowance_due(observed_at) if allowance else None,
            self._runtime_store.observe()[1],
        )

    def _recover_known_worker_return(self) -> None:
        """Finish retirement of a known return without buying another execution.

        The report and native return were committed together. Neither authorizes
        signals or workspace mutation: exact independent absence and boundary
        retirement must still be obtained before ordinary checkpoint recovery.
        """
        if self._state.get("execution_stage") not in {
            "worker-launch", "worker-running", "post-worker",
        }:
            return
        binding = self._execution_generation_binding()
        worker = binding.find_worker_attempt()
        if worker is None or worker.boundary_inode is None:
            return
        binding.require_current()
        try:
            report = ExecutionReport.from_dict(
                self._state.get("pending_execution_report"),
            )
            self._report_matches_execution_binding(report)
            self._require_report_generation_identity(report, binding)
            if (report.result.process_returncode != worker.returncode
                    or not report.result.process_started
                    or report.workspace_head is not None
                    or self._state.get("execution_start_head") != worker.start):
                raise ValueError("known worker return differs from its pending report")
            identity = _worker_identity_from_value(worker.identity, worker.execution_id)
            if worker.settled:
                # Settlement may have committed before owner acknowledgement.
                # This reads historical proof and never reacquires old root/boot
                # identity as present physical mutation permission.
                self._require_handoff_worker_retirement(binding)
            else:
                self._retire_known_worker_boundary(worker)
                self._record_worker_effect(
                    binding.settle_worker, worker.launch_id,
                    WorkerAttemptState.RETIRED if identity is not None
                    else WorkerAttemptState.FAST_EXIT, worker.returncode,
                )
            self._require_execution_generation(clean=False)
            if self._runtime_store.worker_interruption(
                worker.execution_id, worker.attempt,
            ) is not None:
                self._recover_no_start()
                return
            stage = ("post-worker" if self._state.get("execution_interruption_kind")
                     else "checkpointing")
            self._save_state(
                "agent_running", execution_stage=stage, worker_identity=None,
            )
        except (
            ValueError, ContainmentError, ExecutionWorkspaceError, OSError,
        ) as error:
            raise WorkflowBlockedError(
                f"known worker return held pending retirement: {error}",
            ) from error

    def _recover_no_start(self) -> None:
        """Normalize settled native facts only; planning owns dispatch refusal.

        No workspace/containment proof or HOLD may stop ordinary control sync.
        All independent proofs are re-observed before native launch admission.
        """
        if self._state.get("phase") not in {"agent_pending", "agent_running"}:
            return
        worker = self._runtime_store.worker_attempt(
            str(self._state.get("execution_id")),
        )
        if worker is None or (worker.state not in {
            WorkerAttemptState.CLOSED, WorkerAttemptState.LAUNCH_FAILED,
        } and not (worker.settled and self._runtime_store.worker_interruption(
            worker.execution_id, worker.attempt,
        ) is not None)):
            return
        from devlegate.ticket_reset import cancelling, log_blocked, queued_for_worker

        ticket = self._bound_ticket_id()
        if cancelling(self, ticket, worker.execution_id):
            return
        if (self._runtime_store.worker_started(worker.execution_id)
                and self._state.get("execution_interruption_kind") is not None):
            return
        reset = self._state.get("ticket_reset")
        queued = queued_for_worker(self._state, reset, ticket, worker.execution_id)
        eligibility = self._runtime_store.no_start_eligibility(self._state)
        reason = (eligibility.reason or (
            "operator retry accepted; fresh admission checks pending"
            if eligibility.grant is not None else
            "exact-session continuation ready; fresh admission checks pending"
            if eligibility.session_id is not None else
            "worker did not start; one automatic launch remains "
            "after fresh admission checks"
        ))
        fields = {} if queued is None else {
            "ticket_reset": {**queued, "blocker": reason},
        }
        if (self._state.get("phase") != "agent_pending"
                or self._state.get("execution_stage") is not None
                or self._state.get("execution_start_head") != worker.start
                or self._state.get("pending_execution_report") is not None
                or fields and reset != fields["ticket_reset"]):
            self._save_state(
                "agent_pending", execution_stage=None,
                execution_start_head=worker.start, pending_execution_report=None,
                worker_identity=None, **fields,
            )
            if queued is not None:
                log_blocked(self, queued, reason, queued["blocker"])

    def _retire_known_worker_boundary(self, worker) -> None:
        """Retire the exact returned allocation without signal permission.

        A captured leader needs independent absence; a genuinely known fast
        return has no captured PID. Both require the persisted allocation stamp.
        Semantic publication and authorized discard remain separate consumers.
        """
        if worker.boundary_inode is None:
            raise ContainmentError("known worker return boundary is unavailable")
        identity = _worker_identity_from_value(worker.identity, worker.execution_id)
        if identity is not None and observe_worker_identity(
            identity, exact_leader=True,
        ) != "absent":
            raise ContainmentError("known-returned worker leader absence is unproven")
        retire = getattr(self._workers.containment_provider, "retire_empty", None)
        if retire is None:
            raise ContainmentError("known-returned boundary recovery is unavailable")
        retire(worker.launch_id, worker.launch_evidence,
               [worker.boundary_device, worker.boundary_inode])

    def _require_handoff_worker_retirement(self, predecessor: ResourceBinding) -> None:
        receipt = predecessor.worker_attempt()
        identity = _worker_identity_from_value(
            receipt.identity, predecessor.intent["execution_id"],
        )
        observation = (self._workers.observe(identity) if identity is not None
                       else self._workers.containment_provider.observe(
                           receipt.containment_id,
                       ))
        if ((not receipt.settled and receipt.launch_evidence
                != self._workers.launch_evidence(receipt.launch_id))
                or observation != "absent" or (identity is not None
                and observe_worker_identity(
                    identity, exact_leader=True,
                ) != "absent") or (identity is None and not receipt.settled)):
            raise ExecutionWorkspaceError(
                "handoff predecessor worker absence is unproven; "
                "preserve the worktree and resolve worker ownership"
            )
        if not receipt.settled:
            self._record_worker_effect(predecessor.record_worker_retirement)

    def _adopt_validated_control_descendant(
        self, candidate: str, ticket_id: str, admitted_control: str
    ) -> None:
        """Adopt a proven-safe planning observation without rewriting admission.

        A pending execution owns an immutable control revision for its report and
        lifecycle proof.  A later control fast-forward is only an observation
        until the selected ticket and its runnable prerequisites are revalidated.
        """
        if candidate == admitted_control:
            return
        try:
            descendant = is_ancestor(
                self.control_worktree,
                admitted_control,
                candidate,
                runner=self._git_runtime,
            )
        except GitAncestryError as error:
            raise ExecutionWorkspaceError(
                "control revision changed and ancestry cannot be proven "
                "during preparation"
            ) from error
        if not descendant:
            raise ExecutionWorkspaceError(
                "control history diverged from the execution admission generation; "
                "per-execution reconciliation is required"
            )
        reason = self._control_descendant_adoption_error(candidate, ticket_id)
        if reason is not None:
            raise ExecutionWorkspaceError(reason)
        # Persist the adoption before any worker launch.  Replay repeats this
        # proof against the immutable admitted_control rather than trusting the
        # mutable observation.
        self._save_state(
            "agent_pending",
            control_head=candidate,
        )

    def _control_descendant_adoption_error(
        self, candidate: str, ticket_id: str, ticket_store: TicketStore | None = None,
    ) -> str | None:
        """Return the ticket-level proof failure for a control observation."""
        if ticket_store is None:
            try:
                ticket_store = self._ticket_store(head=candidate, require_clean=True)
            except WorkflowBlockedError:
                return "updated control revision cannot be validated for this execution"
        ticket = ticket_store.by_id.get(ticket_id)
        admitted = self._admitted_ticket()
        if (
            ticket is None
            or ticket.state != "todo"
            or ticket not in ticket_store.runnable
            or ticket.body != admitted.body
            or ticket.title != admitted.title
            or ticket.depends_on != admitted.depends_on
        ):
            return (
                "control descendant changed execution ticket eligibility; "
                "per-execution reconciliation is required"
            )
        return None

    def _receipt_code_pin(self, binding, reference, head, *, retiring=False):
        try:
            create_pin(binding, reference, head, retiring=retiring)
        except (EvidenceError, ExecutionWorkspaceError, OSError) as error:
            raise WorkflowBlockedError(
                f"code pin ownership refused: {error}"
            ) from error

    def _prepare_worker_revisions(
        self, resources: ExitStack, workspace: ExecutionWorkspace, rework,
        worker_authorized,
    ) -> RevisionChannel | None:
        if not hasattr(socket, "SO_PEERCRED"):
            return None
        # Resumed history needs independent checkpoint provenance; do not mistake
        # Git parents or replay commits for worker sessions.
        namespace = None
        git_dir = common_dir = None
        try:
            binding = self._execution_generation_binding()
            git_dir = binding._validate_local_identity()
            common_dir = Path(str(binding.intent["common"]))
            prior = ExecutionReportStore(self.control_worktree).list(
                workspace.ticket_id,
            )
            reopening = self._ticket_reopening(
                binding.intent["control"], workspace.ticket_id,
            )
            if reopening:
                prior = [report for report in prior if reopening.includes(
                    self.control_worktree, report.control_head,
                    runner=self._git_runtime,
                )]
            if isinstance(rework, dict):
                previous = rework.get("previous_execution_id")
                checkpoint = rework.get("previous_report_checkpoint")
                matched = [r for r in prior if r.execution_id == previous]
                if (len(matched) != 1
                        or matched[0].workspace_head != checkpoint
                        or matched[0].code_base_head != rework.get("previous_base_head")
                        or rework.get("admitted_base_head") != workspace.base_head):
                    raise RevisionUnavailable("rework provenance unavailable")
            reconciliation = self._state.get("reconciliation")
            reconciled_replay = (
                isinstance(reconciliation, dict)
                and reconciliation.get("status") == "resolved"
                and reconciliation.get("resolution") == "update-base"
                and reconciliation.get("ticket_id") == workspace.ticket_id
                and reconciliation.get("effective_base") == workspace.base_head
                and reconciliation.get("worker_checkpoint") == workspace.head
            )
            displaced = None
            if reconciled_replay:
                previous = reconciliation.get("execution_id")
                original_base = reconciliation.get("original_base")
                if isinstance(previous, str) and isinstance(original_base, str):
                    reference = self._reconciliation_evidence_ref(
                        workspace.ticket_id, previous,
                    )
                    if reference == reconciliation.get("displaced_evidence_ref"):
                        original = self._resolve_commit_runtime(self.repo, reference)
                        if original == reconciliation.get("displaced_checkpoint"):
                            displaced = (previous, Checkpoint(original, original_base))
            if displaced is None:
                previous = binding.intent.get("predecessor_execution")
                formation = (self._runtime_store.formation(previous)
                             if isinstance(previous, str) else None)
                if (formation is not None and formation.purpose == "force"
                        and formation.stage == "completed"
                        and formation.after == workspace.head
                        and formation.base == workspace.base_head):
                    from devlegate.abandonment_evidence import EvidenceError
                    from devlegate.abandonment_refs import require_pin

                    predecessor = ResourceBinding.for_execution(
                        binding.manager, previous,
                    )
                    try:
                        require_pin(predecessor, {
                            "location": "local", "head": formation.after,
                            "ref": (f"refs/devlegate/recovery/force-retry/"
                                    f"{workspace.ticket_id}/{previous}"),
                        })
                    except EvidenceError as error:
                        raise RevisionUnavailable(str(error)) from error
                    displaced = (previous, Checkpoint(formation.after, formation.base))
            sources = {}
            report_only = set()
            for report in prior:
                publication = self._runtime_store.publication(report.execution_id)
                if (publication is None
                        or publication.checkpoint != report.workspace_head
                        or publication.code_base_head != report.code_base_head
                        or publication.control_head != report.control_head):
                    raise RevisionUnavailable("historical report attribution differs")
                source = self._runtime_store.execution_source(report.execution_id)
                if (publication.publication_kind == "report-only"
                        and source is None):
                    # Report-only is a lifecycle classification: a disconnected
                    # worker can still have a real published checkpoint. Only
                    # source-less historical reports are not checkpoints.
                    report_only.add(report.execution_id)
                else:
                    sources[report.execution_id] = self._require_report_source(report)
            namespace = published_checkpoint_history(
                workspace.path, self.control_worktree, workspace.base_head,
                workspace.head, prior, workspace.ticket_id, workspace.branch,
                allow_replay=reconciled_replay or isinstance(rework, dict),
                displaced_checkpoint=displaced,
                after_control=reopening.previous if reopening else None,
                sources=sources, report_only=frozenset(report_only),
            )
        except (
            ExecutionReportError, ExecutionWorkspaceError, GitAncestryError,
            GitObservationError, RevisionUnavailable, WorkflowBlockedError, OSError,
        ):
            pass  # Unprovable history stays unavailable.
        try:
            root = resources.enter_context(tempfile.TemporaryDirectory(
                prefix="devlegate-explorer-", ignore_cleanup_errors=True,
            ))
            return resources.enter_context(RevisionChannel(
                Path(root) / "read.sock", namespace, worker_authorized,
                workspace.path, git_dir=git_dir, common_dir=common_dir,
            ))
        except OSError:
            return None  # Optional read access is not a workflow admission gate.

    def _record_prompt_delivery(
        self, artifact: Path, execution_id: str, prompt_digest: str
    ) -> None:
        """Record successful stdin delivery separately from diagnostic I/O."""
        try:
            mark_worker_prompt_sent(artifact)
        except (OSError, ValueError):
            _log(
                "worker prompt diagnostic update failed after successful delivery: "
                f"execution={execution_id}"
            )
        else:
            _log(f"worker prompt sent: execution={execution_id} sha256={prompt_digest}")

    def _ticket_reopening(self, head: str, ticket_id: str) -> Reopening | None:
        try:
            return latest_reopening(
                self.control_worktree, head, self._workflow_paths(), ticket_id,
                runner=self._git_runtime,
            )
        except (TicketError, GitObservationError) as error:
            raise WorkflowBlockedError(str(error)) from error

    def _prepare_reopened_ticket(
        self, ticket_id: str, head: str, reopening: Reopening,
        *, reset_admission: bool = False,
    ) -> None:
        """Settle retained prior integration resources before a fresh admission."""
        self._assert_repository_owner()
        state = self._state
        if state["phase"] != "idle" or state.get("worker_identity") is not None:
            raise WorkflowBlockedError("reopening requires an idle execution owner")

        def historical(control: object) -> bool:
            return isinstance(control, str) and self._is_ancestor_runtime(
                self.control_worktree, control, reopening.previous,
            )

        old_execution = (
            self._bound_ticket_id(state) == ticket_id
            and historical(self._execution_admission().admitted_control)
        )
        failed = state.get("failed_executions", {})
        failure = failed.get(ticket_id)
        if not old_execution and self._bound_ticket_id(state) == ticket_id:
            return  # Current-cycle continuation owns the namespace.
        # Runtime can describe a different ticket after a restart or other work.
        # A current-cycle report is also sufficient to leave its resources alone.
        reports = ExecutionReportStore(self.control_worktree).list(ticket_id)
        if any(reopening.includes(
            self.control_worktree, report.control_head, runner=self._git_runtime,
        ) for report in reports):
            return
        manager = self.recovery_workspace_manager(ticket_id)
        registrations = manager._registrations()
        retirement = state.get("execution_ref_retirement")
        reconciliation = state.get("reconciliation")
        resolved = (
            isinstance(reconciliation, dict)
            and reconciliation.get("status") == "resolved"
            and reconciliation.get("ticket_id") == ticket_id
            and historical(reconciliation.get("control_head"))
        )
        retained = (
            manager.path.exists() or manager.path.is_symlink()
            or manager.path.resolve() in registrations
            or any(item.get("branch") == manager.branch
                   for item in registrations.values())
            or self._resolve_commit_runtime(self.repo, f"refs/heads/{manager.branch}")
            is not None or self._observe_remote_head(manager.branch) is not None
            or (isinstance(retirement, dict)
                and retirement.get("branch") == manager.branch)
        )
        cycle = self._runtime_store.open_cycle(ticket_id)
        prior_cycle = cycle is not None and historical(cycle.admitted_control)
        if retained or resolved or prior_cycle:
            integration = self._find_accepted_integration_commit(
                ticket_id, historical_head=reopening.previous,
            )
            if integration is None:
                raise WorkflowBlockedError("previous cycle integration is not proven")
            if resolved and not self._is_ancestor_runtime(
                self.control_worktree, reconciliation["control_head"], integration,
            ):
                raise WorkflowBlockedError("resolved prior integration is not proven")
        if prior_cycle:
            settled_report = self._accepted_execution_report(
                ticket_id, evidence_head=integration, historical=True,
            )
            if self._execution_admission(settled_report.execution_id).cycle_id != (
                cycle.cycle_id
            ):
                raise WorkflowBlockedError("previous integration cycle differs")
            with self._state_write_lock:
                if reset_admission:
                    self._require_fresh_reset_admission()
                self._save_state(
                    "idle", close_cycles=(settled_report.execution_id,),
                )
        if retained:
            report = self._accepted_execution_report(
                ticket_id, evidence_head=integration, historical=True,
                cleanup_head=(retirement.get("expected_head")
                              if isinstance(retirement, dict)
                              and retirement.get("branch") == manager.branch else None),
            )
            with self._state_write_lock:
                if reset_admission:
                    self._require_fresh_reset_admission()
                self._retire_integrated_workspace(
                    ticket_id, report, integration, reopening=reopening,
                    before_fresh_effect=(self._require_fresh_reset_admission
                                         if reset_admission else None),
                )
        self._ticket_store(head=head, require_clean=True)
        fields = {}
        if isinstance(failure, dict) and historical(failure.get("control_head")):
            fields["failed_executions"] = {
                key: value for key, value in failed.items() if key != ticket_id
            }
            manual = state.get("manual_retry_required")
            if isinstance(manual, dict) and manual.get("execution_id") == failure.get(
                "execution_id"
            ):
                fields["manual_retry_required"] = None
        if old_execution:
            fields["rework_provenance"] = None
        if resolved:
            fields["reconciliation"] = None
        if fields:
            with self._state_write_lock:
                if reset_admission:
                    self._require_fresh_reset_admission()
                self._save_state("idle", clear_execution=old_execution, **fields)

    def _published_report(
        self, execution_id: str,
    ) -> tuple[ReportPublication, ExecutionReport]:
        """Reconstruct one report from its retained exact publication blob."""
        try:
            publication = self._runtime_store.publication(execution_id)
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error
        if publication is None:
            raise WorkflowBlockedError(
                f"execution {execution_id} has no retained report publication"
            )
        try:
            report = retained_report(
                self.control_worktree, publication,
                self._execution_admission(publication.execution_id),
                runner=self._git_runtime,
            )
        except (GitObservationError, ExecutionProvenanceError) as error:
            raise WorkflowBlockedError(
                str(error)
            ) from error
        if (publication.publication_kind == "review"
                or report.publication_ref is not None):
            self._require_report_source(report)
        return publication, report

    def _latest_reviewed_rework_report(
        self, ticket_id: str, *, reopening: Reopening | None = None,
    ) -> tuple[str, ExecutionReport] | None:
        """Return only the newest exact normal lifecycle report for this ticket.

        Executions are ordered by chronological admission, never by report
        filename, timestamp or checkpoint. A newer failed or report-only
        publication must not fall back to an older review generation.
        """
        from devlegate.ticket_reset import report_is_discarded

        try:
            publications = self._runtime_store.live_publications(ticket_id)
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(
                "cannot read reviewed execution publications"
            ) from error
        failed_execution: ExecutionReport | None = None
        for publication in publications:
            _publication, report = self._published_report(publication.execution_id)
            if report_is_discarded(self, report):
                continue
            if reopening:
                if not self._is_ancestor_runtime(
                    self.control_worktree,
                    reopening.previous,
                    publication.publication_commit,
                ):
                    # This publication predates the reopening's boundary.
                    continue
                if not reopening.includes(
                    self.control_worktree, report.control_head,
                    runner=self._git_runtime,
                ):
                    raise WorkflowBlockedError("review evidence crosses a reopening")
            # Failed transport attempts are not completed worker generations.
            # A valid worker claim can still be reviewed after a no-op result.
            if (
                not report.result.egress_ok
                or report.result.transport_error is not None
            ):
                failed_execution = report
                continue
            if failed_execution is not None:
                raise WorkflowBlockedError(
                    "a failed execution follows an earlier potentially reviewed "
                    f"generation (failed execution {failed_execution.execution_id}"
                    ", "
                    f"earlier execution {report.execution_id}); preserve both "
                    "checkpoints, worktrees, refs and execution evidence until "
                    "their continuation ownership is proven"
                )
            if publication.publication_kind != "review":
                raise WorkflowBlockedError(
                    "newest completed execution report lacks exact lifecycle "
                    "provenance"
                )
            return publication.publication_commit, report
        return None

    def _advance_review_disposition(
        self, stored: ReviewDisposition, *, ticket_id: str, control_head: str,
    ) -> ReviewDisposition | None:
        """Advance typed applicability over the unobserved control interval.

        ``None`` means the decision cannot be proved applicable at this head:
        a merge, missing chain link, damaged artifact, conflicting move or
        unknown history.  An earlier successful boundary is never treated as
        covering the new interval.
        """
        try:
            return advance_review_disposition(
                self.control_worktree, stored, ticket_id, control_head,
                workflow_paths=self._workflow_paths(), runner=self._git_runtime,
            )
        except GitObservationError as error:
            raise WorkflowBlockedError(
                "cannot verify review applicability interval"
            ) from error

    def _observe_review_dispositions(self, head: str) -> None:
        """Acquire and advance review relations at one verified control head.

        This is the owner synchronization boundary: a new external decision is
        read once from its exact publication origin, and a retained decision
        advances only across proved intervals.  Failure leaves the earlier
        verified boundary intact; consumers recheck applicability before use
        rather than treating this observation as a grant.
        """
        try:
            subjects = self._runtime_store.live_review_subjects()
        except RuntimeStoreError as error:
            _log(f"live review disposition observation unavailable: {error}")
            return
        for ticket_id, publication, stored in subjects:
            try:
                if stored is None:
                    if publication.publication_kind != "review":
                        continue
                    advanced = self._acquire_review_disposition(
                        ticket_id, publication, head,
                    )
                else:
                    if stored.verified_through == head:
                        continue
                    advanced = self._advance_review_disposition(
                        stored, ticket_id=ticket_id, control_head=head,
                    )
            except (WorkflowBlockedError, ReviewProvenanceError,
                    RuntimeStoreError) as error:
                _log(
                    "live review disposition retention blocked: "
                    f"{ticket_id}: {error}"
                )
                continue
            if advanced is None or advanced == stored:
                continue
            try:
                self._retain_review_progress(disposition=advanced)
            except RuntimeStoreError as error:
                _log(
                    "live review disposition update unavailable: "
                    f"{ticket_id}: {error}"
                )
                return

    def _retain_review_progress(
        self, *, disposition: ReviewDisposition | None = None,
        observation: tuple[str, str, str] | None = None,
    ) -> None:
        """Settle acquired facts with the unchanged coordinator under owner CAS.

        Git acquisition precedes this write transaction. No phase normalization
        may discard pending effect evidence merely because observation advanced.
        """
        with self._state_write_lock:
            if self._state_write_uncertain:
                raise RuntimeStoreError(
                    "runtime state write outcome uncertain; restart required"
                )
            try:
                persisted, revision = self._runtime_store.observe()
                if persisted != self._state:
                    raise RuntimeStoreError(
                        "runtime state changed before review observation settlement"
                    )
                self._runtime_store.replace(
                    self._state, expected_revision=revision,
                    dispositions=() if disposition is None else (disposition,),
                    review_observation=observation,
                )
            except Exception:
                self._state_write_uncertain = True
                raise

    def _retain_candidate_progress(self, update, source) -> None:
        """Commit native publication boundaries through the actual owner CAS."""
        self._assert_repository_owner()
        with self._state_write_lock:
            if self._state_write_uncertain:
                raise RuntimeStoreError(
                    "runtime state write outcome uncertain; restart required"
                )
            try:
                persisted, revision = self._runtime_store.observe()
                if persisted != self._state:
                    raise RuntimeStoreError(
                        "runtime state changed before candidate settlement"
                    )
                self._runtime_store.advance_candidate(
                    self._state, update, source=source, expected_revision=revision,
                )
            except Exception:
                self._state_write_uncertain = True
                raise

    def _checkpoint_candidates(self):
        from devlegate.checkpoint_candidate import CheckpointCandidate

        return CheckpointCandidate(
            self.repo, self._runtime_store, runner=self._git_runtime,
            require_owner=self._assert_repository_owner,
            commit=self._retain_candidate_progress,
        )

    def _require_report_source(self, report, *, available=False):
        """Bind committed locator to native attribution, never a work-ref fallback."""
        from devlegate.checkpoint_candidate import publication_address

        source = self._runtime_store.execution_source(report.execution_id)
        if (source is None or source.checkpoint != report.workspace_head
                or source.effective_base != report.code_base_head):
            raise WorkflowBlockedError(
                "report has no exact retained publication source",
            )
        resource = self._runtime_store.resource_for_execution(
            report.execution_id,
        ).authorization
        if (report.resource_generation != resource.generation
                or f"refs/heads/{report.execution_branch}" != resource.local_ref
                or report.execution_path != resource.worktree_path):
            raise WorkflowBlockedError(
                "accepted report workspace differs from admission",
            )
        if available and resource.remote_name != self.remote_name:
            raise WorkflowBlockedError("publication remote differs from admission")
        if source.candidate_execution is not None:
            candidate = self._runtime_store.candidate(source.candidate_execution)
            if candidate is None or not candidate.confirmed:
                raise WorkflowBlockedError("report candidate creation is unconfirmed")
            ref = candidate.ref
            if available:
                try:
                    self._checkpoint_candidates().require_available(
                        source.candidate_execution,
                    )
                except (RuntimeStoreError, GitObservationError) as error:
                    raise WorkflowBlockedError(str(error)) from error
        else:
            ref = source.product_ref
            if available:
                if ref != f"refs/heads/{self.remote_branch}":
                    raise WorkflowBlockedError(
                        "product source differs from configured product ref",
                    )
                try:
                    self._checkpoint_candidates().require_product(
                        report.execution_id, source.checkpoint,
                        source.effective_base, ref,
                    )
                except (RuntimeStoreError, GitObservationError) as error:
                    raise WorkflowBlockedError(str(error)) from error
        if (report.publication_remote != publication_address(resource.remote_endpoint)
                or report.publication_ref != ref):
            raise WorkflowBlockedError(
                "report publication locator differs from admission",
            )
        return source

    def _publish_checkpoint_report(self, report: ExecutionReport) -> ExecutionReport:
        """One publication authority for normal execution and observe-first replay."""
        from devlegate.checkpoint_candidate import publication_address

        binding = self._require_checkpoint_authority(report)
        address = publication_address(binding.intent["remote_urls"][0])
        head = report.workspace_head
        assert head is not None
        candidates = self._checkpoint_candidates()

        def require_checkpoint():
            self._require_checkpoint_authority(report)

        source = self._runtime_store.execution_source(report.execution_id)
        product_ref = f"refs/heads/{self.remote_branch}"
        previous = self._runtime_store.live_publications(
            report.ticket_id, newest_only=True,
        ) if source is None else ()
        # A product-only source can enter ordinary REWORK when mandatory project
        # validation needs its own stable push/dispatch ref. Preserve H and form
        # a distinct execution/report; do not loop through product-only no-ops.
        previous_product_source = (
            self._runtime_store.execution_source(previous[0].execution_id)
            if previous and previous[0].publication_kind == "review" else None
        )
        # Record availability, never a successful project-validation verdict.
        in_product = False
        if source is None or source.product_ref is not None:
            product = candidates.product_tip(report.execution_id, product_ref)
            try:
                in_product = product is not None and (head == product or is_ancestor(
                    self.repo, head, product, runner=candidates._history,
                ))
            except GitAncestryError as error:
                raise WorkflowBlockedError(
                    "canonical product ancestry is UNKNOWN",
                ) from error
        # A committed candidate intent already fixes this execution's source.
        # Settle that effect before product-drift reconciliation, even when the
        # independently advanced product tip is not present in the local ODB yet.
        if ((source is None and in_product and (
            previous_product_source is None
            or previous_product_source.product_ref is None
        ))
                or (source is not None and source.product_ref is not None)):
            candidates.product_source(
                report.execution_id, head, report.code_base_head, product_ref,
                require_checkpoint=require_checkpoint,
                require_validation=lambda: None,
            )
            ref = product_ref
        else:
            # Reuse only an exact already-published review source in this cycle.
            # It remains a distinct execution/report/review subject, and offers
            # the prior validation attribution for independent reviewer assessment.
            reused = False
            if source is None:
                if previous and (
                    previous[0].publication_kind == "review"
                    and previous[0].checkpoint == head
                    and previous[0].code_base_head == report.code_base_head
                ):
                    publication, prior_report = self._published_report(
                        previous[0].execution_id,
                    )
                    prior_source = self._require_report_source(prior_report)
                    if prior_source.candidate_execution is not None:
                        source = candidates.reuse(
                            report.execution_id, prior_source.candidate_execution,
                            head, report.code_base_head,
                            validation_execution=publication.execution_id,
                            require_validation=lambda: self._require_report_source(
                                prior_report,
                            ),
                            require_checkpoint=require_checkpoint,
                        )
                        reused = True
            if source is None or source.candidate_execution == report.execution_id:
                candidate = candidates.publish(
                    report.execution_id, head, report.code_base_head,
                    require_checkpoint=require_checkpoint,
                    require_local_source=lambda: (
                        binding.require_checkpoint_for_publication(head)
                    ),
                )
            else:
                # reuse just observed availability and committed only the new
                # immutable attribution. An existing source after returned
                # authority still needs its independent current observation.
                candidate = (self._runtime_store.candidate(source.candidate_execution)
                             if reused else candidates.require_available(
                                 source.candidate_execution,
                             ))
                assert candidate is not None
            ref = candidate.ref
        report = dataclasses.replace(
            report, publication_remote=address,
            publication_ref=ref,
        )
        # publish/reuse/product_source above proved native availability. This
        # uninterrupted final step checks the report locator and owner relation;
        # it introduces no new external effect or returned authority.
        self._require_report_source(report)
        return report

    def _acquire_review_disposition(
        self, ticket_id: str, publication: ReportPublication, control_head: str,
    ) -> ReviewDisposition | None:
        """Read one actual external decision from its exact publication origin.

        Returns ``None`` while no decision has been observed yet.  Invalid or
        conflicting history raises instead of being retained as pending.
        """
        reviewed = publication.reviewed_spec_blob
        if reviewed is None or publication.publication_kind != "review":
            return None
        origin = publication.publication_commit
        execution_id = publication.execution_id
        try:
            observed_before = self._runtime_store.review_observation(execution_id)
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error
        if observed_before is not None:
            boundary, current_review = observed_before
        else:
            boundary, current_review = origin, reviewed
        if boundary == control_head:
            return None
        try:
            interval = review_interval(
                self.control_worktree, boundary, control_head,
                disposition_paths(self._workflow_paths(), ticket_id, execution_id),
                runner=self._git_runtime,
            )
            if interval is None:
                raise ReviewProvenanceError(
                    "review disposition history is not a linear first-parent chain"
                )
        except GitObservationError as error:
            raise ReviewProvenanceError(
                "cannot inspect review disposition history"
            ) from error
        if not interval:
            self._retain_review_progress(
                observation=(execution_id, control_head, current_review),
            )
            return None
        _publication, report = self._published_report(execution_id)
        if report.ticket_id != ticket_id:
            raise ReviewProvenanceError(
                "review publication names another ticket"
            )
        try:
            progress, current_review = acquire_review_interval(
                self.control_worktree, report, reviewed, current_review, interval,
                control_head, workflow_paths=self._workflow_paths(),
                admitted_spec=self._execution_admission(execution_id).admitted_spec_blob,
                runner=self._git_runtime,
            )
        except GitObservationError as error:
            raise ReviewProvenanceError(
                "cannot inspect review disposition history"
            ) from error
        if progress is None:
            self._retain_review_progress(
                observation=(execution_id, control_head, current_review),
            )
            return None
        return progress

    def _acquire_live_disposition(
        self, ticket_id: str, execution_id: str, control_head: str,
    ) -> ReviewDisposition | None:
        """Retry exact acquisition when synchronization could not retain it.

        This is the same publication-anchored acquisition used at the owner
        synchronization boundary, never a report-history reconstruction.
        """
        try:
            publication = self._runtime_store.publication(execution_id)
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error
        if publication is None or publication.publication_kind != "review":
            return None
        acquired = self._acquire_review_disposition(
            ticket_id, publication, control_head,
        )
        if acquired is not None:
            try:
                self._retain_review_progress(disposition=acquired)
            except RuntimeStoreError as error:
                raise WorkflowBlockedError(str(error)) from error
        return acquired

    def _applicable_disposition(
        self, stored: ReviewDisposition, *, ticket_id: str, control_head: str,
        allowed: frozenset[str],
    ) -> ReviewDisposition:
        """Require a retained decision to be proved applicable at this head."""
        if self._state_write_uncertain:
            raise WorkflowBlockedError(
                "runtime state write outcome uncertain; restart required"
            )
        advanced = self._advance_review_disposition(
            stored, ticket_id=ticket_id, control_head=control_head,
        )
        if advanced is None:
            raise WorkflowBlockedError(
                f"review disposition for {ticket_id} is not applicable at the "
                "observed control head"
            )
        if advanced.applicability not in allowed:
            raise WorkflowBlockedError(
                f"review disposition for {ticket_id} is "
                f"{advanced.applicability}, not usable for this continuation"
            )
        if advanced != stored:
            try:
                self._retain_review_progress(disposition=advanced)
            except RuntimeStoreError as error:
                raise WorkflowBlockedError(str(error)) from error
        return advanced

    def _reuse_rework_disposition(
        self,
        previous: ExecutionReport,
        *,
        reviewed_blob: str,
        current_blob: str,
        amended: bool,
        control_head: str,
    ) -> tuple[ReviewDisposition, ReviewBinding] | None:
        """Reuse one retained REWORK decision at the current boundary."""
        try:
            stored = self._runtime_store.disposition(previous.execution_id)
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error
        if stored is None:
            stored = self._acquire_live_disposition(
                previous.ticket_id, previous.execution_id, control_head,
            )
        if stored is None or stored.disposition != "rework":
            return None
        advanced = self._applicable_disposition(
            stored, ticket_id=previous.ticket_id, control_head=control_head,
            allowed=frozenset({"applicable", "promoted", "amended"}),
        )
        if (
            advanced.reviewed_spec_blob != reviewed_blob
            or advanced.current_spec_blob != current_blob
            or amended
            != (advanced.current_spec_blob != advanced.reviewed_spec_blob)
            or advanced.artifact_publication is None
            or advanced.artifact_blob is None
        ):
            return None
        try:
            binding = retained_rework_binding(
                self.control_worktree, advanced, previous.ticket_id,
                runner=self._git_runtime,
            )
        except GitObservationError as error:
            raise WorkflowBlockedError(
                "cannot read retained review artifact"
            ) from error
        return None if binding is None else (advanced, binding)

    def _require_retained_rework_disposition(self, control_head: str) -> None:
        """Pending transfer/retry keeps its consumed decision, not just its text.

        The serialized review remains independent consumed prompt/transfer input.
        It cannot substitute for the publication and decision that authorized it.
        """
        rework = self._state.get("rework_provenance")
        if not isinstance(rework, dict):
            return
        execution_id = rework.get("previous_execution_id")
        if not isinstance(execution_id, str):
            raise WorkflowBlockedError("pending rework has no reviewed execution")
        publication = self._runtime_store.publication(execution_id)
        if publication is None:
            raise WorkflowBlockedError("pending rework has no retained publication")
        stored = self._runtime_store.disposition(execution_id)
        if stored is None or stored.disposition != "rework":
            raise WorkflowBlockedError("pending rework has no exact REWORK relation")
        current = self._execution_admission()
        original = self._execution_admission(execution_id)
        if (
            original.cycle_id != current.cycle_id
            or publication.reviewed_spec_blob != stored.reviewed_spec_blob
            or publication.checkpoint != rework.get("previous_report_checkpoint")
            or publication.control_head != rework.get("previous_control_head")
        ):
            raise WorkflowBlockedError("pending rework subject differs from admission")
        stored = self._applicable_disposition(
            stored, ticket_id=original.ticket_id, control_head=control_head,
            allowed=frozenset({"applicable", "promoted", "amended"}),
        )
        try:
            require_consumed_review(
                self.control_worktree, stored, rework.get("review"),
                ticket_id=original.ticket_id, checkpoint=publication.checkpoint,
                control_head=publication.control_head,
                current_spec=current.admitted_spec_blob, runner=self._git_runtime,
            )
        except (ReviewProvenanceError, GitObservationError) as error:
            raise WorkflowBlockedError(str(error)) from error

    def _publish_execution_branch(
        self,
        workspace: ExecutionWorkspace,
        checkpoint_head: str,
    ) -> None:
        self._assert_repository_owner()
        # An already admitted execution must drain its checkpoint publication.
        # Other callers must not begin publication after shutdown is requested.
        if self._stop_requested():
            state = getattr(self, "_state", {})
            if (
                state.get("phase") != "agent_running"
                or state.get("execution_branch") != workspace.branch
            ):
                raise ShutdownInterrupted
        pending = self._state.get("pending_execution_report")
        if not isinstance(pending, dict):
            raise WorkflowBlockedError(
                "checkpoint publication lacks exact pending report",
            )
        report = ExecutionReport.from_dict(pending)
        if (report.execution_branch != workspace.branch
                or report.workspace_head != checkpoint_head):
            raise DevlegateError("publication workspace/checkpoint differs from report")
        try:
            report = self._publish_checkpoint_report(report)
        except (RuntimeStoreError, GitObservationError) as error:
            raise WorkflowBlockedError(str(error)) from error
        self._save_state(
            "agent_running", pending_execution_report=report.as_dict(),
        )

    def _observe_remote_head(self, branch: str) -> str | None:
        """Fresh canonical/pin observation or foreign work-branch screening.

        A remote work branch is never a publication subject or owned resource.
        """
        ref = branch if branch.startswith("refs/") else f"refs/heads/{branch}"
        try:
            return remote_ref(
                self.repo,
                self.remote_name,
                ref,
                runner=self._git_runtime,
            )
        except GitObservationError as error:
            raise DevlegateError(str(error)) from error

    def _accepted_execution_report(
        self, ticket_id: str, *, cleanup_head: str | None = None,
        evidence_head: str = "HEAD", historical: bool = False,
    ) -> ExecutionReport:
        if not historical:
            stored = self._stored_accepted_disposition(ticket_id)
            if stored is None:
                head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
                publications = (
                    self._runtime_store.live_publications(ticket_id, newest_only=True)
                    if head is not None else ()
                )
                if publications:
                    try:
                        self._acquire_live_disposition(
                            ticket_id, publications[0].execution_id, head,
                        )
                    except ReviewProvenanceError as error:
                        raise WorkflowBlockedError(str(error)) from error
                    stored = self._stored_accepted_disposition(ticket_id)
            if stored is None:
                raise WorkflowBlockedError(
                    f"accepted ticket {ticket_id} has no live ACCEPT relation"
                )
            return self._accepted_report_from_disposition(
                stored, ticket_id, cleanup_head=cleanup_head,
            )
        retained = self._settled_accepted_report(
            ticket_id, evidence_head=evidence_head, cleanup_head=cleanup_head,
        )
        if retained is not None:
            return retained
        root = self.control_worktree / "executions" / ticket_id
        if not root.is_dir() or root.is_symlink():
            raise WorkflowBlockedError(
                f"accepted ticket {ticket_id} has no durable execution evidence"
            )
        try:
            reports = [
                report
                for report in ExecutionReportStore(self.control_worktree).list(
                    ticket_id
                )
                if report.result.conclusion != "failed"
            ]
        except ExecutionReportError as error:
            raise WorkflowBlockedError(
                f"malformed execution evidence for accepted ticket {ticket_id}"
            ) from error
        accepted_revision = file_history_commit(
            self.control_worktree,
            evidence_head,
            f"{self.accepted_path}/{ticket_id}.md",
            runner=self._git_runtime,
        )
        if accepted_revision is None:
            raise WorkflowBlockedError("accepted ticket transition is unavailable")
        accepted_path = f"{self.accepted_path}/{ticket_id}.md"
        if (
            read_path(
                self.control_worktree,
                accepted_revision,
                accepted_path,
                runner=self._git_runtime,
            )
            is None
        ):
            previous = parent_commit(
                self.control_worktree, accepted_revision, runner=self._git_runtime
            )
            if previous is None:
                raise WorkflowBlockedError(
                    "accepted ticket transition parent is unavailable"
                )
            accepted_revision = previous
        parent = parent_commit(
            self.control_worktree, accepted_revision, runner=self._git_runtime
        )
        if parent is None:
            raise WorkflowBlockedError(
                "accepted ticket transition parent is unavailable"
            )
        try:
            report = resolve_accepted_execution_report(
                self.control_worktree,
                accepted_revision,
                parent,
                reports,
                todo_path=self.todo_path,
                review_path=self.review_path,
                accepted_path=self.accepted_path,
                runner=self._git_runtime,
            )
        except ExecutionProvenanceError as error:
            raise WorkflowBlockedError(str(error)) from error
        self._require_accepted_report_ref(report, cleanup_head=cleanup_head)
        reopening = self._ticket_reopening(evidence_head, ticket_id)
        if reopening and not reopening.includes(
            self.control_worktree, report.control_head, runner=self._git_runtime,
        ):
            raise WorkflowBlockedError("accepted execution predates the reopening")
        checkpoint = report.workspace_head
        assert checkpoint is not None
        if not all(
            len(value) == 40 and all(c in "0123456789abcdef" for c in value.lower())
            for value in (
                checkpoint,
                report.code_base_head,
                report.control_head,
            )
        ):
            raise WorkflowBlockedError(
                "accepted execution evidence has invalid Git identity"
            )
        if self._runtime_store.find_execution(report.execution_id) is not None:
            raise WorkflowBlockedError(
                "retained execution has no exact settled publication subject; "
                "historical discovery cannot replace its relations"
            )
        return report

    def _settled_accepted_report(
        self, ticket_id: str, *, evidence_head: str, cleanup_head: str | None,
    ) -> ExecutionReport | None:
        """Use an exact DONE effect's subject for retained-cycle cleanup.

        Only genuinely pre-admission settled history uses the historical report
        resolver. A known admission with missing publication/decision refuses;
        it cannot be reclassified as legacy evidence.
        """
        integration = self._find_accepted_integration_commit(
            ticket_id,
            historical_head=None if evidence_head == "HEAD" else evidence_head,
        )
        if integration is None:
            return None
        message = self._git_runtime(
            self.control_worktree, "show", "-s", "--format=%B", integration,
            check=False,
        )
        if message.returncode:
            raise WorkflowBlockedError("settled integration subject is unavailable")
        subjects = [
            line.removeprefix("Devlegate-Execution: ").strip()
            for line in message.stdout.splitlines()
            if line.startswith("Devlegate-Execution: ")
        ]
        if not subjects:
            return None  # Explicit historical trailerless integration proof.
        if len(subjects) != 1 or not subjects[0]:
            raise WorkflowBlockedError("settled integration subject is ambiguous")
        execution_id = subjects[0]
        if self._runtime_store.find_execution(execution_id) is None:
            return None  # Pre-relation completed work is never imported.
        _publication, report = self._published_report(execution_id)
        stored = self._runtime_store.disposition(execution_id)
        if stored is None or stored.disposition != "accept":
            raise WorkflowBlockedError("settled execution has no exact ACCEPT relation")
        head = self._resolve_commit_runtime(self.control_worktree, evidence_head)
        if head is None:
            raise WorkflowBlockedError("settled control observation is unavailable")
        if not self._is_ancestor_runtime(
            self.control_worktree, head, stored.verified_through,
        ):
            self._applicable_disposition(
                stored, ticket_id=ticket_id, control_head=head,
                allowed=frozenset({"applicable", "amended"}),
            )
        if not self._accepted_integration_commit_matches_report(
            integration, ticket_id, report,
        ):
            raise WorkflowBlockedError(
                "settled integration subject differs from report"
            )
        self._require_accepted_report_ref(report, cleanup_head=cleanup_head)
        return report

    def _stored_accepted_disposition(
        self, ticket_id: str,
    ) -> ReviewDisposition | None:
        """Return the open cycle's actual newest decision, only if it is ACCEPT.

        A closed cycle or an older successful ACCEPT can never answer for the
        current live subject.
        """
        cycle = self._runtime_store.open_cycle(ticket_id)
        if cycle is None:
            return None
        try:
            publications = self._runtime_store.live_publications(
                ticket_id, newest_only=True,
            )
            if not publications:
                return None
            stored = self._runtime_store.disposition(
                publications[0].execution_id
            )
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error
        if stored is None or stored.disposition != "accept":
            return None
        return stored

    def _accepted_report_from_disposition(
        self, disposition: ReviewDisposition, ticket_id: str, *,
        cleanup_head: str | None,
    ) -> ExecutionReport:
        """Read one accepted subject, then re-prove independent current facts."""
        head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
        if head is None:
            raise WorkflowBlockedError("control HEAD is unavailable")
        disposition = self._applicable_disposition(
            disposition, ticket_id=ticket_id, control_head=head,
            allowed=frozenset({"applicable", "amended"}),
        )
        _publication, report = self._published_report(disposition.execution_id)
        if report.ticket_id != ticket_id:
            raise WorkflowBlockedError(
                "accepted disposition names another ticket"
            )
        accepted_path = f"{self.accepted_path}/{ticket_id}.md"
        accepted_blob = path_object(
            self.control_worktree, head, accepted_path,
            runner=self._git_runtime,
        )
        if accepted_blob is None:
            raise WorkflowBlockedError("accepted ticket specification is unavailable")
        if accepted_blob != disposition.current_spec_blob:
            raise WorkflowBlockedError(
                "accepted specification differs from verified disposition"
            )
        # Current candidate availability is an effect precondition when H still
        # needs publishing, not a way to select the accepted execution.
        if cleanup_head is not None:
            self._require_accepted_report_ref(report, cleanup_head=cleanup_head)
        return report

    def _require_accepted_report_ref(
        self, report: ExecutionReport, *, cleanup_head: str | None,
    ) -> None:
        """Independent current execution-ref proof, shared by live and cleanup reads."""
        expected_branch = report.execution_branch
        legacy_branch = f"devlegate/work/{report.ticket_id}"
        if not expected_branch or not (
            expected_branch == legacy_branch
            or expected_branch.startswith(legacy_branch + "/")
        ):
            raise WorkflowBlockedError(
                "accepted disposition names another execution branch"
            )
        if self._runtime_store.find_execution(report.execution_id) is not None:
            self._require_report_source(report)
            if cleanup_head is not None:
                self._prove_published_product_checkpoint(report.workspace_head)
            return
        # Historical discovery is read-only. The immutable report supplies its
        # address; neither a same-H ref nor a caller's cleanup sample selects it.
        if expected_branch != legacy_branch:
            token = report.resource_generation
            if (not isinstance(token, str)
                    or re.fullmatch(r"[0-9a-f]{64}", token) is None
                    or expected_branch != f"devlegate/work/{report.ticket_id}/{token}"
                    or report.execution_path is None
                    or Path(report.execution_path).parts[-2:] != (
                        report.ticket_id, token,
                    )):
                raise WorkflowBlockedError(
                    "historical report workspace identity is invalid",
                )
        if cleanup_head is not None and cleanup_head != report.workspace_head:
            raise WorkflowBlockedError("cleanup sample differs from historical report")
        remote_head = resolve_ref_commit(
            self.repo, f"refs/heads/{expected_branch}", runner=self._git_runtime,
        )
        if remote_head is None and cleanup_head is not None:
            remote_head = cleanup_head
        if not (
            isinstance(report.workspace_head, str)
            and (
                report.workspace_head == remote_head
                or (
                    remote_head is None
                    and report.workspace_head == report.code_base_head
                )
            )
        ):
            raise WorkflowBlockedError(
                "accepted execution has ambiguous or missing completed evidence"
            )
    def _integrate_accepted(
        self,
        ticket_id: str,
        code: GitObservation | None,
        control: GitObservation | None,
    ) -> tuple[str, str]:
        """Settle exact delivery and return the explicitly processed control pair."""
        if code is None or control is None:
            raise WorkflowBlockedError("accepted integration lacks Git observations")
        self._validate_control_worktree()
        if not code.working_tree_clean or not control.working_tree_clean:
            raise WorkflowBlockedError("product or control working tree is dirty")
        pending = self._state.get("delivery")
        store = self._ticket_store(head=control.local_head, require_clean=True)
        ticket = store.by_id.get(ticket_id)
        if not isinstance(pending, dict) or pending["ticket_id"] != ticket_id:
            raise WorkflowBlockedError("delivery has no exact admitted subject")
        bound = str(pending["execution_id"])
        _publication, report = self._published_report(bound)
        if (report.ticket_id != ticket_id
                or report.workspace_head != pending["checkpoint"]):
            raise WorkflowBlockedError("delivery publication differs from its subject")
        stored = self._runtime_store.disposition(bound)
        if stored is None or stored.disposition != "accept":
            raise WorkflowBlockedError("delivery has no exact ACCEPT relation")
        target = pending.get("done_commit")
        classification = "not_applied"
        if target is not None or ticket is None or ticket.state != "accepted":
            classification, observed_target = (
                self._observe_accepted_control_integration(
                    ticket_id, str(pending["control_predecessor"]),
                    control.local_head, None, report=report,
                )
            )
            if classification not in {
                "local_exact_unpublished", "remote_exact_published",
            } or (target is not None and observed_target != target):
                raise WorkflowBlockedError("delivery control effect is unknown")
            target = observed_target
        if target is None:
            self._applicable_disposition(
                stored, ticket_id=ticket_id, control_head=control.local_head,
                allowed=frozenset({"applicable", "amended"}),
            )
        if target is not None:
            if pending.get("done_commit") is None:
                self._save_state("idle", delivery_update=DeliveryUpdate(
                    bound, done_commit=str(target),
                ))
            if classification == "remote_exact_published":
                # This is an ACK of the already proved historical effect, not
                # permission for new product/control effects or resource release.
                # Later product contradiction cannot erase an exact canonical DONE.
                processed = self._acknowledge_done(report, str(target))
                self._pending_integrated_cleanup = (report, str(target))
                return processed
        admission = self._execution_admission(report.execution_id)
        if (admission.ticket_id != report.ticket_id
                or admission.admitted_control != report.control_head):
            raise WorkflowBlockedError(
                "accepted report differs from execution admission"
            )
        if report.resource_generation is not None:
            manager = self.recovery_workspace_manager(report.ticket_id)
            binding = ResourceBinding.for_execution(manager, report.execution_id)
            binding._validate_intent()
            if (
                binding.intent["generation"] != report.resource_generation
                or binding.intent["base"] != report.code_base_head
                or binding.intent["control"] != report.control_head
                or binding.intent["path"] != report.execution_path
                or binding.intent["ref"] != f"refs/heads/{report.execution_branch}"
            ):
                raise WorkflowBlockedError(
                    "accepted report differs from independently admitted generation"
                )
            binding.require_checkpoint_result(report.workspace_head)
        self._require_report_source(report)
        checkpoint = report.workspace_head
        assert checkpoint is not None
        persisted, product_revision = self._runtime_store.observe()
        if persisted != self._state:
            raise WorkflowBlockedError(
                "delivery owner state changed before product proof"
            )
        product_ref = f"refs/heads/{self.remote_branch}"
        product_head = remote_ref(
            self.repo, self.remote_name, product_ref, runner=self._git_runtime
        )
        if product_head is None:
            raise WorkflowBlockedError("configured product branch is unavailable")
        prior_product = (pending.get("product_settled_tip")
                         or pending.get("product_expected_old"))
        if prior_product is not None:
            try:
                forward = prior_product == product_head or is_ancestor(
                    self.repo, str(prior_product), product_head,
                    runner=self._git_runtime,
                )
            except GitAncestryError as error:
                raise WorkflowBlockedError(
                    "delivery product lineage is unknown"
                ) from error
            if not forward:
                raise WorkflowBlockedError(
                    "delivery product lineage was rewritten or rewound"
                )

        try:
            # A and H are exact identities. Even a direct FF must not restore a
            # product ref that was rewound before the accepted effective base.
            base = report.code_base_head
            if (
                base != checkpoint
                and not is_ancestor(
                    self.repo, base, checkpoint, runner=self._git_runtime
                )
            ) or (
                base != product_head
                and not is_ancestor(
                    self.repo, base, product_head, runner=self._git_runtime
                )
            ):
                raise WorkflowBlockedError(
                    "product history is before or diverged from the accepted base; "
                    "preserve the accepted execution for authorized reconciliation"
                )
            if product_head == checkpoint:
                checkpoint_is_ancestor = True
                product_is_ancestor = False
            elif product_head == base:
                checkpoint_is_ancestor = False
                product_is_ancestor = True
            elif checkpoint == base:
                checkpoint_is_ancestor = True
                product_is_ancestor = False
            else:
                checkpoint_is_ancestor = is_ancestor(
                    self.repo, checkpoint, product_head, runner=self._git_runtime
                )
                product_is_ancestor = (
                    False
                    if checkpoint_is_ancestor
                    else is_ancestor(
                        self.repo,
                        product_head,
                        checkpoint,
                        runner=self._git_runtime,
                    )
                )
        except GitAncestryError as error:
            raise WorkflowBlockedError(
                "product history could not be observed during accepted publication"
            ) from error
        if checkpoint_is_ancestor:
            pass
        elif product_is_ancestor:
            if pending.get("product_settled_tip") is not None:
                raise WorkflowBlockedError(
                    "settled product checkpoint disappeared; refuse republication"
                )
            # Availability at a coincidental local ref cannot replace the
            # independently admitted checkpoint publication contract.
            self._require_report_source(report, available=True)
            self._save_state("idle", delivery_update=DeliveryUpdate(
                report.execution_id, product_expected_old=product_head,
            ), expected_store_revision=product_revision)
            _persisted, product_revision = self._runtime_store.observe()
            # The remote observation is the exact predecessor for this direct
            # publication. Do not let a competing publisher be overwritten.
            push_refs(
                self.repo,
                self.remote_name,
                f"{checkpoint}:{product_ref}",
                options=(f"--force-with-lease={product_ref}:{product_head}",),
                runner=self._git_runtime,
            )
            # A failed reply can follow an applied push and a subsequent forward
            # advance. The independent canonical postcondition below, rather
            # than the reply or equality with H alone, decides settlement.
        else:
            raise WorkflowBlockedError(
                "product history is incompatible with the exact accepted checkpoint; "
                "preserve the accepted execution for authorized reconciliation"
            )
        try:
            reobserved_head = product_head if checkpoint_is_ancestor else remote_ref(
                self.repo, self.remote_name, product_ref, runner=self._git_runtime,
            )
            published_checkpoint_is_ancestor = reobserved_head is not None and (
                reobserved_head == checkpoint
                or is_ancestor(
                    self.repo, checkpoint, reobserved_head, runner=self._git_runtime
                )
            )
            observed_product_is_ancestor = reobserved_head is not None and (
                reobserved_head == product_head
                or is_ancestor(
                    self.repo, product_head, reobserved_head, runner=self._git_runtime
                )
            )
        except (GitAncestryError, GitObservationError) as error:
            raise WorkflowBlockedError(
                "published product history could not be observed"
            ) from error
        if (
            reobserved_head is None
            or not published_checkpoint_is_ancestor
            or not observed_product_is_ancestor
        ):
            raise WorkflowBlockedError(
                "product branch changed or published product checkpoint "
                "could not be proven"
            )
        settled = pending.get("product_settled_tip")
        if settled is not None:
            try:
                forward = settled == reobserved_head or is_ancestor(
                    self.repo, str(settled), reobserved_head, runner=self._git_runtime,
                )
            except GitAncestryError as error:
                raise WorkflowBlockedError(
                    "settled product lineage is unknown"
                ) from error
            if not forward:
                raise WorkflowBlockedError(
                    "settled product lineage was rewritten or rewound"
                )
        else:
            self._save_state("idle", delivery_update=DeliveryUpdate(
                report.execution_id, product_settled_tip=reobserved_head,
            ), expected_store_revision=product_revision)
        current = self._resolve_commit_runtime(self.repo, "HEAD")
        status = self._status_runtime(self.repo)
        if status:
            raise WorkflowBlockedError("product checkout is not safely synchronized")
        if current != reobserved_head:
            fetch = fetch_ref(
                self.repo,
                self.remote_name,
                self.remote_branch,
                runner=self._git_runtime,
            )
            if fetch.returncode:
                raise WorkflowBlockedError("cannot refresh published product branch")
            fetched_head = self._resolve_commit_runtime(
                self.repo, f"refs/remotes/{self.remote_name}/{self.remote_branch}",
            )
            try:
                forward = fetched_head is not None and (
                    fetched_head == reobserved_head or is_ancestor(
                        self.repo, reobserved_head, fetched_head,
                        runner=self._git_runtime,
                    )
                )
            except GitAncestryError as error:
                raise WorkflowBlockedError(
                    "fetched product settlement lineage is unknown; preserve delivery"
                ) from error
            if not forward:
                raise WorkflowBlockedError(
                    "fetched product settlement lineage was rewritten or rewound; "
                    "preserve delivery for authorized reconciliation"
                )
            sync = merge_fast_forward(
                self.repo,
                fetched_head,
                runner=self._git_runtime,
            )
            if sync.returncode:
                raise WorkflowBlockedError(
                    "product checkout cannot be fast-forwarded safely"
                )
        pending = self._state.get("delivery")
        expected_head = (
            pending.get("control_predecessor", pending.get("control_head"))
            if isinstance(pending, dict)
            else control.local_head
        )
        if not isinstance(expected_head, str) or not _is_git_identity(expected_head):
            raise WorkflowBlockedError(
                "accepted integration control identity is invalid"
            )
        control_head = self._complete_accepted(ticket_id, expected_head)
        processed = self._acknowledge_done(report, control_head)
        self._pending_integrated_cleanup = (report, control_head)
        return processed

    def _acknowledge_done(
        self, report: ExecutionReport, control_head: str,
    ) -> tuple[str, str]:
        """Settle only the independently proved integration's implementation cycle."""
        # A later checkout can prove historical delivery without having been
        # processed by the scheduler. Preserve its prior explicit pair, whether
        # that observation is already processed or still independently unseen.
        processed_head = str(self._state.get("handled_control_head", ""))
        fingerprint = str(self._state.get("handled_todo_fingerprint", ""))
        if self._resolve_commit_runtime(self.control_worktree, "HEAD") == control_head:
            self._ticket_store(head=control_head, require_clean=True)
            processed_head = control_head
            fingerprint = _todo_fingerprint(self.control_worktree, self.todo_path)[0]
        self._save_state(
            "idle", delivery_update=DeliveryUpdate(report.execution_id, completed=True),
            handled_control_head=processed_head,
            handled_todo_fingerprint=fingerprint,
        )
        return processed_head, fingerprint

    def _finish_integrated_workspace_cleanup(self) -> None:
        """Retire integration resources only after its durable dependency clears."""
        pending = self._pending_integrated_cleanup
        self._pending_integrated_cleanup = None
        if pending is None:
            return
        report, control_head = pending
        ticket = _cleanup_log_text(report.ticket_id)
        execution = _cleanup_log_text(report.execution_id)
        _log(
            f"workspace cleanup immediate pass start ticket={ticket} "
            f"execution={execution} limit=1"
        )
        cleanup = {
            "ticket_id": report.ticket_id,
            "status": "retired",
            "reason": "accepted integration proven",
        }
        try:
            retained = self._retire_integrated_workspace(
                report.ticket_id, report, control_head,
            )
            if retained:
                cleanup.update(status="retained", candidates="retained",
                               reason="candidate retained for unfinished consumers")
        except (
            ExecutionWorkspaceError,
            ExecutionReportError,
            GitAncestryError,
            GitObservationError,
            OSError,
            subprocess.SubprocessError,
            ValueError,
            WorkflowBlockedError,
        ) as error:
            # Publication is already durable. Workspace retention is optional and
            # must never make an accepted integration pending again.
            cleanup = {
                "ticket_id": report.ticket_id,
                "status": "blocked",
                "reason": str(error) or error.__class__.__name__,
                "resources": self._cleanup_resource_status(
                    report.ticket_id, report.execution_branch
                ),
            }
        except ShutdownInterrupted as error:
            reason = _cleanup_log_text(str(error) or error.__class__.__name__)
            _log(
                f"workspace cleanup immediate pass interrupted ticket={ticket}: "
                f"{reason}"
            )
            raise
        if cleanup["status"] in {"retired", "retained"}:
            cleanup["resources"] = {
                "worktree": "absent",
                "local_ref": "absent",
            }
        _log_cleanup_decision("immediate", cleanup)
        retired = int(cleanup["status"] == "retired")
        retained = int(cleanup["status"] == "retained")
        unfinished = 1 - retired - retained
        retention = "retained=1 " if retained else ""
        _log(
            f"workspace cleanup immediate pass finish examined=1 retired={retired} "
            f"{retention}blocked_skipped={unfinished} remaining={unfinished}"
        )
        # Keep this per-ticket event separate from the aggregate inventory
        # consumed by `devlegate clean`; the next owner pass may still have a
        # large backlog after this integration. Persist it now: the next owner
        # transaction must observe the same durable state it holds in memory.
        self._state["workspace_cleanup_event"] = cleanup
        self._save_state(str(self._state["phase"]))

    def _require_report_generation(
        self, report: ExecutionReport, manager: ExecutionWorkspaceManager
    ) -> None:
        if report.resource_generation is None:
            return
        binding = ResourceBinding.for_execution(manager, report.execution_id)
        if binding.intent["generation"] != report.resource_generation:
            raise WorkflowBlockedError("report names a different resource generation")
        workspace = binding.require_local(
            clean=True,
        )
        if workspace.head != report.workspace_head:
            raise WorkflowBlockedError(
                "resource generation differs from report checkpoint"
            )

    def _retire_integrated_workspace(
        self, ticket_id: str, report: ExecutionReport, integration_head: str, *,
        reopening: Reopening | None = None,
        before_fresh_effect: Callable[[], None] | None = None,
    ) -> bool:
        """Retire only the checkout proven by the accepted-to-done commit."""
        pending = self._state.get("execution_ref_retirement")
        if pending is not None and pending.get("branch") != report.execution_branch:
            self._resume_execution_ref_retirement()
        if report.resource_generation is None:
            raise WorkflowBlockedError("execution resource generation is unproven")
        if report.ticket_id != ticket_id or report.workspace_head is None:
            raise WorkflowBlockedError(
                "accepted execution workspace provenance is incomplete"
            )
        parents = commit_parents(
            self.control_worktree, integration_head, runner=self._git_runtime
        )
        if (
            parents is None
            or not parents
            or not self._accepted_integration_commit_is_exact(
                integration_head, ticket_id, parents[0]
            )
            or not self._accepted_integration_commit_matches_report(
                integration_head, ticket_id, report
            )
        ):
            raise WorkflowBlockedError("accepted integration provenance is not exact")
        if reopening is None:
            ticket = self._ticket_store().by_id.get(ticket_id)
            if ticket is None or ticket.state != "done":
                raise WorkflowBlockedError("ticket is not durably done")
        manager = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, ticket_id,
            runner=self._git_runtime, runtime_store=self._runtime_store,
        )
        binding = ResourceBinding.for_execution(manager, report.execution_id)
        expected_path = Path(report.execution_path).absolute()
        if expected_path != manager.path:
            raise WorkflowBlockedError("accepted execution workspace path is not exact")
        if report.execution_branch != manager.branch:
            raise WorkflowBlockedError(
                "accepted execution workspace branch is not exact"
            )
        self._assert_cleanup_has_no_execution_dependency(report, reopening=reopening)
        registrations = manager._registrations()
        registration = registrations.get(manager.path.resolve())
        if binding.custody()[0] == "released":
            if (manager.path.exists() or registration is not None
                    or any(item.get("branch") == manager.branch
                           for item in registrations.values())
                    or resolve_ref_commit(self.repo, str(binding.intent["ref"]),
                                          runner=self._git_runtime) is not None):
                raise WorkflowBlockedError(
                    "released cycle workspace has a foreign occupant"
                )
            return self._retire_done_candidates(
                report, integration_head, reopening=reopening,
                before_fresh_effect=before_fresh_effect,
            )
        if registration is None:
            if manager.path.exists() or any(
                item.get("branch") == manager.branch for item in registrations.values()
            ):
                raise WorkflowBlockedError(
                    "accepted execution workspace registration is ambiguous"
                )
            retained = self._retire_done_candidates(
                report, integration_head, reopening=reopening,
                before_fresh_effect=before_fresh_effect,
            )
            self._retire_execution_refs(
                report.execution_branch, report.workspace_head, report=report,
                reopening=reopening,
                before_fresh_effect=before_fresh_effect,
            )
            return retained
        workspace = manager._validate_existing(registration, report.workspace_head)
        # Workspace validation can take time (notably with submodules). Check
        # durable ownership and the exact Git observations again immediately
        # before the destructive worktree removal.
        self._revalidate_cleanup_retirement(
            report, manager, registration, reopening=reopening,
        )
        if before_fresh_effect is None:
            manager.retire(workspace, report.workspace_head)
        else:
            manager.retire(
                workspace, report.workspace_head,
                before_remove=lambda: (before_fresh_effect()
                    if binding.custody()[0] == "current" else None),
            )
        retained = self._retire_done_candidates(
            report, integration_head, reopening=reopening,
            before_fresh_effect=before_fresh_effect,
        )
        self._retire_execution_refs(
            report.execution_branch, report.workspace_head, report=report,
            reopening=reopening,
            before_fresh_effect=before_fresh_effect,
        )
        return retained

    def _retire_done_candidates(
        self, report, control, *, reopening=None, before_fresh_effect=None,
    ):
        """Release exact cycle sources after DONE and independent dependency proof."""
        def require_finished(candidate=None):
            self._assert_cleanup_has_no_execution_dependency(
                report, reopening=reopening,
            )
            self._prove_published_product_checkpoint(
                report.workspace_head, integration=control,
            )
            if candidate is not None and candidate.retirement_kind == "abandonment":
                self._require_abandonment_remote_authority()
            if (candidate is not None and before_fresh_effect is not None
                    and self._runtime_store.candidate(
                        candidate.creating_execution,
                    ).retirement_kind is None):
                before_fresh_effect()

        require_finished()
        retained = False
        try:
            for creating_execution in self._runtime_store.cycle_candidates(
                report.execution_id,
            ):
                candidate = self._runtime_store.candidate(creating_execution)
                if candidate.absent:
                    continue
                if not self._runtime_store.candidate_consumers_settled(
                    creating_execution,
                ):
                    retained = True
                    continue
                self._checkpoint_candidates().retire(
                    creating_execution, kind=candidate.retirement_kind or "done",
                    control=candidate.retirement_control or control,
                    require_consumers_finished=lambda candidate=candidate: (
                        require_finished(candidate)
                    ),
                )
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error
        return retained

    def _cleanup_resource_status(self, ticket_id: str, branch: str) -> dict[str, str]:
        """Best-effort observations after a failed retirement; never infer deletion."""
        resources = {
            "worktree": "unknown",
            "local_ref": "unknown",
        }
        try:
            manager = ExecutionWorkspaceManager(
                self.repo,
                self.execution_worktree_root,
                ticket_id,
                runner=self._git_runtime, runtime_store=self._runtime_store,
            )
            subject = self._runtime_store.resource_for_generation(
                branch.rsplit("/", 1)[-1],
            )
            ResourceBinding.from_subject(manager, subject)
            if manager.branch != branch:
                raise ExecutionWorkspaceError("observed branch differs from resource")
            registrations = manager._registrations()
            resources["worktree"] = (
                "present"
                if manager.path.resolve() in registrations or manager.path.exists()
                else "absent"
            )
        except (
            ExecutionWorkspaceError,
            OSError,
            subprocess.SubprocessError,
            ValueError,
            RuntimeStoreError,
        ):
            pass
        try:
            resources["local_ref"] = (
                "present"
                if self._resolve_commit_runtime(self.repo, f"refs/heads/{branch}")
                is not None
                else "absent"
            )
        except (OSError, subprocess.SubprocessError, DevlegateError):
            pass
        return resources

    def _resume_execution_ref_retirement(self) -> None:
        """Revisit the admitted subject even when its Git inventory is empty."""
        retirement = self._state.get("execution_ref_retirement")
        if retirement is None:
            return
        self._assert_repository_owner()
        if self._stop_requested():
            raise ShutdownInterrupted
        branch = retirement["branch"]
        try:
            subject = self._runtime_store.resource_for_generation(
                branch.rsplit("/", 1)[-1],
            )
            manager = ExecutionWorkspaceManager(
                self.repo, self.execution_worktree_root,
                subject.authorization.ticket_id, runner=self._git_runtime,
                runtime_store=self._runtime_store,
            )
            binding = ResourceBinding.from_subject(manager, subject)
            if manager.branch != branch or binding.custody()[0] != "retiring":
                raise WorkflowBlockedError(
                    "execution ref retirement differs from pending custody",
                )
            abandoned = (self._state.get("abandonment_retirements") or {}).get(
                manager.ticket_id,
            )
            if abandoned is not None:
                if abandoned["admission"]["resources"]["branch"] != branch:
                    raise WorkflowBlockedError(
                        "execution ref retirement differs from abandonment subject",
                    )
                self._finish_abandonment(target_id=manager.ticket_id, retry=True)
                if self._state.get("execution_ref_retirement") is not None:
                    raise WorkflowBlockedError(
                        "execution ref retirement remains held by abandonment cleanup",
                    )
                return
            target = {
                "ticket_id": manager.ticket_id, "path": str(manager.path),
                "branch": branch, "head": retirement["expected_head"],
                "generation": str(binding.intent["generation"]),
            }
            # Reuse ordinary cleanup's current workflow, worker, dependency,
            # publication and resource proofs. An admitted ref deletion cannot
            # authorize removing a checkout that appeared after admission.
            _, workspace, _ = self._observe_cleanup_candidate(
                target, manager._registrations(),
            )
            if workspace is not None or manager.path.is_symlink():
                raise WorkflowBlockedError(
                    "execution ref retirement has a surviving workspace occupant",
                )
            self._retire_execution_refs(
                branch, retirement["expected_head"], candidate=target,
            )
        except (RuntimeStoreError, ExecutionWorkspaceError) as error:
            raise WorkflowBlockedError(
                f"execution ref retirement remains held: {error}",
            ) from error

    def _retire_execution_refs(
        self,
        branch: str,
        expected_head: str,
        *,
        report: ExecutionReport | None = None,
        candidate: dict[str, str] | None = None,
        abandonment=None,
        completed_only: bool = False,
        reopening: Reopening | None = None,
        cleanup_workflow: Callable[[], TicketStore] | None = None,
        before_fresh_effect: Callable[[], None] | None = None,
    ) -> None:
        """Release only exact, already-published disposable execution refs."""
        self._assert_repository_owner()
        if self._stop_requested():
            raise ShutdownInterrupted
        pending = self._state.get("execution_ref_retirement")
        if pending is not None and pending != {
            "branch": branch, "expected_head": expected_head,
        }:
            self._resume_execution_ref_retirement()
        if not branch.startswith("devlegate/work/") or not _is_git_identity(
            expected_head
        ):
            raise WorkflowBlockedError("execution ref identity is not canonical")
        if sum(value is not None for value in (report, candidate, abandonment)) > 1:
            raise ValueError("execution retirement validation is ambiguous")
        local_ref = f"refs/heads/{branch}"
        local_head = self._resolve_commit_runtime(self.repo, local_ref)
        manager = ExecutionWorkspaceManager(
            self.repo,
            self.execution_worktree_root,
            branch.removeprefix("devlegate/work/").partition("/")[0],
            runner=self._git_runtime, runtime_store=self._runtime_store,
        )
        if report is not None:
            custody = ResourceBinding.for_execution(manager, report.execution_id)
            if custody.intent["generation"] != report.resource_generation:
                raise WorkflowBlockedError("retirement generation differs from report")
        else:
            try:
                custody = ResourceBinding.from_subject(
                    manager, self._runtime_store.resource_for_generation(
                        branch.rsplit("/", 1)[-1],
                    ),
                )
            except (RuntimeStoreError, ExecutionWorkspaceError) as error:
                raise WorkflowBlockedError(
                    "retirement target custody is unproven",
                ) from error
        if manager.branch != branch or (
            report is not None and (
                report.execution_branch != branch
                or report.execution_path != str(manager.path)
                or report.workspace_head != expected_head
            )
        ) or (
            candidate is not None and (
                candidate.get("path") != str(manager.path)
                or candidate.get("branch") != branch
                or candidate.get("head") != expected_head
                or candidate.get("generation", custody.intent["generation"])
                != custody.intent["generation"]
            )
        ):
            raise WorkflowBlockedError("retirement target differs from exact custody")
        custody.require_ref(expected_head)
        if custody.is_unlaunched_transfer():
            custody.require_unlaunched_install(expected_head)
        else:
            custody.require_worker_retirement()
        try:
            registrations = manager._registrations()
        except (OSError, subprocess.SubprocessError) as error:
            raise WorkflowBlockedError(
                f"cannot verify worktree occupancy before retiring {branch}: {error}"
            ) from error
        occupied = [
            path
            for path, registration in registrations.items()
            if registration.get("branch") == branch
        ]
        retirement = self._state.get("execution_ref_retirement")
        if retirement is not None:
            if (
                not isinstance(retirement, dict)
                or retirement.get("branch") != branch
                or retirement.get("expected_head") != expected_head
            ):
                raise WorkflowBlockedError("execution ref retirement intent conflicts")
            if reopening is not None:
                assert report is not None
                self._revalidate_cleanup_retirement(report, reopening=reopening)
            # A process can die after compare-and-delete but before the helper
            # observes a newly attached worktree and restores the ref. The
            # durable intent permits only that exact create-if-absent repair.
            if local_head is None and occupied:
                restored = create_ref_if_absent(
                    self.repo,
                    local_ref,
                    expected_head,
                    runner=self._git_runtime,
                )
                if restored.returncode or (
                    self._resolve_commit_runtime(self.repo, local_ref) != expected_head
                ):
                    raise WorkflowBlockedError(
                        restored.stderr.strip()
                        or "cannot restore occupied execution ref after interruption"
                    )
                local_head = expected_head
            # Retain this exact intent until both Git absence and durable
            # custody release can settle together. Contradictions keep it held.
        if occupied:
            raise WorkflowBlockedError(
                f"execution ref {branch} is attached to worktree {occupied[0]}"
            )
        if local_head is not None:
            if local_head != expected_head:
                raise WorkflowBlockedError("local execution ref changed before removal")
            if report is not None:
                self._revalidate_cleanup_retirement(report, reopening=reopening)
            elif candidate is not None:
                # A worktree can already be absent after an interrupted pass.
                # Re-prove durable ownership, ref identity, dependencies, and
                # product ancestry immediately before deleting its local ref.
                self._observe_cleanup_candidate(
                    candidate, manager._registrations(), completed_only=completed_only,
                    screen_workflow=cleanup_workflow,
                )
            elif abandonment is not None:
                abandonment()
            # Recheck the exact observed head before the helper's compare-
            # and-delete transaction.  The helper also rechecks all Git
            # worktree registrations so foreign checkouts are retained.
            if self._resolve_commit_runtime(self.repo, local_ref) != expected_head:
                raise WorkflowBlockedError("local execution ref changed before removal")
            if (before_fresh_effect is not None
                    and custody.custody()[0] == "current"):
                before_fresh_effect()
            custody.retire_custody()

            # Persist the exact subject before compare-and-delete. Recovery
            # reuses custody and cleanup proof to resume or settle this effect;
            # the existing post-delete occupancy repair remains exact too.
            self._save_state(
                str(self._state["phase"]),
                execution_ref_retirement={
                    "branch": branch,
                    "expected_head": expected_head,
                },
            )
            # Admit the delete only while running. Once it succeeds, the
            # helper must finish its occupancy check and any create-only
            # restoration even if shutdown arrives in the meantime.
            deleted = False

            def retirement_git(
                cwd: Path, *args: str, check: bool = True
            ) -> subprocess.CompletedProcess[str]:
                nonlocal deleted
                self._assert_repository_owner()
                if not deleted and self._stop_requested():
                    raise ShutdownInterrupted
                result = self._git_runtime(cwd, *args, check=check)
                if args[:2] == ("update-ref", "-d") and result.returncode == 0:
                    deleted = True
                return result

            removed = delete_branch_if_unoccupied(
                self.repo,
                branch,
                expected_head=expected_head,
                runner=retirement_git,
            )
            if removed.returncode:
                raise WorkflowBlockedError(
                    removed.stderr.strip() or "cannot retire local execution ref"
                )
            # The local-ref transaction is complete. Leave the remote ref for
            # a fresh cleanup proof on re-entry rather than starting new work.
            if self._stop_requested():
                raise ShutdownInterrupted
            if self._resolve_commit_runtime(self.repo, local_ref) is not None:
                raise WorkflowBlockedError("local execution ref remains after removal")
        if abandonment is not None:
            # Remote progress has its own abandonment journal and authority.
            self._save_state(str(self._state["phase"]), execution_ref_retirement=None)
            return
        remote_head = remote_ref(
            self.repo,
            self.remote_name,
            f"refs/heads/{branch}",
            runner=self._git_runtime,
        )
        if remote_head is None:
            if (self._resolve_commit_runtime(self.repo, local_ref) is not None
                    or self._git_runtime(
                        self.repo, "symbolic-ref", "-q", local_ref, check=False,
                    ).returncode != 1):
                raise WorkflowBlockedError(
                    "local execution ref reappeared before custody release",
                )
            if (manager.path.exists() or manager.path.is_symlink() or any(
                path == manager.path.resolve() or item.get("branch") == branch
                for path, item in manager._registrations().items()
            )):
                raise WorkflowBlockedError(
                    "execution ref retirement has a surviving workspace occupant",
                )
            if local_head is None:
                if (before_fresh_effect is not None
                        and custody.custody()[0] == "current"):
                    before_fresh_effect()
                custody.retire_custody()
            # The coordinator intent and native custody share the existing
            # state transaction: losing an acknowledgement cannot strand one.
            self._save_state(
                str(self._state["phase"]), execution_ref_retirement=None,
                release_resources=(str(custody.intent["generation"]),),
            )
            return
        # No production operation creates a remote workspace branch. A same-H
        # occupant is consequently foreign too; candidate identity cannot own it.
        raise WorkflowBlockedError("unowned remote workspace ref; preserve occupant")

    def _validate_execution_ref_heads(self, branch: str, expected_head: str) -> None:
        """Require every observed disposable ref to name the proven checkpoint."""
        local_head = self._resolve_commit_runtime(self.repo, f"refs/heads/{branch}")
        if local_head is not None and local_head != expected_head:
            raise WorkflowBlockedError(
                "local execution ref does not match accepted checkpoint"
            )
        remote_head = remote_ref(
            self.repo,
            self.remote_name,
            f"refs/heads/{branch}",
            runner=self._git_runtime,
        )
        if remote_head is not None and remote_head != expected_head:
            raise WorkflowBlockedError(
                "remote execution ref does not match accepted checkpoint"
            )

    def _assert_cleanup_has_no_execution_dependency(
        self, report: ExecutionReport, *, reopening: Reopening | None = None,
    ) -> None:
        """Reject only durable runtime state that owns this execution.

        Runtime state is shared by the currently scheduled execution and old
        reconciliation history.  A well-formed record for another execution
        must not retain an otherwise proven done-ticket workspace.  Conversely,
        an unparseable record cannot establish that it is unrelated.
        """
        state = self._state
        ticket_id = report.ticket_id
        execution_id = getattr(report, "execution_id", None)
        checkpoint = report.workspace_head
        branch = report.execution_branch
        path = str(Path(report.execution_path).absolute())
        if not all(
            isinstance(value, str) and value
            for value in (ticket_id, checkpoint, branch)
        ):
            raise WorkflowBlockedError(
                "accepted execution dependency identity is incomplete"
            )

        identity_value = state.get("worker_identity")
        if identity_value is not None:
            try:
                identity = _worker_identity_from_value(identity_value)
            except DevlegateError as error:
                raise WorkflowBlockedError(
                    "worker dependency identity is invalid"
                ) from error
            assert identity is not None
            active_execution = state.get("execution_id")
            if (
                not isinstance(active_execution, str)
                or active_execution != identity.execution_id
            ):
                raise WorkflowBlockedError("worker dependency ownership is invalid")
            if execution_id is not None and identity.execution_id == execution_id:
                raise WorkflowBlockedError(
                    "accepted execution has a live worker dependency"
                )
            if execution_id is None and state.get("phase") not in {
                "agent_pending",
                "agent_running",
            }:
                raise WorkflowBlockedError("worker dependency identity is unavailable")

        phase = state.get("phase")
        if phase in {"agent_pending", "agent_running"}:
            active_ticket = self._bound_ticket_id(state)
            active_execution = state.get("execution_id")
            active_branch = state.get("execution_branch")
            active_path = state.get("execution_path")
            if not isinstance(active_ticket, str) or not active_ticket:
                raise WorkflowBlockedError(
                    "active execution ticket identity is invalid"
                )
            if not isinstance(active_execution, str) or not active_execution:
                raise WorkflowBlockedError("active execution identity is invalid")
            if not isinstance(active_branch, str) or not active_branch:
                raise WorkflowBlockedError(
                    "active execution branch identity is invalid"
                )
            if not isinstance(active_path, str) or not active_path:
                raise WorkflowBlockedError(
                    "active execution workspace identity is invalid"
                )
            if (
                active_ticket == ticket_id
                or active_execution == execution_id
                or active_branch == branch
                or Path(active_path).absolute() == Path(path)
            ):
                raise WorkflowBlockedError("accepted execution is still active")

        reconciliation = state.get("reconciliation")
        if reconciliation is not None and not (
            isinstance(reconciliation, dict)
            and reconciliation.get("status") == "resolved"
            and reconciliation.get("resumed_execution_id")
        ):
            if not isinstance(reconciliation, dict):
                raise WorkflowBlockedError(
                    "reconciliation dependency identity is invalid"
                )
            required = {
                "ticket_id",
                "execution_id",
                "original_base",
                "observed_product",
                "worker_checkpoint",
                "product_remote_head",
                "control_head",
                "execution_branch",
                "execution_path",
                "evidence_ref",
                "status",
            }
            try:
                reconciliation_resource = self._runtime_store.resource_for_execution(
                    reconciliation.get("execution_id"),
                ).authorization
            except RuntimeStoreError as error:
                raise WorkflowBlockedError(
                    "reconciliation dependency identity is invalid"
                ) from error
            if (
                reconciliation.get("status") not in {"pending", "resolving", "resolved"}
                or not required.issubset(reconciliation)
                or not all(
                    isinstance(reconciliation.get(field), str) and reconciliation[field]
                    for field in required
                )
                or not _is_git_identity(reconciliation.get("worker_checkpoint"))
                or not all(
                    _is_git_identity(reconciliation.get(field))
                    for field in (
                        "original_base",
                        "observed_product",
                        "product_remote_head",
                        "control_head",
                    )
                )
                or reconciliation["execution_branch"]
                != reconciliation_resource.local_ref.removeprefix("refs/heads/")
                or Path(reconciliation["execution_path"]).absolute()
                != Path(reconciliation_resource.worktree_path)
                or reconciliation["ticket_id"] != reconciliation_resource.ticket_id
                or not has_valid_evidence_identity(reconciliation)
            ):
                raise WorkflowBlockedError(
                    "reconciliation dependency identity is invalid"
                )
            reconciliation_ownership = [
                ("ticket_id", ticket_id),
                ("execution_branch", branch),
                ("execution_path", path),
            ]
            if execution_id is not None:
                reconciliation_ownership.append(("execution_id", execution_id))
            historical_resolution = (
                reopening is not None and reconciliation["status"] == "resolved"
                and reconciliation["ticket_id"] == ticket_id
                and self._is_ancestor_runtime(
                    self.control_worktree, reconciliation["control_head"],
                    report.control_head,
                )
            )
            if not historical_resolution and any(
                reconciliation[field] == expected
                for field, expected in reconciliation_ownership
            ):
                if (
                    any(
                        reconciliation[field] != expected
                        for field, expected in reconciliation_ownership
                    )
                    or reconciliation["worker_checkpoint"] != checkpoint
                ):
                    raise WorkflowBlockedError(
                        "reconciliation dependency contradicts accepted execution"
                    )
                # A resolved record intentionally retains this binding for
                # recovery/rewrite provenance, so it remains resource-live.
                raise WorkflowBlockedError(
                    "accepted execution has a reconciliation dependency"
                )

        retry = state.get("automatic_retry")
        if retry is not None:
            required_retry = {
                "status",
                "reason",
                "ticket_id",
                "stale_execution_id",
                "original_base",
                "worker_checkpoint",
                "product_head",
                "control_head",
            }
            if (
                not isinstance(retry, dict)
                or retry.get("status")
                not in {"pending", "pending_admission", "admitted"}
                or not required_retry.issubset(retry)
                or not all(
                    isinstance(retry.get(field), str) and retry[field]
                    for field in required_retry - {"status"}
                )
                or not _is_git_identity(retry.get("worker_checkpoint"))
            ):
                raise WorkflowBlockedError(
                    "automatic retry dependency identity is invalid"
                )
            retry_ids = {
                retry.get("stale_execution_id"),
                retry.get("fresh_execution_id"),
            }
            if retry["ticket_id"] == ticket_id or (
                execution_id is not None and execution_id in retry_ids
            ):
                raise WorkflowBlockedError(
                    "accepted execution has an automatic retry dependency"
                )

        pending = snapshot_integration(state.get("delivery"))
        reason = accepted_integration_dependency_reason(ticket_id, checkpoint, pending)
        if reason is not None:
            raise WorkflowBlockedError(reason)

    def _revalidate_cleanup_retirement(
        self,
        report: ExecutionReport,
        manager: ExecutionWorkspaceManager | None = None,
        registration: dict[str, str] | None = None,
        *, reopening: Reopening | None = None,
    ) -> None:
        """Re-observe exact ownership and Git evidence before each deletion."""
        self._assert_cleanup_has_no_execution_dependency(report, reopening=reopening)
        if reopening is None:
            ticket = self._ticket_store().by_id.get(report.ticket_id)
            if ticket is None or ticket.state != "done":
                raise WorkflowBlockedError("ticket is not durably done")
            fresh = self._accepted_execution_report(
                report.ticket_id, historical=True,
            )
            integration = self._find_accepted_integration_commit(
                report.ticket_id, fresh,
            )
        else:
            head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
            if head is None:
                raise WorkflowBlockedError("reopening control revision is unavailable")
            store = self._ticket_store(head=head, require_clean=True)
            ticket = store.by_id.get(report.ticket_id)
            if (
                ticket is None or ticket.state != "todo"
                or self._ticket_reopening(head, report.ticket_id) != reopening
            ):
                raise WorkflowBlockedError("reopening changed before retirement")
            integration = self._find_accepted_integration_commit(
                report.ticket_id, report, historical_head=reopening.previous,
            )
            if integration is None:
                raise WorkflowBlockedError("previous cycle integration is not proven")
            fresh = self._accepted_execution_report(
                report.ticket_id, evidence_head=integration, historical=True,
                cleanup_head=report.workspace_head,
            )
        if (
            fresh.execution_id != report.execution_id
            or fresh.execution_branch != report.execution_branch
            or fresh.execution_path != report.execution_path
            or fresh.workspace_head != report.workspace_head
        ):
            raise WorkflowBlockedError(
                "accepted execution evidence changed before retirement"
            )
        if report.resource_generation is not None:
            ref_manager = manager or self.recovery_workspace_manager(report.ticket_id)
            binding = ResourceBinding.for_execution(ref_manager, report.execution_id)
            if binding.intent["generation"] != report.resource_generation:
                raise WorkflowBlockedError(
                    "cleanup resource generation differs from report"
                )
            binding.require_ref(report.workspace_head)
            if reopening is not None:
                binding.require_worker_retirement()
                if self._observe_remote_head(report.execution_branch) is not None:
                    raise WorkflowBlockedError(
                        "foreign remote work branch; preserve occupant"
                    )
        self._validate_execution_ref_heads(
            report.execution_branch, report.workspace_head
        )
        if integration is None:
            raise WorkflowBlockedError("accepted integration is not proven")
        self._prove_published_product_checkpoint(
            report.workspace_head, integration=integration
        )
        if manager is not None and registration is not None:
            self._require_report_generation(report, manager)
            current = manager._registrations().get(manager.path.resolve())
            if current != registration:
                raise WorkflowBlockedError(
                    "workspace registration changed before retirement"
                )

    def _observe_cleanup_candidate(
        self, target: dict[str, str], registrations: dict[Path, dict[str, str | None]],
        *, completed_only: bool = False,
        screen_workflow: Callable[[], TicketStore] | None = None,
    ) -> tuple[ExecutionWorkspaceManager, ExecutionWorkspace | None, SimpleNamespace]:
        """Prove current Git identity and the required done execution authority."""
        ticket_id = target["ticket_id"]
        expected_head = target["head"]
        manager = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, ticket_id,
            runner=self._git_runtime, runtime_store=self._runtime_store,
        )
        try:
            subject = self._runtime_store.resource_for_generation(
                target["branch"].rsplit("/", 1)[-1],
            )
            binding = ResourceBinding.from_subject(manager, subject)
        except (RuntimeStoreError, ExecutionWorkspaceError) as error:
            raise WorkflowBlockedError(
                "workspace cleanup target identity is unproven"
            ) from error
        if (
            not _is_git_identity(expected_head)
            or Path(target["path"]).absolute() != manager.path
            or target["branch"] != manager.branch
        ):
            raise WorkflowBlockedError("workspace cleanup target identity is invalid")
        store = (
            self._ticket_store(require_clean=True)
            if screen_workflow is None else screen_workflow()
        )
        ticket = store.by_id.get(ticket_id)
        if ticket is None or ticket.state != "done":
            raise WorkflowBlockedError("ticket is not durably done")
        if admitted := target.get("control_head"):
            reopening = self._ticket_reopening("HEAD", ticket_id)
            if reopening and not reopening.includes(
                self.control_worktree, admitted, runner=self._git_runtime,
            ):
                raise WorkflowBlockedError("cleanup admission predates the reopening")
        if completed_only:
            report = self._accepted_execution_report(
                ticket_id, cleanup_head=expected_head, historical=True,
            )
            if report.resource_generation is None:
                raise WorkflowBlockedError("execution resource generation is unproven")
            if report.workspace_head != expected_head:
                raise WorkflowBlockedError("resource differs from integrated execution")
            integration = self._find_accepted_integration_commit(ticket_id, report)
            if integration is None:
                raise WorkflowBlockedError("done integration provenance is unproven")
            self._prove_published_product_checkpoint(
                expected_head, integration=integration,
            )
            report_manager = ExecutionWorkspaceManager(
                self.repo, self.execution_worktree_root, ticket_id,
                runner=self._git_runtime, runtime_store=self._runtime_store,
            )
            resource = ResourceBinding.for_execution(
                report_manager, report.execution_id,
            )
            if resource.intent["generation"] != report.resource_generation:
                raise WorkflowBlockedError(
                    "cleanup resource generation differs from report",
                )
            if (report_manager.branch != target["branch"]
                    or str(report_manager.path) != target["path"]
                    or resource.intent["generation"] != binding.intent["generation"]):
                raise WorkflowBlockedError("cleanup report differs from exact target")
            resource.require_ref(expected_head)
        registration = registrations.get(manager.path.resolve())
        workspace: ExecutionWorkspace | None = None
        if registration is None:
            if manager.path.exists() or any(
                item.get("branch") == manager.branch for item in registrations.values()
            ):
                raise WorkflowBlockedError(
                    "workspace registration is absent or ambiguous"
                )
        else:
            if (
                registration.get("branch") != manager.branch
                or registration.get("head") != expected_head
            ):
                raise WorkflowBlockedError(
                    "workspace registration does not match execution SHA"
                )
            workspace = manager._validate_existing(registration, expected_head)
            if workspace.head != expected_head or workspace.dirty:
                raise WorkflowBlockedError("execution worktree is dirty or changed")
            manager.verify_submodules(workspace)
        if binding.custody()[0] not in {"current", "retiring"}:
            raise WorkflowBlockedError("cleanup requires current logical custody")
        if target.get("generation", binding.intent["generation"]) != binding.intent[
            "generation"
        ]:
            raise WorkflowBlockedError("cleanup admission is superseded")
        binding.require_ref(expected_head)
        binding.require_worker_retirement()
        if workspace is not None:
            binding.require_local(clean=True)
        self._validate_execution_ref_heads(manager.branch, expected_head)
        binding = SimpleNamespace(
            ticket_id=ticket_id,
            execution_id=binding.intent["execution_id"],
            execution_branch=manager.branch,
            execution_path=str(manager.path),
            workspace_head=expected_head,
        )
        self._assert_cleanup_has_no_execution_dependency(binding)
        self._prove_published_workspace_head(expected_head)
        return manager, workspace, binding

    def _prove_published_workspace_head(self, head: str) -> None:
        """Require the observed execution SHA in a freshly fetched product tip."""
        if not _is_git_identity(head):
            raise WorkflowBlockedError("execution workspace SHA is invalid")
        fetched = fetch_ref(
            self.repo, self.remote_name, self.remote_branch, runner=self._git_runtime
        )
        if fetched.returncode:
            raise WorkflowBlockedError("cannot refresh published product branch")
        try:
            product_head = remote_ref(
                self.repo,
                self.remote_name,
                f"refs/heads/{self.remote_branch}",
                runner=self._git_runtime,
            )
            if product_head is None or not (
                product_head == head
                or is_ancestor(self.repo, head, product_head, runner=self._git_runtime)
            ):
                raise WorkflowBlockedError("execution workspace HEAD is not published")
        except (GitAncestryError, GitObservationError) as error:
            raise WorkflowBlockedError(
                "published product history could not be observed"
            ) from error

    def cleanup_workspaces(
        self,
        *,
        apply: bool = False,
        limit: int = 100,
        targets: list[dict[str, str]] | None = None,
        historical: bool = False,
        completed_only: bool = False,
    ) -> dict[str, object]:
        """List, or apply, a bounded cleanup of proven done-ticket worktrees."""
        if limit < 1:
            raise ValueError("workspace cleanup limit must be positive")
        if apply:
            self._resume_execution_ref_retirement()
        registrations = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, "T-1", runner=self._git_runtime
        )._registrations()
        decisions: list[dict[str, object]] = []
        if targets is None:
            targets = self._workspace_cleanup_cohort(limit)
        else:
            # An admitted apply carries its immutable cohort.  Never let a
            # malformed or stale receipt turn one bounded pass into an
            # unbounded sweep.
            targets = list(targets)
            if len(targets) > limit:
                raise WorkflowBlockedError(
                    "workspace cleanup cohort exceeds the admitted limit"
                )
        if self._workspace_cleanup_observation_error:
            decisions.append(
                {
                    "ticket_id": (
                        "__work_root__"
                        if self._workspace_cleanup_observation_error.startswith(
                            "managed execution work root"
                        )
                        else "__remote__"
                    ),
                    "status": "blocked",
                    "reason": self._workspace_cleanup_observation_error,
                }
            )
        operation_projection: list[tuple[dict[str, str], WorkflowProjection]] = []

        def proof_workflow() -> TicketStore:
            return self._ticket_store(
                require_clean=True, operation_projection=operation_projection,
            )

        @cache
        def sample_workflow() -> TicketStore | Exception:
            # This sample is only for screening this cohort. Share failures as
            # well as successes so an invalid checkout cannot trigger N scans.
            try:
                return proof_workflow()
            except (
                DevlegateError, GitObservationError, OSError,
                subprocess.SubprocessError, ValueError,
            ) as error:
                return error

        def screen_workflow() -> TicketStore:
            sample = sample_workflow()
            if isinstance(sample, Exception):
                raise sample.with_traceback(None)
            return sample

        tickets = {}
        if historical and targets:
            tickets = screen_workflow().by_id
        inventory_decisions = len(decisions)
        for target in targets:
            retained = (self._state.get("abandonment_retirements") or {}).get(
                target.get("ticket_id")
            )
            if retained is not None:
                resources = retained["admission"]["resources"]
                if (resources["branch"] != target.get("branch")
                        or resources["path"] != target.get("path")):
                    decisions.append({
                        "ticket_id": target["ticket_id"], "status": "blocked",
                        "reason": "abandonment cleanup differs from exact target slot",
                    })
                    continue
                if completed_only:
                    decisions.append({
                        "ticket_id": target["ticket_id"], "status": "blocked",
                        "reason": "abandonment resources are outside done-ticket "
                                  "prune policy",
                    })
                    continue
                if retained["cleanup"]["status"] == "retired":
                    decisions.append({
                        "ticket_id": target["ticket_id"], "status": "blocked",
                        "reason": "retired abandonment generation cannot authorize "
                                  "newly observed resources",
                    })
                    continue
                if apply:
                    self._finish_abandonment(target_id=target["ticket_id"],
                                             retry=not historical)
                cleanup = self._state["abandonment_retirements"][target["ticket_id"]][
                    "cleanup"
                ]
                decisions.append({"ticket_id": target["ticket_id"], **cleanup})
                continue
            if target.get("head") == "" and all(
                isinstance(target.get(field), str) and target[field]
                for field in ("ticket_id", "path", "branch")
            ):
                decisions.append(
                    {
                        "ticket_id": target["ticket_id"],
                        "status": "unproven" if completed_only else "skipped",
                        "reason": (
                            "workspace has no Git registration; execution "
                            "generation is unproven"
                        ),
                    }
                )
                continue
            if not all(
                isinstance(target.get(field), str) and target[field]
                for field in ("ticket_id", "path", "branch", "head")
            ):
                decisions.append(
                    {
                        "ticket_id": str(target.get("ticket_id", "<unknown>")),
                        "status": "skipped",
                        "reason": "workspace cleanup target identity is invalid",
                    }
                )
                continue
            ticket_id = target["ticket_id"]
            manager = ExecutionWorkspaceManager(
                self.repo,
                self.execution_worktree_root,
                ticket_id,
                runner=self._git_runtime, runtime_store=self._runtime_store,
            )
            ticket = tickets.get(ticket_id)
            if historical and ticket is not None and ticket.state != "done":
                decisions.append(
                    {
                        "ticket_id": ticket_id,
                        "status": "blocked",
                        "reason": "ticket is not durably done",
                    }
                )
                continue
            try:
                # An exact admitted cohort can lose its acknowledgement after
                # release. Observe settlement only: historical custody never
                # grants permission to repeat deletion or touch a later occupant.
                generation = target.get("generation")
                admitted = any(
                    receipt.get("method") == "cleanup-workspaces"
                    and "result" not in receipt
                    and target in receipt.get("cohort", [])
                    for receipt in self._state.get("mutable_receipts", {}).values()
                )
                if apply and admitted and generation is not None:
                    resource = ResourceBinding.from_subject(
                        manager,
                        self._runtime_store.resource_for_generation(generation),
                    )
                    if resource.custody()[0] == "released":
                        resource._validate_intent()
                        if (resource.intent["ticket_id"] != ticket_id
                                or resource.intent["path"] != target["path"]
                                or resource.intent["ref"] != (
                                    f"refs/heads/{target['branch']}"
                                )
                                or self._runtime_store.live_resources_for_ticket(
                                    ticket_id,
                                )
                                or manager.path.exists()
                                or any(
                                    p == manager.path
                                    or r.get("branch") == manager.branch
                                    for p, r in manager._registrations().items()
                                )
                                or self._resolve_commit_runtime(
                                    self.repo, resource.intent["ref"],
                                ) is not None
                                or self._git_runtime(
                                    self.repo, "symbolic-ref", "-q",
                                    resource.intent["ref"],
                                    check=False,
                                ).returncode != 1
                                or remote_ref(self.repo, self.remote_name,
                                              f"refs/heads/{manager.branch}",
                                              runner=self._git_runtime) is not None):
                            raise WorkflowBlockedError(
                                "released cleanup subject has conflicting "
                                "current resources"
                            )
                        retained = any(
                            not self._runtime_store.candidate(creator).absent
                            for creator in self._runtime_store.cycle_candidates(
                                resource.intent["execution_id"],
                            )
                        )
                        decisions.append({
                            "ticket_id": ticket_id,
                            "status": "retained" if retained else "retired",
                            "reason": ("candidate retained after local cleanup"
                                       if retained else
                                       "admitted cleanup effects already settled"),
                            "resources": {"worktree": "absent", "local_ref": "absent"},
                        })
                        continue
                manager, _workspace, _binding = self._observe_cleanup_candidate(
                    target, registrations, completed_only=completed_only,
                    screen_workflow=screen_workflow,
                )
                decision = {
                    "ticket_id": ticket_id,
                    "status": "eligible",
                    "reason": "done execution is published and disposable",
                }
                if apply:
                    retained = False
                    # The cohort sample is not authority to remove a checkout.
                    manager, current, _binding = self._observe_cleanup_candidate(
                        target, manager._registrations(), completed_only=completed_only,
                        screen_workflow=proof_workflow,
                    )
                    with self._state_write_lock:
                        if self._operator_admission_closed():
                            raise WorkflowBlockedError(
                                "service is draining; cleanup target was not admitted",
                            )
                        if current is not None:
                            manager.retire(current, target["head"])
                        # Settle this exact native cleanup before force can
                        # change owner state. The cohort is not effect authority.
                        if self._runtime_store.cycle_candidates(_binding.execution_id):
                            report = self._accepted_execution_report(
                                ticket_id, cleanup_head=target["head"], historical=True,
                            )
                            if report.execution_id != _binding.execution_id:
                                raise WorkflowBlockedError(
                                    "candidate cleanup differs from "
                                    "integrated execution",
                                )
                            integration = self._find_accepted_integration_commit(
                                ticket_id, report,
                            )
                            if integration is None:
                                raise WorkflowBlockedError(
                                    "candidate cleanup lacks exact DONE attribution",
                                )
                            retained = self._retire_done_candidates(report, integration)
                        # Ref retirement retains its own fresh exact proofs.
                        self._retire_execution_refs(
                            manager.branch, target["head"], candidate=target,
                            completed_only=completed_only,
                            cleanup_workflow=proof_workflow,
                        )
                    decision["resources"] = {
                        "worktree": "absent",
                        "local_ref": "absent",
                    }
                    decision["status"] = "retained" if retained else "retired"
                    if retained:
                        decision["candidates"] = "retained"
                        decision["reason"] = (
                            "candidate retained for unfinished consumers"
                        )
                    elif completed_only:
                        decision["reason"] = "proven done execution resources retired"
                decisions.append(decision)
            except (
                ExecutionWorkspaceError,
                ExecutionReportError,
                GitAncestryError,
                GitObservationError,
                OSError,
                subprocess.SubprocessError,
                ValueError,
                RuntimeStoreError,
                DevlegateError,
                WorkflowBlockedError,
            ) as error:
                if apply:
                    resources: dict[str, str] = {
                        "worktree": "pending",
                        "local_ref": "pending",
                    }
                    try:
                        current_registrations = manager._registrations()
                        resources["worktree"] = (
                            "present"
                            if Path(target["path"]).resolve() in current_registrations
                            or Path(target["path"]).exists()
                            else "absent"
                        )
                    except (
                        ExecutionWorkspaceError, DevlegateError, RuntimeStoreError,
                        OSError, subprocess.SubprocessError, ValueError,
                    ):
                        resources["worktree"] = "unknown"
                    try:
                        resources["local_ref"] = (
                            "present"
                            if self._resolve_commit_runtime(
                                self.repo, f"refs/heads/{target['branch']}"
                            )
                            is not None
                            else "absent"
                        )
                    except (
                        OSError,
                        subprocess.SubprocessError,
                        DevlegateError,
                    ):
                        resources["local_ref"] = "unknown"
                    decisions.append(
                        {
                            "ticket_id": ticket_id,
                            "status": "blocked",
                            "reason": str(error),
                            "resources": resources,
                        }
                    )
                    continue
                status = "skipped"
                if completed_only:
                    status = "blocked" if any(
                        word in str(error) for word in (
                            "dirty", "locked", "not durably done", "published",
                            "remote", "observe",
                        )
                    ) else "unproven"
                decisions.append({
                    "ticket_id": ticket_id, "status": status, "reason": str(error),
                })
        if completed_only:
            for target, decision in zip(
                targets, decisions[inventory_decisions:], strict=True,
            ):
                decision["identity"] = dict(target)
        return {"dry_run": not apply, "limit": limit, "decisions": decisions}

    def _prove_published_product_checkpoint(
        self, checkpoint: str | None, *, integration: str | None = None
    ) -> None:
        """Require the exact integrated checkpoint to be in published product."""
        if not isinstance(checkpoint, str) or not _is_git_identity(checkpoint):
            raise WorkflowBlockedError("accepted product checkpoint is invalid")
        if integration is not None:
            message = self._git_runtime(
                self.control_worktree,
                "show",
                "-s",
                "--format=%B",
                integration,
                check=False,
            )
            if message.returncode:
                raise WorkflowBlockedError(
                    "canonical integration checkpoint could not be observed"
                )
            checkpoint_line = f"Devlegate-Checkpoint: {checkpoint}"
            lines = {line.strip() for line in message.stdout.splitlines()}
            if (
                any(line.startswith("Devlegate-") for line in lines)
                and checkpoint_line not in lines
            ):
                raise WorkflowBlockedError(
                    "canonical integration does not name the accepted checkpoint"
                )
        try:
            product_head = remote_ref(
                self.repo,
                self.remote_name,
                f"refs/heads/{self.remote_branch}",
                runner=self._git_runtime,
            )
            if product_head is None or not (
                product_head == checkpoint
                or is_ancestor(
                    self.repo, checkpoint, product_head, runner=self._git_runtime
                )
            ):
                raise WorkflowBlockedError(
                    "accepted product checkpoint is not published"
                )
        except (GitAncestryError, GitObservationError) as error:
            raise WorkflowBlockedError(
                "published product history could not be observed"
            ) from error

    def _find_accepted_integration_commit(
        self, ticket_id: str, report: ExecutionReport | None = None, *,
        historical_head: str | None = None,
        historical_predecessor: str | None = None,
    ) -> str | None:
        result = self._git_runtime(
            self.control_worktree,
            "log",
            "--format=%H",
            *("--first-parent", "--diff-filter=A", "--no-renames")
            if historical_head is not None else (),
            f"{historical_predecessor}..{historical_head}"
            if historical_predecessor else historical_head or "HEAD",
            "--",
            f"{self.done_path}/{ticket_id}.md",
            check=False,
        )
        if result.returncode:
            raise WorkflowBlockedError(
                "canonical control history could not be observed"
            )
        commits = result.stdout.splitlines()
        # The newest done-path change establishes the current done generation.
        # Never fall back to an older integration after a requeue or edit made
        # the current generation unprovable. A historical WAL acknowledgment
        # instead names its exact predecessor and may predate several cycles.
        for commit in commits if historical_predecessor else commits[:1]:
            parents = commit_parents(
                self.control_worktree, commit, runner=self._git_runtime
            )
            if (
                parents
                and (historical_predecessor is None
                     or parents[0] == historical_predecessor)
                and self._accepted_integration_commit_is_exact(
                    commit, ticket_id, parents[0]
                )
                and (
                    report is None
                    or self._accepted_integration_commit_matches_report(
                        commit, ticket_id, report
                    )
                )
            ):
                return commit
        return None

    def _accepted_integration_commit_matches_report(
        self, commit: str, ticket_id: str, report: ExecutionReport, *,
        require_modern: bool = False,
    ) -> bool:
        """Bind a done transition to the exact accepted execution generation."""
        if report.ticket_id != ticket_id or not _is_git_identity(report.control_head):
            return False
        parents = commit_parents(
            self.control_worktree, commit, runner=self._git_runtime
        )
        if parents is None or not parents:
            return False
        try:
            if not is_ancestor(
                self.control_worktree,
                report.control_head,
                parents[0],
                runner=self._git_runtime,
            ):
                return False
        except (GitAncestryError, GitObservationError):
            raise WorkflowBlockedError(
                "accepted execution control lineage could not be observed"
            )
        shown = self._git_runtime(
            self.control_worktree,
            "show",
            "-s",
            "--format=%B",
            commit,
            check=False,
        )
        if shown.returncode:
            raise WorkflowBlockedError(
                "canonical integration commit message could not be observed"
            )
        lines = [line.strip() for line in shown.stdout.splitlines()]
        executions = [
            line for line in lines if line.startswith("Devlegate-Execution:")
        ]
        checkpoints = [
            line for line in lines if line.startswith("Devlegate-Checkpoint:")
        ]
        if (executions == [f"Devlegate-Execution: {report.execution_id}"]
                and checkpoints == [f"Devlegate-Checkpoint: {report.workspace_head}"]):
            return True
        if require_modern or any(line.startswith("Devlegate-") for line in lines):
            return False
        return self._trailerless_integration_matches_report(
            ticket_id, report, parents[0]
        )

    def _trailerless_integration_matches_report(
        self,
        ticket_id: str,
        report: ExecutionReport,
        accepted_commit: str,
    ) -> bool:
        """Require an uninterrupted legacy admission-to-done lineage.

        A trailerless done commit cannot name its execution.  Its immediate
        accepted parent must therefore have been created directly from this
        report's exact atomic admission; an older report cannot cross a
        completed/requeued generation merely by being an ancestor.
        """
        report_path = f"executions/{ticket_id}/{report.execution_id}.json"
        try:
            admission = file_history_commit(
                self.control_worktree,
                accepted_commit,
                report_path,
                runner=self._git_runtime,
            )
            accepted_parents = commit_parents(
                self.control_worktree, accepted_commit, runner=self._git_runtime
            )
            if (
                admission is None
                or accepted_parents is None
                or len(accepted_parents) != 1
                or accepted_parents[0] != admission
                or not lifecycle_commit_is_exact(
                    self.control_worktree,
                    admission,
                    report,
                    todo_path=self.todo_path,
                    review_path=self.review_path,
                    runner=self._git_runtime,
                )
            ):
                return False
            return set(
                commit_changes(
                    self.control_worktree, accepted_commit, runner=self._git_runtime
                )
            ) == {
                f"D\t{self.review_path}/{ticket_id}.md",
                f"A\t{self.accepted_path}/{ticket_id}.md",
            }
        except GitObservationError:
            raise WorkflowBlockedError(
                "accepted execution control lineage could not be observed"
            ) from None

    def _complete_accepted(self, ticket_id: str, expected_head: str) -> str:
        persisted, control_revision = self._runtime_store.observe()
        if persisted != self._state:
            raise WorkflowBlockedError("delivery owner changed before control proof")
        current = self._resolve_commit_runtime(self.control_worktree, "HEAD")
        if not _is_git_identity(expected_head):
            raise WorkflowBlockedError(
                "accepted integration control identity is invalid"
            )
        delivery = self._state.get("delivery")
        if not isinstance(delivery, dict) or delivery["ticket_id"] != ticket_id:
            raise WorkflowBlockedError("control completion has no exact delivery")
        _publication, report = self._published_report(str(delivery["execution_id"]))
        if report.ticket_id != ticket_id:
            raise WorkflowBlockedError("delivery DONE subject names another ticket")
        target = delivery.get("done_commit")
        if target is not None:
            classification, observed = self._observe_accepted_control_integration(
                ticket_id, expected_head, current, None, report=report,
            )
            if classification == "remote_exact_published" and observed == target:
                return str(target)
            if classification != "local_exact_unpublished" or observed != target:
                raise WorkflowBlockedError("exact delivery DONE publication is unknown")
        store = self._ticket_store(head=current, require_clean=True)
        ticket = store.by_id.get(ticket_id)
        if ticket is None:
            raise WorkflowBlockedError("accepted ticket disappeared during integration")
        if ticket.state == "done":
            classification, commit = self._observe_accepted_control_integration(
                ticket_id, expected_head, current, None, report=report,
            )
            if classification == "local_exact_unpublished" and commit is not None:
                if target is None:
                    self._save_state("idle", delivery_update=DeliveryUpdate(
                        str(delivery["execution_id"]), done_commit=commit,
                    ))
                push = push_refs(
                    self.control_worktree,
                    self.remote_name,
                    f"{commit}:refs/heads/{self.control_branch}",
                    options=(
                        f"--force-with-lease=refs/heads/{self.control_branch}:{expected_head}",
                    ),
                    runner=self._git_runtime,
                )
                if push.returncode:
                    classification, published = (
                        self._observe_accepted_control_integration(
                            ticket_id, expected_head, current, None, report=report,
                        )
                    )
                    if (
                        classification != "remote_exact_published"
                        or published != commit
                    ):
                        raise WorkflowBlockedError(
                            push.stderr.strip()
                            or "control branch changed during accepted publication"
                        )
                classification, commit = self._observe_accepted_control_integration(
                    ticket_id, expected_head, current, None, report=report,
                )
            if classification not in {"remote_exact_published"}:
                raise WorkflowBlockedError(
                    "accepted integration control lineage is ambiguous"
                )
            assert commit is not None
            # Cleanup consumes the exact settled effect, not a later observed
            # descendant that merely proves the publication is still canonical.
            return commit
        if ticket.state != "accepted":
            raise WorkflowBlockedError("accepted ticket changed during integration")
        if current != expected_head:
            expected_head = self._recover_accepted_control_predecessor(
                ticket_id, report, expected_head, current
            )
            _persisted, control_revision = self._runtime_store.observe()
        try:
            remote_head = remote_ref(
                self.control_worktree,
                self.remote_name,
                f"refs/heads/{self.control_branch}",
                runner=self._git_runtime,
            )
        except GitObservationError as error:
            raise WorkflowBlockedError(
                "control remote could not be observed during accepted integration"
            ) from error
        if remote_head != expected_head:
            raise WorkflowBlockedError(
                "control branch changed during accepted integration"
            )
        self._save_state("idle", delivery_update=DeliveryUpdate(
            report.execution_id, control_parent=expected_head,
        ), expected_store_revision=control_revision)
        _persisted, control_revision = self._runtime_store.observe()
        target = self.control_worktree / self.done_path / f"{ticket_id}.md"
        validate_workflow_transition(ticket, "done")
        ticket.path.rename(target)
        add_all(self.control_worktree, option="-A", runner=self._git_runtime)
        commit = git_commit(
            self.control_worktree,
            integration_message(
                ticket_id,
                ticket.title,
                report.execution_id,
                (
                    report.result.claim.summary
                    if report.result.claim is not None
                    else report.result.reason
                ),
                report.workspace_head or "",
            ),
            runner=self._git_runtime,
        )
        if commit.returncode:
            raise DevlegateError(
                commit.stderr.strip() or "cannot create control transition"
            )
        commit_head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
        if commit_head is None:
            raise WorkflowBlockedError("created control transition has no HEAD")
        if (not self._accepted_integration_commit_is_exact(
            commit_head, ticket_id, expected_head,
        ) or not self._accepted_integration_commit_matches_report(
            commit_head, ticket_id, report, require_modern=True,
        )):
            raise WorkflowBlockedError(
                "created accepted integration commit is not exact"
            )
        self._save_state("idle", delivery_update=DeliveryUpdate(
            report.execution_id, done_commit=commit_head,
        ), expected_store_revision=control_revision)
        push = push_refs(
            self.control_worktree,
            self.remote_name,
            f"{commit_head}:refs/heads/{self.control_branch}",
            options=(
                f"--force-with-lease=refs/heads/{self.control_branch}:{expected_head}",
            ),
            runner=self._git_runtime,
        )
        classification, published = self._observe_accepted_control_integration(
            ticket_id, expected_head, commit_head, None, report=report,
        )
        if classification != "remote_exact_published" or published != commit_head:
            raise WorkflowBlockedError(
                push.stderr.strip()
                or "control branch changed during accepted publication"
            )
        return commit_head

    def _recover_accepted_control_predecessor(
        self,
        ticket_id: str,
        report: ExecutionReport,
        expected_predecessor: str,
        current_head: str | None,
    ) -> str:
        """Adopt a verified service control descendant as this transition's parent.

        ``control_head`` remains the immutable execution-admission identity.  This
        records the separately verified current predecessor before changing the
        ticket, so a crash cannot turn unrelated control history into provenance.
        """
        pending = self._state.get("delivery")
        if (
            not isinstance(pending, dict)
            or pending.get("ticket_id") != ticket_id
            or pending.get("checkpoint") != report.workspace_head
            or not _is_git_identity(current_head)
        ):
            raise WorkflowBlockedError("accepted integration recovery is ambiguous")
        historical_head = pending.get("control_head")
        saved_predecessor = pending.get("control_predecessor")
        if not _is_git_identity(historical_head) or not _is_git_identity(
            expected_predecessor
        ):
            raise WorkflowBlockedError("accepted integration recovery is ambiguous")
        if saved_predecessor is None:
            saved_predecessor = historical_head
        if saved_predecessor != expected_predecessor:
            raise WorkflowBlockedError(
                "control HEAD changed during accepted integration"
            )
        persisted, control_revision = self._runtime_store.observe()
        if persisted != self._state:
            raise WorkflowBlockedError(
                "delivery owner changed before control revalidation"
            )
        try:
            remote_head = remote_ref(
                self.control_worktree,
                self.remote_name,
                f"refs/heads/{self.control_branch}",
                runner=self._git_runtime,
            )
            if remote_head != current_head:
                raise WorkflowBlockedError(
                    "control branch changed during accepted integration"
                )
            if not is_ancestor(
                self.control_worktree,
                historical_head,
                current_head,
                runner=self._git_runtime,
            ):
                raise WorkflowBlockedError(
                    "accepted integration control history diverged"
                )
            accepted_path = f"{self.accepted_path}/{ticket_id}.md"
            historical_ticket = path_object(
                self.control_worktree,
                historical_head,
                accepted_path,
                runner=self._git_runtime,
            )
            current_ticket = path_object(
                self.control_worktree,
                current_head,
                accepted_path,
                runner=self._git_runtime,
            )
            historical_evidence = path_object(
                self.control_worktree,
                historical_head,
                f"executions/{ticket_id}",
                runner=self._git_runtime,
            )
            current_evidence = path_object(
                self.control_worktree,
                current_head,
                f"executions/{ticket_id}",
                runner=self._git_runtime,
            )
            if (
                historical_ticket is None
                or historical_ticket != current_ticket
                or historical_evidence is None
                or historical_evidence != current_evidence
            ):
                raise WorkflowBlockedError("accepted ticket changed during integration")
        except (GitAncestryError, GitObservationError) as error:
            raise WorkflowBlockedError(
                "accepted integration control ancestry could not be observed"
            ) from error
        store = self._ticket_store(head=current_head, require_clean=True)
        ticket = store.by_id.get(ticket_id)
        if (
            ticket is None
            or ticket.state != "accepted"
            or any(
                store.by_id.get(dependency) is None
                or store.by_id[dependency].state != "done"
                for dependency in ticket.depends_on
            )
        ):
            raise WorkflowBlockedError("accepted integration eligibility changed")
        # A dependency becoming done after admission must not make an old
        # accepted integration newly eligible. Its completed ticket identity is
        # part of the control generation we are adopting.
        try:
            for dependency in ticket.depends_on:
                historical_dependency = path_object(
                    self.control_worktree,
                    historical_head,
                    f"{self.done_path}/{dependency}.md",
                    runner=self._git_runtime,
                )
                current_dependency = path_object(
                    self.control_worktree,
                    current_head,
                    f"{self.done_path}/{dependency}.md",
                    runner=self._git_runtime,
                )
                if (
                    historical_dependency is None
                    or historical_dependency != current_dependency
                ):
                    raise WorkflowBlockedError(
                        "accepted integration eligibility changed"
                    )
        except GitObservationError as error:
            raise WorkflowBlockedError(
                "accepted integration control ancestry could not be observed"
            ) from error
        self._save_state("idle", delivery_update=DeliveryUpdate(
            report.execution_id, control_parent=current_head,
        ), expected_store_revision=control_revision)
        return current_head

    def _observe_accepted_control_integration(
        self,
        ticket_id: str,
        expected_parent: str,
        local_head: str,
        remote_head: str | None,
        *,
        report: ExecutionReport | None = None,
    ) -> tuple[str, str | None]:
        if report is None:
            delivery = self._state.get("delivery")
            if not isinstance(delivery, dict) or delivery["ticket_id"] != ticket_id:
                return "ambiguous", None
            _publication, report = self._published_report(str(delivery["execution_id"]))
        if not _is_git_identity(expected_parent) or not _is_git_identity(local_head):
            return "ambiguous", None
        if remote_head is None:
            remote_head = remote_ref(
                self.control_worktree,
                self.remote_name,
                f"refs/heads/{self.control_branch}",
                runner=self._git_runtime,
            )
            if remote_head is None:
                return "ambiguous", None
        if not _is_git_identity(remote_head):
            return "ambiguous", None
        if remote_head == expected_parent:
            if local_head == expected_parent:
                return "not_applied", None
            if self._accepted_integration_commit_is_exact(
                local_head, ticket_id, expected_parent
            ) and self._accepted_integration_commit_matches_report(
                local_head, ticket_id, report, require_modern=True,
            ):
                return "local_exact_unpublished", local_head
            return "ambiguous", None
        try:
            descendants = commit_range(
                self.control_worktree,
                f"{expected_parent}..{remote_head}",
                reverse=True,
                runner=self._git_runtime,
            )
        except GitObservationError:
            return "ambiguous", None
        if not descendants:
            return "ambiguous", None
        candidate = descendants[0]
        if self._accepted_integration_commit_is_exact(
            candidate, ticket_id, expected_parent
        ) and self._accepted_integration_commit_matches_report(
            candidate, ticket_id, report, require_modern=True,
        ):
            return "remote_exact_published", candidate
        return "ambiguous", None

    def _accepted_integration_commit_is_exact(
        self, commit: str, ticket_id: str, expected_parent: str
    ) -> bool:
        parents = commit_parents(
            self.control_worktree, commit, runner=self._git_runtime
        )
        if parents != (expected_parent,):
            return False
        expected = {
            f"D\t{self.accepted_path}/{ticket_id}.md",
            f"A\t{self.done_path}/{ticket_id}.md",
        }
        try:
            names = commit_changes(
                self.control_worktree, commit, runner=self._git_runtime
            )
        except GitObservationError:
            return False
        if set(names) != expected:
            return False
        before = path_object(
            self.control_worktree,
            parents[0],
            f"{self.accepted_path}/{ticket_id}.md",
            runner=self._git_runtime,
        )
        after = path_object(
            self.control_worktree,
            commit,
            f"{self.done_path}/{ticket_id}.md",
            runner=self._git_runtime,
        )
        return before is not None and before == after

    @staticmethod
    def _reconciliation_evidence_ref(ticket_id: str, execution_id: str) -> str:
        return reconciliation_evidence_ref(ticket_id, execution_id)

    @staticmethod
    def _drop_evidence_ref(ticket_id: str, execution_id: str) -> str:
        return f"refs/devlegate/executions/{ticket_id}/{execution_id}"

    @staticmethod
    def _drop_disposition_ref(ticket_id: str, execution_id: str) -> str:
        return f"refs/devlegate/dispositions/{ticket_id}/{execution_id}"

    def _read_drop_disposition(
        self, ticket_id: str, execution_id: str
    ) -> dict[str, object] | None:
        ref = self._drop_disposition_ref(ticket_id, execution_id)
        object_id = resolve_object(self.repo, ref, runner=self._git_runtime)
        if object_id is None:
            return None
        object = read_object(self.repo, object_id, runner=self._git_runtime)
        if object is None or object[0] != "blob":
            raise DevlegateError("drop disposition ref does not point to a blob")
        try:
            value = json.loads(object[1])
        except json.JSONDecodeError as error:
            raise DevlegateError("drop disposition blob is invalid") from error
        if not isinstance(value, dict):
            raise DevlegateError("drop disposition must be an object")
        return value

    def _drop_disposition_payload(
        self, report: ExecutionReport, checkpoint: str
    ) -> dict[str, object]:
        return self._drop_disposition_payload_for(
            report, checkpoint, disposition="dropped"
        )

    def _drop_disposition_payload_for(
        self,
        report: ExecutionReport,
        checkpoint: str,
        *,
        disposition: str,
    ) -> dict[str, object]:
        return {
            "schema": "devlegate.execution-disposition.v1",
            "execution_id": report.execution_id,
            "ticket_id": report.ticket_id,
            "control_head": report.control_head,
            "code_base_head": report.code_base_head,
            "execution_branch": report.execution_branch,
            "checkpoint": checkpoint,
            "worker_conclusion": report.result.conclusion,
            "execution_report": report.as_dict(),
            "disposition": disposition,
            "reason": "control authority withdrawn",
        }

    def _persist_drop_intent(self, report: ExecutionReport) -> None:
        checkpoint = report.workspace_head
        if not isinstance(checkpoint, str) or not checkpoint:
            raise DevlegateError("drop execution checkpoint identity is missing")
        payload = self._drop_disposition_payload_for(
            report, checkpoint, disposition="dropping"
        )
        existing = self._read_drop_disposition(report.ticket_id, report.execution_id)
        if existing is not None:
            if existing.get("disposition") == "dropped":
                return
            if existing != payload:
                raise DevlegateError("drop disposition intent is inconsistent")
            return
        if self._stop_before_admission():
            raise AdmissionRejected("draining",
                "service is draining; fresh DROP intent was not admitted",
            )
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
        blob = hash_object(self.repo, encoded, runner=self._git_runtime)
        if blob.returncode or not blob.stdout.strip():
            raise DevlegateError("cannot persist drop disposition intent")
        updated = update_ref(
            self.repo,
            self._drop_disposition_ref(report.ticket_id, report.execution_id),
            blob.stdout.strip(),
            runner=self._git_runtime,
        )
        if updated.returncode:
            reread = self._read_drop_disposition(report.ticket_id, report.execution_id)
            if reread != payload:
                raise DevlegateError("cannot publish drop disposition intent")

    def _pin_drop_evidence(self, report: ExecutionReport) -> dict[str, object]:
        checkpoint = report.workspace_head
        if not isinstance(checkpoint, str) or not checkpoint:
            raise DevlegateError("drop execution checkpoint identity is missing")
        evidence_ref = self._drop_evidence_ref(report.ticket_id, report.execution_id)
        binding = self._execution_generation_binding()
        self._require_report_generation_identity(report, binding)
        try:
            try:
                require_pin(binding, {
                    "location": "local", "ref": evidence_ref, "head": checkpoint,
                })
            except MissingPin:
                # Only current custody can create/settle the initial pin. Exact
                # DROP recovery with retiring custody requires a settled fact;
                # its disposition cannot authorize manufacturing missing proof.
                create_pin(binding, evidence_ref, checkpoint)
        except (EvidenceError, ExecutionWorkspaceError, OSError) as error:
            raise DevlegateError(f"drop pin ownership refused: {error}") from error
        payload = self._drop_disposition_payload(report, checkpoint)
        existing = self._read_drop_disposition(report.ticket_id, report.execution_id)
        if existing is not None:
            if existing.get("disposition") == "dropped" and existing != payload:
                raise DevlegateError("drop disposition evidence is inconsistent")
            if existing.get("disposition") not in {"dropping", "dropped"}:
                raise DevlegateError("drop disposition evidence is inconsistent")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
        blob = hash_object(self.repo, encoded, runner=self._git_runtime)
        if blob.returncode or not blob.stdout.strip():
            raise DevlegateError("cannot persist drop disposition evidence")
        disposition_ref = self._drop_disposition_ref(
            report.ticket_id, report.execution_id
        )
        updated = update_ref(
            self.repo, disposition_ref, blob.stdout.strip(), runner=self._git_runtime
        )
        if updated.returncode:
            reread = self._read_drop_disposition(report.ticket_id, report.execution_id)
            if reread != payload:
                raise DevlegateError("cannot publish drop disposition evidence")
        return payload

    def _drop_already_completed(self, ticket_id: str, execution_id: str) -> bool:
        payload = self._read_drop_disposition(ticket_id, execution_id)
        if payload is None:
            return False
        if (
            payload.get("disposition") not in {"dropping", "dropped"}
            or payload.get("ticket_id") != ticket_id
            or payload.get("execution_id") != execution_id
        ):
            raise DevlegateError("execution disposition is invalid")
        if payload.get("disposition") == "dropping":
            return False
        evidence = resolve_commit(
            self.repo,
            self._drop_evidence_ref(ticket_id, execution_id),
            runner=self._git_runtime,
        )
        if evidence != payload.get("checkpoint"):
            raise DevlegateError("completed drop has inconsistent checkpoint evidence")
        return not (
            self._state.get("phase") in {"agent_pending", "agent_running"}
            and self._state.get("execution_id") == execution_id
        )

    def _validate_drop_evidence(
        self, ticket_id: str, execution_id: str
    ) -> tuple[ExecutionReport, ExecutionWorkspace]:
        pending = self._state.get("pending_execution_report")
        try:
            report = ExecutionReport.from_dict(pending)
        except ExecutionReportError as error:
            raise DevlegateError(
                "drop requires a valid pending execution report"
            ) from error
        if report.ticket_id != ticket_id or report.execution_id != execution_id:
            raise DevlegateError("pending report does not match requested execution")
        self._report_matches_execution_binding(report)
        if report.workspace_head is None:
            raise DevlegateError("drop requires a checkpoint identity")
        binding = self._execution_generation_binding()
        binding._validate_intent()
        self._require_report_generation_identity(report, binding)
        binding.require_worker_retirement()
        # DROP may cancel a stopped checkpoint before candidate creation. Local
        # worker/checkpoint and pin proofs remain mandatory; remote availability
        # is settled by the candidate retirement intent after cycle disposition.
        source = self._runtime_store.execution_source(execution_id)
        if source is not None and (
            source.checkpoint != report.workspace_head
            or source.effective_base != report.code_base_head
        ):
            raise DevlegateError("drop source attribution differs from checkpoint")
        if self._observe_remote_head(report.execution_branch) is not None:
            raise DevlegateError(
                "foreign remote work branch requires operator disposition",
            )
        existing = self._read_drop_disposition(ticket_id, execution_id)
        if existing is not None and existing not in (
            self._drop_disposition_payload_for(
                report, report.workspace_head, disposition="dropping"
            ),
            self._drop_disposition_payload(report, report.workspace_head),
        ):
            raise DevlegateError("drop disposition does not match the active execution")
        # A disposition alone does not establish that the checkpoint was pinned.
        # Only the independently receipted pin permits replay after resource loss.
        allow_missing_remote = False
        if existing is not None:
            try:
                require_pin(binding, {
                    "location": "local",
                    "ref": self._drop_evidence_ref(ticket_id, execution_id),
                    "head": report.workspace_head,
                })
            except MissingPin as error:
                if existing.get("disposition") == "dropped":
                    raise DevlegateError(
                        "dropped execution pin receipt is missing"
                    ) from error
            else:
                allow_missing_remote = existing.get("disposition") == "dropped"
        workspace = self._drop_workspace_from_state(report)
        if workspace.head != report.workspace_head:
            raise DevlegateError("execution worktree does not match its checkpoint")
        start_head = self._state.get("execution_start_head")
        if not isinstance(start_head, str) or not start_head:
            raise DevlegateError("drop execution start identity is incomplete")
        if workspace.path.exists():
            proven = binding.require_local(clean=True, read_only=True)
            if proven.head != report.workspace_head:
                raise DevlegateError("drop generation checkpoint is inconsistent")
            if not self._checkpoint_commit_is_exact(
                workspace, report.workspace_head, start_head
            ):
                raise DevlegateError("execution checkpoint evidence is ambiguous")
        elif not allow_missing_remote:
            raise DevlegateError("execution worktree is missing")
        else:
            binding.require_ref(report.workspace_head)
            evidence = resolve_commit(
                self.repo,
                self._drop_evidence_ref(ticket_id, execution_id),
                runner=self._git_runtime,
            )
            if evidence != report.workspace_head:
                raise DevlegateError("retired execution checkpoint evidence is invalid")
        return report, workspace

    def _drop_workspace_from_state(self, report: ExecutionReport) -> ExecutionWorkspace:
        ticket_id = self._bound_ticket_id()
        base_head = self._state.get("execution_base_head")
        branch = self._state.get("execution_branch")
        path = self._state.get("execution_path")
        if not all(
            isinstance(value, str) and value
            for value in (ticket_id, base_head, branch, path)
        ):
            raise DevlegateError("drop execution workspace binding is incomplete")
        manager = self._execution_generation_binding().manager
        if branch != manager.branch or Path(path) != manager.path:
            raise DevlegateError("drop execution workspace binding is invalid")
        registrations = manager._registrations()
        registration = registrations.get(manager.path.resolve())
        if registration is not None:
            try:
                return manager._validate_existing(registration, base_head)
            except (ExecutionWorkspaceError, OSError) as error:
                raise DevlegateError(str(error)) from error
        branch_path = next(
            (
                registered
                for registered, item in registrations.items()
                if item.get("branch") == manager.branch
            ),
            None,
        )
        if branch_path is not None or manager.path.exists():
            raise DevlegateError("drop execution workspace topology is ambiguous")
        return ExecutionWorkspace(
            report.ticket_id,
            manager.branch,
            manager.path,
            report.workspace_head or "",
            base_head,
            False,
        )

    def _retire_drop_workspace(
        self, report: ExecutionReport, workspace: ExecutionWorkspace
    ) -> None:
        expected = report.workspace_head
        if expected is None:
            raise DevlegateError("drop execution checkpoint identity is missing")
        binding = self._execution_generation_binding()
        self._require_report_generation_identity(report, binding)
        binding.require_ref(expected)
        binding.require_worker_retirement()
        if self._observe_remote_head(report.execution_branch) is not None:
            raise DevlegateError(
                "foreign remote work branch requires operator disposition",
            )
        binding.retire_custody()
        manager = binding.manager
        try:
            if workspace.path.exists():
                from devlegate.workspace_application import (
                    retain_workspace_dependencies,
                )

                # Last-source boundary, including recovery of a settled DROP pin.
                # Gitlinks in the main checkpoint do not root nested commit objects.
                retain_workspace_dependencies(
                    self.repo, workspace.path, expected, runner=self._git_runtime,
                )
            manager.retire(workspace, expected)
        except ExecutionWorkspaceError as error:
            raise DevlegateError(
                f"cannot retire execution worktree: {error}"
            ) from error
        local_ref = f"refs/heads/{report.execution_branch}"
        local_head = self._resolve_commit_runtime(self.repo, local_ref)
        if local_head is not None and local_head != expected:
            raise DevlegateError("local execution branch changed before drop")
        if local_head is not None:
            removed = delete_branch_if_unoccupied(
                self.repo, report.execution_branch, expected_head=expected,
                runner=self._git_runtime,
            )
            if removed.returncode:
                raise DevlegateError(
                    removed.stderr.strip() or "cannot retire local execution branch"
                )

    def _discard_operation_tickets(self):
        held = set()
        if self._state.get("phase") in {"agent_pending", "agent_running"}:
            ticket = self._bound_ticket_id()
            if ticket is not None:
                held.add(ticket)
        # REWORK and transfer progress have no ticket_id slot. The admitted
        # source execution, not a copied field or the current workspace name,
        # identifies the retained source across installation/restart cuts.
        rework = self._state.get("rework_provenance")
        if isinstance(rework, dict):
            held.add(self._execution_admission(
                rework["previous_execution_id"],
            ).ticket_id)
        for name in ("reconciliation", "automatic_retry", "delivery"):
            dependency = self._state.get(name)
            if isinstance(dependency, dict) and isinstance(
                dependency.get("ticket_id"), str,
            ):
                held.add(dependency["ticket_id"])
        return held

    def _discard_has_operation_consumer(self, ticket_id):
        return ticket_id in self._discard_operation_tickets()

    def _require_abandonment_remote_authority(self):
        policy = self._git_runtime(
            self.repo, "config", "--get", "devlegate.abandonmentRemoteAuthority",
            check=False,
        )
        if policy.returncode not in {0, 1} or (
            policy.returncode == 0 and policy.stdout.strip() != "leased"
        ):
            raise WorkflowBlockedError(
                "remote requires manual authority; retained without deletion"
            )

    def _retire_discard_candidates(self, execution_id, *, kind, authority):
        """Finish the native remote effect after an exact operation closes a cycle.

        A discarded cycle is not a delivered cycle. SQL retains that distinction
        and refuses retirement while any attributed consumer is still open or
        lacks a delivery/discard settlement. Local operation pins independently
        retain discarded checkpoints for inspection and cleanup recovery.
        """
        admission = self._execution_admission(execution_id)

        def has_operation_consumer():
            return self._discard_has_operation_consumer(admission.ticket_id)

        def require_finished():
            self._assert_repository_owner()
            if kind == "drop":
                disposition = self._drop_disposition_ref(
                    admission.ticket_id, execution_id,
                )
                if resolve_object(self.repo, disposition, runner=self._git_runtime) != (
                    authority
                ) or not self._drop_already_completed(
                    admission.ticket_id, execution_id,
                ):
                    raise WorkflowBlockedError("exact DROP disposition is unavailable")
                payload = self._read_drop_disposition(admission.ticket_id, execution_id)
                report = ExecutionReport.from_dict(payload["execution_report"])
                manager = self.recovery_workspace_manager(admission.ticket_id)
                binding = ResourceBinding.for_execution(manager, execution_id)
                self._require_report_generation_identity(report, binding)
                binding.require_worker_retirement()
                require_pin(binding, {
                    "location": "local",
                    "ref": self._drop_evidence_ref(admission.ticket_id, execution_id),
                    "head": report.workspace_head,
                })
            if has_operation_consumer():
                raise WorkflowBlockedError("candidate has an operation consumer")
            if (candidate.retirement_kind or kind) == "abandonment":
                self._require_abandonment_remote_authority()

        settled = False
        for creator in self._runtime_store.cycle_candidates(execution_id):
            candidate = self._runtime_store.candidate(creator)
            if candidate.absent:
                continue
            # Legitimate retention must not block the operation's own disposition,
            # trigger remote observations on every idle tick, or become delete
            # authority. Native replay selects this source once consumers finish.
            if (has_operation_consumer()
                    or not self._runtime_store.candidate_consumers_settled(creator)):
                continue
            # A prior operation may already have authorized this exact ref. Its
            # authority remains immutable across later cleanup/reopen attempts.
            try:
                self._checkpoint_candidates().retire(
                    creator, kind=candidate.retirement_kind or kind,
                    control=candidate.retirement_control or authority,
                    require_consumers_finished=require_finished,
                )
                settled = True
            except RuntimeStoreError as error:
                raise WorkflowBlockedError(str(error)) from error
        return settled

    def _require_cycle_candidate_disposal(self, execution_id):
        try:
            for creator in self._runtime_store.cycle_candidates(execution_id):
                if not self._runtime_store.candidate(creator).absent:
                    self._checkpoint_candidates().require_disposable(creator)
        except RuntimeStoreError as error:
            raise WorkflowBlockedError(str(error)) from error

    def _drop_owned(self, ticket_id: str, execution_id: str | None) -> None:
        if not isinstance(execution_id, str) or not execution_id:
            raise DevlegateError("drop requires an exact execution identity")
        if self._drop_already_completed(ticket_id, execution_id):
            authority = resolve_object(
                self.repo, self._drop_disposition_ref(ticket_id, execution_id),
                runner=self._git_runtime,
            )
            self._retire_discard_candidates(
                execution_id, kind="drop", authority=authority,
            )
            return
        validated = self._validate_drop_admission(ticket_id, execution_id)
        assert validated is not None
        report, workspace = validated
        self._persist_drop_intent(report)
        self._pin_drop_evidence(report)
        self._retire_drop_workspace(report, workspace)
        self._owned_execution_id = None
        self._save_state(
            "idle", clear_execution=True, close_cycles=(report.execution_id,),
            release_resources=(report.resource_generation,),
            cycle_discard=(report.execution_id, "drop", resolve_object(
                self.repo, self._drop_disposition_ref(ticket_id, execution_id),
                runner=self._git_runtime,
            )),
        )
        self._retire_discard_candidates(
            execution_id, kind="drop", authority=resolve_object(
                self.repo, self._drop_disposition_ref(ticket_id, execution_id),
                runner=self._git_runtime,
            ),
        )

    def _observe_product_generation(
        self, admitted_head: str, *, runner: GitRunner | None = None
    ) -> dict[str, object]:
        runner = self._git_runtime if runner is None else runner
        try:
            branch = branch_name(self.repo, runner=runner)
            local_head = resolve_commit(self.repo, "HEAD", runner=runner) or ""
            dirty = bool(working_tree_status(self.repo, runner=runner))
        except GitObservationError:
            branch = None
            local_head = ""
            dirty = True
        fetch = fetch_ref(
            self.repo,
            self.remote_name,
            self.remote_branch,
            prune=True,
            runner=runner,
        )
        remote_head = (
            resolve_commit(
                self.repo, f"{self.remote_name}/{self.remote_branch}", runner=runner
            )
            if fetch.returncode == 0
            else None
        ) or ""
        branch_ok = branch == self.current_branch
        observation = []
        if not branch_ok:
            observation.append("wrong product branch or detached checkout")
        if dirty:
            observation.append("product checkout is dirty")
        remote_observable = bool(fetch.returncode == 0 and remote_head)
        if not remote_observable:
            observation.append("product remote could not be observed")
        if local_head and local_head != admitted_head:
            observation.append("local product HEAD advanced")
        if remote_head and remote_head != admitted_head:
            observation.append("remote product HEAD advanced")
        target_eligible = branch_ok and not dirty and bool(local_head and remote_head)
        stable = (
            target_eligible
            and local_head == admitted_head
            and remote_head == admitted_head
        )
        if not branch_ok or dirty or (local_head and local_head != admitted_head):
            classification = "unsafe-local"
        elif not local_head or not remote_observable:
            classification = "unobservable"
        elif stable:
            classification = "stable"
        else:
            classification = "changed"
        return {
            "classification": classification,
            "stable": stable,
            "branch": branch,
            "local_head": local_head,
            "remote_head": remote_head,
            "dirty": dirty,
            "target_eligible": target_eligible,
            "reason": "; ".join(observation) if observation else "stable",
        }

    def _persist_product_reconciliation(
        self,
        report: ExecutionReport,
        product: dict[str, object],
        *,
        allow_base_fallback: bool = False,
    ) -> str:
        if self._stop_requested():
            state = getattr(self, "_state", {})
            if (
                state.get("phase") != "agent_running"
                or state.get("execution_id") != report.execution_id
                or self._bound_ticket_id(state) != report.ticket_id
            ):
                raise ShutdownInterrupted
        product_remote_head = product["remote_head"]
        if not allow_base_fallback and (
            not isinstance(product_remote_head, str) or not product_remote_head
        ):
            raise WorkflowBlockedError(
                "changed product lacks an observed remote identity"
            )
        observed_product = (
            product["local_head"]
            if product["local_head"] != report.code_base_head
            else product_remote_head
        )
        if allow_base_fallback and not observed_product:
            observed_product = report.code_base_head
        if not isinstance(observed_product, str) or not observed_product:
            raise WorkflowBlockedError("changed product lacks an observed identity")
        if not isinstance(report.workspace_head, str) or not report.workspace_head:
            raise WorkflowBlockedError("execution checkpoint identity is missing")
        evidence_ref = self._reconciliation_evidence_ref(
            report.ticket_id, report.execution_id
        )
        if report.resource_generation is not None:
            manager = ExecutionWorkspaceManager(
                self.repo, self.execution_worktree_root, report.ticket_id,
                runner=self._git_runtime, runtime_store=self._runtime_store,
            )
            binding = ResourceBinding.for_execution(manager, report.execution_id)
            if binding.intent["generation"] != report.resource_generation:
                raise DevlegateError(
                    "reconciliation pin generation differs from report"
                )
            self._receipt_code_pin(binding, evidence_ref, report.workspace_head)
        existing_evidence = resolve_commit(
            self.repo, evidence_ref, runner=self._git_runtime
        )
        if existing_evidence is not None and existing_evidence != report.workspace_head:
            raise WorkflowBlockedError("reconciliation evidence ref is inconsistent")
        if existing_evidence is None:
            create_ref_if_absent(
                self.repo,
                evidence_ref,
                report.workspace_head,
                runner=self._git_runtime,
            )
        observed_evidence = resolve_commit(
            self.repo, evidence_ref, runner=self._git_runtime
        )
        if observed_evidence is not None and observed_evidence != report.workspace_head:
            raise WorkflowBlockedError("reconciliation evidence ref is inconsistent")
        if observed_evidence != report.workspace_head:
            raise WorkflowBlockedError(
                "cannot pin reconciliation worker checkpoint evidence"
            )
        reconciliation = {
            "status": "pending",
            "reason": product["reason"],
            "resolution": None,
            "ticket_id": report.ticket_id,
            "execution_id": report.execution_id,
            "original_base": report.code_base_head,
            "observed_product": observed_product,
            "worker_checkpoint": report.workspace_head,
            "product_remote_head": product_remote_head,
            "control_head": self._execution_admission().admitted_control,
            "execution_branch": report.execution_branch,
            "execution_path": report.execution_path,
            "evidence_ref": evidence_ref,
            "product_branch": product["branch"] or "",
            "product_local_head": product["local_head"],
            "product_dirty": product["dirty"],
            "product_observation": product["reason"],
            "product_target_eligible": product["target_eligible"],
            "execution_report": report.as_dict(),
            "interruption_kind": self._state.get("execution_interruption_kind"),
        }
        self._save_state(
            "idle",
            handled_remote_head=product_remote_head,
            handled_control_head=str(self._state["control_head"]),
            reconciliation=reconciliation,
        )
        return observed_product

    def _report_matches_execution_state(self, report: ExecutionReport) -> None:
        self._report_matches_execution_binding(report)
        if not isinstance(report.workspace_head, str) or not report.workspace_head:
            raise WorkflowBlockedError("execution checkpoint identity is missing")
        self._require_report_source(report, available=True)

    def _require_report_generation_identity(
        self, report: ExecutionReport, binding: ResourceBinding | None = None
    ) -> None:
        # Recovery must preserve the admitted token, never infer one from the
        # checkpoint or execution name. Check the independent intent as well as
        # the WAL before allowing a new immutable lifecycle publication.
        if binding is None:
            binding = self._execution_generation_binding()
            binding._validate_intent()
        if (report.resource_generation != binding.intent["generation"]
                or report.execution_id != binding.intent["execution_id"]):
            raise WorkflowBlockedError(
                "execution report resource generation is missing or differs "
                "from independent admission intent"
            )

    def _report_matches_execution_binding(self, report: ExecutionReport) -> None:
        state = self._state
        expected = {
            "execution_id": state.get("execution_id"),
            "ticket_id": self._bound_ticket_id(state),
            "control_head": self._execution_admission().admitted_control,
            "execution_branch": state.get("execution_branch"),
            "execution_path": state.get("execution_path"),
            "code_base_head": state.get("execution_base_head"),
        }
        actual = {
            "execution_id": report.execution_id,
            "ticket_id": report.ticket_id,
            "control_head": report.control_head,
            "execution_branch": report.execution_branch,
            "execution_path": report.execution_path,
            "code_base_head": report.code_base_head,
        }
        if any(not isinstance(value, str) or not value for value in expected.values()):
            raise WorkflowBlockedError(
                "persisted lifecycle execution binding is incomplete"
            )
        if actual != expected:
            raise WorkflowBlockedError(
                "recovered execution report does not match its durable execution "
                "binding"
            )

    def _prove_product_generation(self) -> None:
        state = self._state
        local_head = state.get("local_head")
        remote_head = state.get("remote_head")
        if not isinstance(local_head, str) or not isinstance(remote_head, str):
            raise WorkflowBlockedError("execution product binding is incomplete")
        self._assert_product_checkout_unchanged(self.current_branch, local_head)
        product_fetch = fetch_ref(
            self.repo,
            self.remote_name,
            self.remote_branch,
            prune=True,
            runner=self._git_runtime,
        )
        product_ref = f"{self.remote_name}/{self.remote_branch}"
        observed_product = self._resolve_commit_runtime(self.repo, product_ref)
        if product_fetch.returncode or observed_product != remote_head:
            raise WorkflowBlockedError(
                "product checkout or remote changed before execution recovery"
            )

    def _execution_workspace_for_recovery(
        self, *, base_head: str | None = None
    ) -> ExecutionWorkspace:
        state = self._state
        ticket_id = self._bound_ticket_id(state)
        if base_head is None:
            base_head = state.get("execution_base_head")
        branch = state.get("execution_branch")
        path = state.get("execution_path")
        if not all(
            isinstance(value, str) and value
            for value in (ticket_id, base_head, branch, path)
        ):
            raise WorkflowBlockedError(
                "execution workspace recovery binding is incomplete"
            )
        manager = self._execution_generation_binding().manager
        if branch != manager.branch or Path(path) != manager.path:
            raise WorkflowBlockedError("execution workspace binding is invalid")
        try:
            self._require_execution_generation(clean=False)
            manager._validate_base(base_head)
            manager._validate_branch(base_head)
            registrations = manager._registrations()
            workspace = manager._validate_existing(
                registrations.get(manager.path.resolve()), base_head
            )
            manager.verify_submodules(workspace)
        except (ExecutionWorkspaceError, OSError) as error:
            raise WorkflowBlockedError(
                f"cannot validate execution workspace recovery: {error}"
            ) from error
        return workspace

    def _checkpoint_commit_is_exact(
        self, workspace: ExecutionWorkspace, commit: str, start_head: str
    ) -> bool:
        try:
            binding = self._execution_generation_binding()
            binding.require_checkpoint_result(commit, before=start_head)
        except ExecutionWorkspaceError:
            return False
        return not workspace.dirty

    def _record_formation(self, formation) -> None:
        self._assert_repository_owner()
        with self._state_write_lock:
            if self._state_write_uncertain:
                raise RuntimeStoreError(
                    "runtime state write outcome uncertain; restart required"
                )
            persisted, revision = self._runtime_store.observe()
            if persisted != self._state:
                raise RuntimeStoreError(
                    "runtime state changed before aggregate formation"
                )
            if (formation.purpose == "force" and formation.stage == "admitted"
                    and self._stop_before_admission()
                    and self._runtime_store.formation(formation.execution_id) is None):
                raise AdmissionRejected("draining",
                    "service is draining; fresh forced-retry checkpoint "
                    "was not admitted",
                )
            try:
                self._runtime_store.advance_formation(
                    self._state, formation, expected_revision=revision,
                )
            except Exception:
                self._state_write_uncertain = True
                raise

    def _form_checkpoint(self, binding, workspace, *, title, summary, purpose="review"):
        from devlegate.checkpoint_formation import form

        # A matching installed technical result is not a reusable review source.
        # Eligibility comes from the current continuation and native source rows.
        retain = False
        provenance = self._state.get("rework_provenance")
        if purpose == "review" and isinstance(provenance, dict):
            previous = provenance.get("previous_execution_id")
            source = self._runtime_store.execution_source(previous)
            publication = self._runtime_store.publication(previous)
            if (source is not None and publication is not None
                    and publication.publication_kind == "review"
                    and source.checkpoint == workspace.head
                    and source.effective_base == workspace.base_head
                    and source.candidate_execution is not None):
                candidate = self._runtime_store.candidate(source.candidate_execution)
                retain = (candidate is not None and candidate.confirmed
                          and candidate.retirement_kind is None)
        return form(
            binding, workspace,
            checkpoint_message(workspace.ticket_id, title,
                               str(binding.intent["execution_id"]), summary),
            retain=retain, record=self._record_formation, purpose=purpose,
        )

    def _require_worker_start(
        self, binding: ResourceBinding, expected: str | None = None
    ) -> str:
        """Read the exact admitted worker START, independently of current HEAD."""
        start = binding.worker_attempt().start
        if not isinstance(start, str) or not _is_object_id(start):
            raise ExecutionWorkspaceError(
                "independent worker start is missing or invalid"
            )
        if expected is not None and start != expected:
            raise ExecutionWorkspaceError(
                "execution start HEAD differs from independent worker start"
            )
        return start

    def _require_checkpoint_authority(
        self,
        report: ExecutionReport | None = None,
        checkpoint_head: str | None = None,
        *,
        observe_remote: bool = True,
    ) -> ResourceBinding:
        """Prove the one current generation at a live checkpoint/publication cut."""
        self._assert_repository_owner()
        binding = self._execution_generation_binding()
        binding._validate_intent()
        if report is None:
            pending = self._state.get("pending_execution_report")
            if not isinstance(pending, dict):
                raise ExecutionWorkspaceError("pending execution report is missing")
            try:
                report = ExecutionReport.from_dict(pending)
            except ExecutionReportError as error:
                raise ExecutionWorkspaceError(
                    "pending execution report is invalid"
                ) from error
        try:
            self._report_matches_execution_binding(report)
        except WorkflowBlockedError as error:
            raise ExecutionWorkspaceError(str(error)) from error
        state_binding = {
            "ticket_id": binding.intent["ticket_id"],
            "execution_id": binding.intent["execution_id"],
            "code_base_head": binding.intent["base"],
            "control_head": binding.intent["control"],
            "execution_path": binding.intent["path"],
            "execution_branch": str(binding.intent["ref"]).removeprefix("refs/heads/"),
        }
        reported_binding = {
            "ticket_id": report.ticket_id,
            "execution_id": report.execution_id,
            "code_base_head": report.code_base_head,
            "control_head": report.control_head,
            "execution_path": report.execution_path,
            "execution_branch": report.execution_branch,
        }
        durable_binding = {
            "ticket_id": self._bound_ticket_id(),
            "execution_id": self._state.get("execution_id"),
            "code_base_head": self._state.get("execution_base_head"),
            "control_head": self._execution_admission().admitted_control,
            "execution_path": self._state.get("execution_path"),
            "execution_branch": self._state.get("execution_branch"),
        }
        if reported_binding != state_binding or durable_binding != state_binding:
            raise ExecutionWorkspaceError(
                "report, runtime and independent generation identities differ"
            )
        self._require_report_generation_identity(report, binding)
        binding.require_worker_retirement()
        worker_start = self._state.get("execution_start_head")
        if not isinstance(worker_start, str) or not worker_start:
            raise ExecutionWorkspaceError(
                "execution start HEAD is missing or invalid at publication"
            )
        start_head = self._require_worker_start(binding, worker_start)
        stage = self._state.get("execution_stage")
        if checkpoint_head is None and stage == "checkpointing":
            if report.workspace_head is not None:
                raise ExecutionWorkspaceError(
                    "pre-checkpoint report has an asserted checkpoint"
                )
            binding.require_local(clean=False)
            return binding
        if checkpoint_head is None:
            checkpoint_head = report.workspace_head
        if stage not in {"post-checkpoint", "publishing", "post-publication"}:
            raise ExecutionWorkspaceError(
                "execution stage has no proven checkpoint publication boundary"
            )
        if (
            not isinstance(checkpoint_head, str)
            or not checkpoint_head
            or checkpoint_head != report.workspace_head
        ):
            raise ExecutionWorkspaceError(
                "publication checkpoint differs from the bound report"
            )
        binding.require_checkpoint_result(checkpoint_head, before=start_head)
        return binding

    def _recover_checkpoint_publication(self) -> None:
        try:
            recover_checkpoint_publication(self)
        except (WorkflowRecoveryError, ExecutionWorkspaceError, OSError) as error:
            raise WorkflowBlockedError(str(error)) from error

    def recovery_require_checkpoint_authority(self, report: ExecutionReport) -> None:
        self._require_checkpoint_authority(report)

    def recovery_checkpoint(self, workspace, report: ExecutionReport):
        binding = self._require_checkpoint_authority(report, observe_remote=False)
        start_head = self._require_worker_start(
            binding, self._state.get("execution_start_head")
        )
        return self._form_checkpoint(
            binding, dataclasses.replace(workspace, head=start_head),
            title=self.recovery_ticket_title(report.ticket_id),
            summary=(
                report.result.claim.summary if report.result.claim is not None
                else report.result.reason
            ),
        )

    def recovery_publication_proved(self, checkpoint: str) -> None:
        report = ExecutionReport.from_dict(self._state["pending_execution_report"])
        if report.workspace_head != checkpoint:
            raise WorkflowBlockedError("publication differs from checkpoint")
        self._require_report_source(report, available=True)

    def _recover_lifecycle_report(self) -> ExecutionReport:
        try:
            return recover_lifecycle_report(self)
        except WorkflowRecoveryError as error:
            raise WorkflowBlockedError(str(error)) from error

    def _lifecycle_commit_is_exact(
        self,
        commit: str,
        report: ExecutionReport,
        *,
        apply_conclusion: bool = True,
    ) -> bool:
        return lifecycle_commit_is_exact(
            self.control_worktree,
            commit,
            report,
            todo_path=self.todo_path,
            review_path=self.review_path,
            runner=self._git_runtime,
            apply_conclusion=apply_conclusion,
        )

    def _prove_unpublished_lifecycle_lineage(
        self,
        commit: str,
        remote_head: str,
        report: ExecutionReport,
        *,
        apply_conclusion: bool = True,
    ) -> None:
        parents = commit_parents(
            self.control_worktree, commit, runner=self._git_runtime
        )
        if parents is None or len(parents) != 1:
            raise WorkflowBlockedError("unpublished lifecycle parent is unavailable")
        parent_head = parents[0]
        try:
            parent_on_remote = is_ancestor(
                self.control_worktree,
                parent_head,
                remote_head,
                runner=self._git_runtime,
            )
        except GitAncestryError as error:
            raise WorkflowBlockedError(str(error)) from error
        if not parent_on_remote:
            raise WorkflowBlockedError(
                "unpublished lifecycle parent is not on the fresh remote lineage"
            )
        lineage = commit_range(
            self.control_worktree,
            f"{parent_head}..{commit}",
            reverse=True,
            runner=self._git_runtime,
        )
        if lineage != (commit,):
            raise WorkflowBlockedError(
                "unpublished control history contains more than one commit"
            )
        if not self._lifecycle_commit_is_exact(
            commit, report, apply_conclusion=apply_conclusion
        ):
            raise WorkflowBlockedError(
                "unpublished control commit is not the exact lifecycle mutation"
            )

    def _remote_lifecycle_commit(
        self,
        remote_head: str,
        report: ExecutionReport,
        *,
        apply_conclusion: bool = True,
    ) -> str | None:
        path = f"executions/{report.ticket_id}/{report.execution_id}.json"
        try:
            history = history_commits(
                self.control_worktree, remote_head, path, runner=self._git_runtime
            )
        except GitObservationError:
            return None
        for commit in history:
            if self._lifecycle_commit_is_exact(
                commit, report, apply_conclusion=apply_conclusion
            ):
                return commit
        return None

    def _prove_bound_ticket_descendant(
        self,
        candidate: str,
        control_head: str,
        ticket_id: str,
        selected_body: str,
        *,
        allow_amendment: bool = False,
    ) -> None:
        try:
            candidate_descends = is_ancestor(
                self.control_worktree,
                control_head,
                candidate,
                runner=self._git_runtime,
            )
        except GitAncestryError as error:
            raise WorkflowBlockedError(str(error)) from error
        if not candidate_descends:
            raise WorkflowBlockedError(
                "control history diverged from the execution admission generation"
            )
        original_path = f"{self.todo_path}/{ticket_id}.md"
        original = read_path(
            self.control_worktree, control_head, original_path, runner=self._git_runtime
        )
        current = read_path(
            self.control_worktree, candidate, original_path, runner=self._git_runtime
        )
        if original is None or current is None or (
            not allow_amendment and original != current
        ):
            raise WorkflowBlockedError(
                "control descendant changed the active ticket; lifecycle replay refused"
            )
        if allow_amendment:
            for commit in commit_range(
                self.control_worktree,
                f"{control_head}..{candidate}",
                runner=self._git_runtime,
            ):
                if read_path(
                    self.control_worktree, commit, original_path,
                    runner=self._git_runtime,
                ) is None:
                    raise WorkflowBlockedError(
                        "active ticket was withdrawn or moved after admission; "
                        "lifecycle replay refused"
                    )
        original_lines = original.splitlines(keepends=True)
        delimiters = [
            index
            for index, line in enumerate(original_lines)
            if line.rstrip("\r\n") == "---"
        ]
        if len(delimiters) < 2:
            raise WorkflowBlockedError("active ticket admission evidence is invalid")
        original_body = "".join(original_lines[delimiters[1] + 1 :])
        if selected_body != original_body:
            raise WorkflowBlockedError(
                "persisted active ticket body does not match admission"
            )

    def _prove_control_descendant(
        self, candidate: str, report: ExecutionReport
    ) -> None:
        self._prove_bound_ticket_descendant(
            candidate,
            report.control_head,
            report.ticket_id,
            self._admitted_ticket(report.execution_id).body,
            allow_amendment=True,
        )

    def _apply_lifecycle_once(
        self, report: ExecutionReport, *, head: str | None = None,
        apply_conclusion: bool = True,
    ) -> str:
        ticket_store = self._ticket_store(head=head, require_clean=True)
        ticket = ticket_store.by_id.get(report.ticket_id)
        if ticket is None or ticket.state != "todo":
            raise WorkflowBlockedError(
                "execution ticket is not in its expected todo state"
            )
        if apply_conclusion and report.result.conclusion != "failed":
            boundary = tuple(
                item
                for item in ticket_store.tickets
                if item.state in {"review", "accepted"} and item.id != ticket.id
            )
            if boundary:
                raise WorkflowBlockedError(
                    "review/accepted serial boundary conflicts with lifecycle replay"
                )
        report_store = ExecutionReportStore(self.control_worktree)
        report_store.write(report)
        if apply_conclusion and report.result.conclusion != "failed":
            review = self.control_worktree / self.review_path / f"{ticket.id}.md"
            if review.exists() or review.is_symlink():
                raise WorkflowBlockedError("review ticket already exists")
            validate_workflow_transition(ticket, "review")
            ticket.path.rename(review)
        try:
            load_ticket_store(self.control_worktree, self._workflow_paths())
        except TicketError as error:
            raise WorkflowBlockedError(
                f"resulting ticket store is invalid: {error}"
            ) from error
        add_all(self.control_worktree, option="-A", runner=self._git_runtime)
        committed = git_commit(
            self.control_worktree,
            lifecycle_message(
                report.ticket_id,
                ticket.title,
                report.execution_id,
                report.result.conclusion,
                (
                    report.result.claim.summary
                    if report.result.claim is not None
                    else report.result.reason
                ),
            ),
            runner=self._git_runtime,
        )
        if committed.returncode:
            raise DevlegateError(
                committed.stderr.strip() or "cannot create control-plane commit"
            )
        return self._resolve_commit_runtime(self.control_worktree, "HEAD") or ""

    def _apply_execution_lifecycle(
        self,
        report: ExecutionReport,
        *,
        allow_unpublished: bool = False,
        apply_conclusion: bool = True,
    ) -> LifecyclePublication:
        self._require_report_generation_identity(report)
        if apply_conclusion and report.result.conclusion != "failed":
            # This is the review publication gate, shared by normal, zero-delta
            # and restart routes. Report-only failure/transfer evidence does not
            # claim a review source. Check before any control mutation, and again
            # immediately before the external publication effect below.
            self._require_report_source(report, available=True)
        if allow_unpublished:
            self._report_matches_execution_binding(report)
            if not isinstance(report.workspace_head, str) or not report.workspace_head:
                raise WorkflowBlockedError("execution checkpoint identity is missing")
        else:
            self._report_matches_execution_state(report)
        self._validate_control_worktree()
        # A replay can fast-forward or create a local commit before publication.
        # Do not advertise the previous sample as current during that interval.
        self._mark_workflow_index_unknown()
        for _attempt in range(3):
            status = self._status_runtime(self.control_worktree)
            if status:
                raise WorkflowBlockedError("control working tree is dirty")
            fetched = fetch_ref(
                self.control_worktree,
                self.remote_name,
                self.control_branch,
                prune=True,
                runner=self._git_runtime,
            )
            if fetched.returncode:
                raise WorkflowBlockedError(
                    "cannot freshly observe control remote before lifecycle: "
                    f"{fetched.stderr.strip() or 'unknown git error'}"
                )
            remote_ref = f"{self.remote_name}/{self.control_branch}"
            remote_head = resolve_commit(
                self.control_worktree,
                f"refs/remotes/{remote_ref}",
                runner=self._git_runtime,
            )
            if remote_head is None:
                raise WorkflowBlockedError("control remote branch is unavailable")
            local_head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
            if local_head is None:
                raise WorkflowBlockedError("control HEAD is unavailable")
            existing = self._remote_lifecycle_commit(
                remote_head, report, apply_conclusion=apply_conclusion
            )
            if existing is not None:
                lifecycle_parent = parent_commit(
                    self.control_worktree, existing, runner=self._git_runtime
                )
                if lifecycle_parent is None:
                    raise WorkflowBlockedError(
                        "published lifecycle parent is unavailable"
                    )
                self._prove_control_descendant(lifecycle_parent, report)
                if local_head != remote_head:
                    try:
                        local_control_is_ancestor = is_ancestor(
                            self.control_worktree,
                            local_head,
                            remote_head,
                            runner=self._git_runtime,
                        )
                    except GitAncestryError as error:
                        raise WorkflowBlockedError(
                            "control history could not be observed during "
                            "lifecycle replay"
                        ) from error
                    if not local_control_is_ancestor:
                        raise WorkflowBlockedError(
                            "local control history diverges from published lifecycle"
                        )
                    else:
                        merge = merge_fast_forward(
                            self.control_worktree,
                            remote_ref,
                            runner=self._git_runtime,
                        )
                        if merge.returncode:
                            raise WorkflowBlockedError(
                                "cannot fast-forward control worktree"
                            )
                head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
                if head != remote_head:
                    raise WorkflowBlockedError(
                        "control HEAD changed during lifecycle replay"
                    )
                self._validate_control_worktree()
                self._observe_published_workflow_index(head)
                self._observe_review_dispositions(head)
                return LifecyclePublication(head, existing, apply_conclusion)
            if local_head != report.control_head:
                try:
                    admitted_local = is_ancestor(
                        self.control_worktree,
                        report.control_head,
                        local_head,
                        runner=self._git_runtime,
                    )
                    local_remote = is_ancestor(
                        self.control_worktree,
                        local_head,
                        remote_head,
                        runner=self._git_runtime,
                    )
                except GitAncestryError as error:
                    raise WorkflowBlockedError(
                        "control history could not be observed during lifecycle replay"
                    ) from error
                if admitted_local and local_remote:
                    # A locally observed commit can already be published when a
                    # previous replay failed after fast-forwarding the worktree.
                    # Do not mistake that published lineage for a local lifecycle
                    # mutation; prove the bound ticket at the candidate remote head
                    # and continue the idempotent replay from there.
                    self._prove_control_descendant(remote_head, report)
                else:
                    self._prove_unpublished_lifecycle_lineage(
                        local_head,
                        remote_head,
                        report,
                        apply_conclusion=apply_conclusion,
                    )
                    self._prove_control_descendant(remote_head, report)
                    reset = reset_hard(
                        self.control_worktree, remote_head, runner=self._git_runtime
                    )
                    if reset.returncode:
                        raise WorkflowBlockedError(
                            "cannot replay lifecycle on control descendant"
                        )
                if local_remote and local_head != remote_head:
                    merge = merge_fast_forward(
                        self.control_worktree,
                        remote_ref,
                        runner=self._git_runtime,
                    )
                    if merge.returncode:
                        raise WorkflowBlockedError(
                            "cannot fast-forward control descendant"
                        )
            elif remote_head != report.control_head:
                self._prove_control_descendant(remote_head, report)
                _log(
                    f"control advanced during execution: {report.control_head[:12]} "
                    f"-> {remote_head[:12]}; replaying compatible lifecycle"
                )
                merge = merge_fast_forward(
                    self.control_worktree, remote_ref, runner=self._git_runtime
                )
                if merge.returncode:
                    raise WorkflowBlockedError("cannot fast-forward control descendant")
            else:
                self._prove_control_descendant(report.control_head, report)
            lifecycle_head = self._apply_lifecycle_once(
                report, head=remote_head, apply_conclusion=apply_conclusion,
            )
            # Hooks participate in the real commit. Cleanliness and matching
            # report IDs cannot prove that they preserved the admitted effect.
            # Use the same exact proof as lost-ack replay, before publishing it.
            if (
                parent_commit(
                    self.control_worktree, lifecycle_head, runner=self._git_runtime,
                ) != remote_head
                or not self._lifecycle_commit_is_exact(
                    lifecycle_head, report, apply_conclusion=apply_conclusion,
                )
            ):
                raise WorkflowBlockedError(
                    "local control commit is not the exact lifecycle mutation"
                )
            if apply_conclusion and report.result.conclusion != "failed":
                self._require_report_source(report, available=True)
            pushed = push_refs(
                self.control_worktree,
                self.remote_name,
                f"HEAD:refs/heads/{self.control_branch}",
                runner=self._git_runtime,
            )
            if pushed.returncode == 0:
                self._validate_control_worktree()
                if (
                    self._resolve_commit_runtime(self.control_worktree, "HEAD")
                    != lifecycle_head
                ):
                    raise WorkflowBlockedError(
                        "control HEAD changed during lifecycle publication"
                    )
                self._observe_published_workflow_index(lifecycle_head)
                self._observe_review_dispositions(lifecycle_head)
                return LifecyclePublication(
                    lifecycle_head, lifecycle_head, apply_conclusion,
                )
            _log(
                f"lifecycle push raced with control update; retrying ({_attempt + 1}/3)"
            )
        raise WorkflowBlockedError(
            "control lifecycle reconciliation retry bound exceeded"
        )

    def _persist_historical_execution_report(
        self, report: ExecutionReport,
    ) -> LifecyclePublication:
        return self._apply_execution_lifecycle(
            report, allow_unpublished=True, apply_conclusion=False
        )

    def serve(
        self,
        stop_event: threading.Event,
        lock_handle: object | None = None,
        *,
        once: bool = False,
    ) -> int:
        """Run the service until the host requests a stop."""
        owned_here = self._host_owner_thread_id is None
        if owned_here:
            self.begin_hosted_owner()
        try:
            return self._run_polling(
                once=once, stop_event=stop_event, lock_handle=lock_handle
            )
        finally:
            self._service_shutdown.set()
            self._reject_pending_operator_command_on_shutdown()
            if owned_here:
                self.end_hosted_owner()

    def _has_recoverable_execution_stage(self) -> bool:
        return self._state.get("phase") == "agent_running" and self._state.get(
            "execution_stage"
        ) in {
            "checkpointing",
            "post-checkpoint",
            "publishing",
            "post-publication",
            "lifecycle",
        }

    def _has_blocked_execution_stage(self) -> bool:
        """Return whether recovery needs operator-visible fail-closed blocking."""
        return self._state.get("phase") == "agent_running" and self._state.get(
            "execution_stage"
        ) in {"worker-launch", "worker-running"}

    def _has_unsafe_pre_worker_workspace(self) -> bool:
        """Keep an unsafe pending workspace visibly blocked."""
        if self._state.get("phase") != "agent_pending":
            return False
        try:
            inspection = self._inspect_bound_execution_workspace(self._state)
            return inspection.classification == "UNSAFE"
        except (DevlegateError, OSError, ExecutionWorkspaceError):
            return True

    def _has_pending_reconciliation(self) -> bool:
        reconciliation = self._state.get("reconciliation")
        return isinstance(reconciliation, dict) and reconciliation.get("status") in {
            "pending", "resolving",
        }

    def _has_pending_accepted_integration(self) -> bool:
        return isinstance(self._state.get("delivery"), dict)

    def _dispatch_operator_command(
        self, command: OperatorCommand, stop_event: threading.Event | None
    ) -> int:
        with self._runtime_store.owner_session():
            return self._dispatch_operator_command_in_session(command, stop_event)

    def _dispatch_operator_command_in_session(
        self, command: OperatorCommand, stop_event: threading.Event | None,
    ) -> int:
        if command.method == "abandonment-recover":
            self._recover_abandonment_owned(command)
            return 0
        if command.method == "retry":
            if command.retry_retained or command.no_start_dispatch is not None:
                self._workspace_preparation_blocker = None
                self.wake()
                return 0
            if command.force:
                return self._retry_owned(command.ticket_id, stop_event, True)
            return self._retry_owned(command.ticket_id, stop_event)
        if command.method == "drop":
            return 0
        if command.method in {"reconcile-resolve", "reconcile-authorize-product"}:
            self._workspace_preparation_blocker = None
            self.wake()
            return 0
        if command.method == "reconcile-control":
            if command.onto is None:
                raise DevlegateError(
                    "reconcile-control requires both control revisions"
                )
            return self._reconcile_control_owned(command.ticket_id, command.onto)
        raise DevlegateError(f"unsupported operator command: {command.method}")

    def _run_polling(
        self,
        *,
        once: bool,
        stop_event: threading.Event | None = None,
        lock_handle: object | None = None,
    ) -> int:
        self._foreground_abort_requested = False
        self._service_shutdown.clear()
        authority = (
            nullcontext(lock_handle) if lock_handle is not None else self._lock()
        )
        with self._stop_watcher(stop_event if not once else None), \
                self._stop_context(stop_event), authority:
            self._publish_service_snapshot(lifecycle="polling", worker_running=False)
            while True:
                if self._lifecycle_exit_ready():
                    self._service_shutdown.set()
                    self._reject_pending_operator_command_on_shutdown()
                    self._publish_service_snapshot(
                        lifecycle=(
                            "restarting"
                            if self.lifecycle_intent() == "restart"
                            else "stopping"
                        ),
                        worker_running=False,
                    )
                    if stop_event is None or not stop_event.is_set():
                        self._refresh_published_status()
                    return 0
                if (
                    stop_event is not None
                    and stop_event.is_set()
                    and self._state.get("phase") != "merge_pending"
                ):
                    self._service_shutdown.set()
                    self._reject_pending_operator_command_on_shutdown()
                    self._publish_service_snapshot(lifecycle="ready")
                    if stop_event is None or not stop_event.is_set():
                        self._refresh_published_status()
                    return 0
                operator_command = None
                scheduler_active = False
                if self._startup_admission_window:
                    self._startup_admission_window = False
                    self._service_wake.wait(1.0)
                    self._service_wake.clear()
                    if self._lifecycle_exit_ready():
                        continue
                operator_command, scheduler_active = self._claim_owner_work(True)
                workflow_blocked = False
                self._iteration_diagnostic = None
                try:
                    if operator_command is not None:
                        self._admit_operator_command(operator_command)
                        status = (
                            0
                            if operator_command.method in {
                                "cleanup-workspaces",
                                "reset",
                            }
                            else self._dispatch_operator_command(
                                operator_command, stop_event
                            )
                        )
                    else:
                        status = self.run_iteration()
                except ShutdownInterrupted:
                    self._service_shutdown.set()
                    self._publish_service_snapshot(lifecycle="ready")
                    return 0
                except WorkspacePreparationBlockedError as error:
                    if operator_command is not None:
                        self._iteration_diagnostic = (
                            f"{operator_command.method} {operator_command.ticket_id} "
                            f"rejected: {error}"
                        )
                        status = 1
                    elif once:
                        self._iteration_diagnostic = f"execution failed: {error}"
                        print(
                            f"devlegate: {self._iteration_diagnostic}",
                            file=sys.stderr,
                        )
                        status = 1
                    else:
                        workflow_blocked = True
                        message = str(error)
                        execution_id = self._state.get("execution_id")
                        if isinstance(execution_id, str):
                            self._workspace_preparation_blocker = (
                                execution_id,
                                message,
                            )
                        self._publish_workflow_blocker(message)
                        status = 1
                except WorkflowBlockedError as error:
                    if operator_command is not None:
                        self._iteration_diagnostic = (
                            f"{operator_command.method} {operator_command.ticket_id} "
                            f"rejected: {error}"
                        )
                        status = 1
                    else:
                        workflow_blocked = True
                        self._publish_workflow_blocker(str(error))
                        status = 1
                except DevlegateError as error:
                    if operator_command is None:
                        if not once and (
                            self._has_pending_reconciliation()
                            or self._has_pending_accepted_integration()
                        ):
                            workflow_blocked = True
                            self._publish_workflow_blocker(str(error))
                            status = 1
                        elif not once and (
                            self._has_recoverable_execution_stage()
                            or self._has_blocked_execution_stage()
                            or self._has_unsafe_pre_worker_workspace()
                        ):
                            workflow_blocked = True
                            message = str(error)
                            execution_id = self._state.get("execution_id")
                            if isinstance(execution_id, str):
                                self._workspace_preparation_blocker = (
                                    execution_id, message,
                                )
                            self._publish_workflow_blocker(message)
                            status = 1
                        else:
                            raise
                    else:
                        self._iteration_diagnostic = (
                            f"{operator_command.method} {operator_command.ticket_id} "
                            f"rejected: {error}"
                        )
                        status = 1
                except (OSError, subprocess.CalledProcessError) as error:
                    detail = getattr(error, "stderr", None) or str(error)
                    self._iteration_diagnostic = f"execution failed: {detail.strip()}"
                    status = 1
                else:
                    if (
                        self._workflow_blocker_fingerprint is not None
                        and self._workflow_validation_succeeded
                    ):
                        _log("workflow is valid again")
                        self._workflow_blocker_fingerprint = None
                        self._publish_service_snapshot(blocked_reason=None)
                finally:
                    if operator_command is not None:
                        self._release_operator_command()
                    elif scheduler_active:
                        self._release_scheduler_iteration()
                self._refresh_published_status()
                if status and not workflow_blocked:
                    diagnostic = self._iteration_diagnostic
                    if diagnostic is None:
                        diagnostic = f"execution failed: run returned status {status}"
                    fingerprint = hashlib.sha256(diagnostic.encode()).hexdigest()
                    if self._foreground_diagnostic_fingerprint != fingerprint:
                        _log(diagnostic)
                    self._foreground_diagnostic_fingerprint = fingerprint
                elif not workflow_blocked:
                    self._foreground_diagnostic_fingerprint = None
                if self._foreground_abort_requested:
                    return 130
                if once:
                    if not self.service_snapshot().worker_running:
                        self._publish_service_snapshot(
                            lifecycle="blocked" if workflow_blocked else "ready"
                        )
                    return status
                if (operator_command is not None and not status
                        and operator_command.no_start_dispatch is not None):
                    # The accepted exact grant needs a normal scheduler pass now.
                    # Waiting below clears wake(), which would otherwise defer
                    # this operator-requested continuation until the poll/deadline.
                    # A returned refusal has no command and takes the usual hold.
                    continue
                if (
                    not status and not workflow_blocked
                    and self._state.get("phase") == "agent_running"
                    and self._state.get("execution_stage") == "post-worker"
                    and self._state.get("execution_interruption_kind")
                    == "worker_stalled"
                    and not self._stop_before_admission()
                ):
                    continue
                interval = max(int(self.poll_interval), int(workflow_blocked))
                if (self._state.get("phase") == "agent_pending"
                        and self._state.get("execution_id") is not None):
                    # The owner just refreshed this observation after its pass.
                    # Timing is advisory; native admission rechecks authority.
                    with self._snapshot_lock:
                        continuation = self._published_continuation
                    due = (continuation or {}).get("due_at_unix")
                    now = time.time()
                    if due is not None and due > now:
                        interval = min(interval, max(1.0, due - now))
                if stop_event is not None:
                    if self._wait_for_service_event(
                        stop_event, interval,
                    ):
                        self._service_shutdown.set()
                        self._reject_pending_operator_command_on_shutdown()
                        self._publish_service_snapshot(lifecycle="ready")
                        self._refresh_published_status()
                        return 0
                else:
                    self._service_wake.wait(interval)
                    self._service_wake.clear()

    def _owner_display_plan(self, plan: ExecutionPlan) -> ExecutionPlan:
        """Keep a bound owner refusal visible during preliminary replanning.

        This is presentation of already recorded owner progress, not a new
        admission check. The real preparation/effect guards still run below.
        """
        if self._state.get("phase") != "agent_pending":
            return plan
        progress = self._state.get("transfer_progress") or {}
        conflict = progress.get("conflict")
        intent = self._resource_intent() or {}
        if (conflict and conflict["identity"]["attempt"]
                == intent.get("installation_attempt")):
            return dataclasses.replace(
                plan, action="blocked",
                reason=waiting_message(
                    conflict, error=progress.get("resolution_error"),
                ),
            )
        blocker = self._workspace_preparation_blocker
        if blocker is not None and blocker[0] == self._state.get("execution_id"):
            return dataclasses.replace(plan, action="blocked", reason=blocker[1])
        return plan

    def _publish_workflow_blocker(self, message: str) -> None:
        if self._state.get("phase") == "agent_pending":
            try:
                workspace = self._inspect_bound_execution_workspace(self._state)
            except (DevlegateError, OSError, ExecutionWorkspaceError):
                pass
            else:
                if workspace.classification == "UNSAFE":
                    message += (
                        "; bound execution workspace is unsafe: " + workspace.reason
                    )
        with self._snapshot_lock:
            plan = self._published_plan
        if plan is None or plan.action != "blocked" or plan.reason != message:
            candidates = None
            # Only a bound prelaunch hold can need fresh continuation discovery.
            # Idle and post-worker recovery blockers have no retry subject here.
            held = (self._runtime_store.no_start_eligibility(self._state)
                    if self._state.get("phase") == "agent_pending"
                    and self._state.get("execution_id") else None)
            if (held is not None and held.session_id is not None
                    and held.reason == message):
                # A worker just returned: the pre-launch plan cannot describe its
                # new hold. Reuse guarded discovery before publishing candidates.
                try:
                    candidates = tuple(
                        {"id": ticket, "title": title, "reason": reason,
                         "kind": "provider-continuation", **self._retry_binding(ticket)}
                        for ticket, title, reason in self._retry_candidates()
                        if ticket == self._bound_ticket_id() and reason == message
                    )
                except (DevlegateError, OSError):
                    pass
            with self._snapshot_lock:
                self._published_plan = ExecutionPlan("blocked", message)
                self._published_retry_candidates = candidates
        # Otherwise retain the identical validated blocked plan and discovery.
        # Different refusals (including unsafe workspace) invalidate candidates;
        # display never substitutes for fresh retry admission.
        self._publish_service_snapshot(
            lifecycle="blocked", worker_running=False, blocked_reason=message,
        )
        fingerprint = hashlib.sha256(message.encode()).hexdigest()
        if self._workflow_blocker_fingerprint != fingerprint:
            _log(f"workflow blocked: {message}")
        self._workflow_blocker_fingerprint = fingerprint

    @contextmanager
    def _stop_watcher(self, stop_event: threading.Event | None):
        """The polling invocation owns its watcher, including exceptional exits."""
        finished = threading.Event()
        watcher = None
        if stop_event is not None:
            watcher = threading.Thread(
                target=self._wake_when_stopped,
                args=(stop_event, finished),
                name="devlegate-stop-wake",
                daemon=True,
            )
            watcher.start()
        try:
            yield
        finally:
            finished.set()
            if watcher is not None:
                watcher.join()

    def _wake_when_stopped(
        self, stop_event: threading.Event, finished: threading.Event,
    ) -> None:
        while not finished.is_set():
            if stop_event.wait(.05):
                if not finished.is_set():
                    self.wake()
                return

    def _wait_for_service_event(
        self, stop_event: threading.Event, timeout: int
    ) -> bool:
        """Wait for shutdown or an operator command without polling busy-work."""
        self._service_wake.clear()
        if self._lifecycle_exit_ready():
            return True
        if stop_event.is_set() or self._operator_command_pending():
            return stop_event.is_set()
        # Recheck after clearing the wake event so a command submitted during
        # the clear does not get stranded until the polling timeout.
        if self._operator_command_pending():
            return False
        self._service_wake.wait(timeout)
        return stop_event.is_set()

    def _status_snapshot_hook(self, _point: str) -> None:
        """Testing hook for deterministic snapshot-race simulations."""

    def _status_state_observation(self) -> tuple[dict[str, object], str]:
        self._assert_repository_owner()
        try:
            state, fingerprint = self._runtime_store.observe()
        except RuntimeStoreError as error:
            raise DevlegateError(str(error)) from error
        if not isinstance(state, dict) or not isinstance(state.get("phase"), str):
            raise DevlegateError(f"invalid state file: {self._state_file}")
        self._validate_state_invariant(state)
        return state, fingerprint

    def _git_observation(self, repo: Path, remote_branch: str) -> GitObservation:
        branch = self._branch_runtime(repo)
        detached = branch is None
        local_head = self._resolve_commit_runtime(repo, "HEAD")
        if local_head is None:
            raise GitObservationError("Git could not resolve HEAD")
        remote_ref = f"{self.remote_name}/{remote_branch}"
        remote_head = self._resolve_commit_runtime(repo, remote_ref)
        status = self._status_runtime(repo)
        return GitObservation(
            branch,
            detached,
            local_head,
            remote_ref,
            remote_head,
            not bool(status),
            _status_fingerprint(status),
        )

    def _status_git_observation(self) -> dict[str, GitObservation | None]:
        control = None
        if self.control_worktree.is_dir():
            try:
                self._validate_control_worktree()
            except WorkflowBlockedError:
                pass
            else:
                control = self._git_observation(
                    self.control_worktree, self.control_branch
                )
        return {
            "code": self._git_observation(self.repo, self.remote_branch),
            "control": control,
        }

    def _evaluate_failed_executions(
        self,
        failures: object,
        ticket_store: TicketStore,
        code: GitObservation,
        control: GitObservation | None,
        admission_reason: str | None = None,
    ) -> tuple[FailedExecution, ...]:
        if not isinstance(failures, dict):
            return ()
        todo_fingerprint = (
            _todo_fingerprint(self.control_worktree, self.todo_path)[0]
            if control is not None
            else None
        )
        evaluated: list[FailedExecution] = []
        for ticket_id, metadata in sorted(failures.items()):
            if not isinstance(ticket_id, str) or not isinstance(metadata, dict):
                continue
            ticket = ticket_store.by_id.get(ticket_id)
            reason = str(metadata.get("reason", "unknown failure"))
            invalid_reason: str | None = None
            if ticket is None:
                invalid_reason = "ticket is no longer present"
                title = ticket_id
            else:
                title = ticket.title
                if ticket.state != "todo":
                    invalid_reason = f"ticket is no longer todo ({ticket.state})"
                elif ticket not in ticket_store.runnable:
                    invalid_reason = "ticket is no longer runnable"
                elif control is None:
                    invalid_reason = "control worktree is unavailable"
                elif metadata.get("product_head") != code.local_head:
                    invalid_reason = "product HEAD changed since the failure"
                elif metadata.get("control_head") != control.local_head:
                    invalid_reason = "control generation changed since the failure"
                elif metadata.get("remote_head") != code.remote_head:
                    invalid_reason = "product generation changed since the failure"
                elif metadata.get("todo_fingerprint") != todo_fingerprint:
                    invalid_reason = "todo workflow changed since the failure"
            report = None
            if invalid_reason is None:
                try:
                    report = ExecutionReportStore(self.control_worktree).read(
                        ticket_id, str(metadata["execution_id"])
                    )
                except (ExecutionReportError, KeyError):
                    if not (
                        metadata.get("interrupted") is True
                        or metadata.get("report_unavailable") is True
                    ):
                        invalid_reason = "failed execution report is unavailable"
            if invalid_reason is None and report is not None:
                if report.result.conclusion != "failed":
                    invalid_reason = "stored execution report is not failed"
            if invalid_reason is None and admission_reason is not None:
                invalid_reason = admission_reason
            evaluated.append(
                FailedExecution(
                    ticket_id,
                    title,
                    reason,
                    invalid_reason is None,
                    invalid_reason,
                    metadata.get("interruption_kind")
                    if metadata.get("interruption_kind")
                    in {
                        "operator_abort",
                        "service_shutdown",
                        "process_loss",
                        "worker_stalled",
                    }
                    else None,
                )
            )
        return tuple(evaluated)

    def _failure_superseded(
        self, ticket_id: str, metadata: object, state: dict[str, object],
        control: GitObservation | None,
        code: GitObservation | None = None,
        *, history: list[tuple[str, str]] | None = None,
    ) -> bool:
        """Authorize supersession under the strict retry/admission rules.

        Status can supply its read-only history observation, but product lineage,
        resource guards and immutable ticket content are still required here.
        """
        if not isinstance(metadata, dict) or control is None:
            return False
        if code is not None:
            product_base = metadata.get("product_head")
            remote_base = metadata.get("remote_head")
            if (
                code.detached or code.branch != self.remote_branch
                or not code.working_tree_clean or not code.remote_head
                or code.local_head != code.remote_head
                or not isinstance(product_base, str)
                or not _is_git_identity(product_base)
                or not isinstance(remote_base, str) or not _is_git_identity(remote_base)
            ):
                return False
            try:
                if not all(
                    self._is_ancestor_runtime(self.repo, base, code.local_head)
                    for base in (product_base, remote_base)
                ):
                    return False
            except WorkflowBlockedError:
                return False
        for key in ("reconciliation", "delivery", "automatic_retry",
                    "manual_retry_required", "resume_required", "operator_recovery",
                    "force_retry_authorization", "execution_ref_retirement"):
            marker = state.get(key)
            if (
                isinstance(marker, dict)
                and marker.get("ticket_id", ticket_id) == ticket_id
            ):
                return False
        if state.get("worker_identity") is not None:
            return False
        live = self.live_execution_evidence()
        if isinstance(live, dict) and live.get("ticket_id") == ticket_id:
            return False
        if (
            state.get("phase") != "idle"
            and self._active_ticket_id(state) == ticket_id
        ):
            return False
        if history is None:
            history = self._failed_ticket_history(ticket_id, metadata, control)
        return bool(history) and all(
            blob == history[0][1] for _path, blob in history
        ) and any(path != history[0][0] for path, _blob in history)

    def _failed_ticket_history(
        self, ticket_id: str, metadata: object,
        control: GitObservation | None,
    ) -> list[tuple[str, str]]:
        """Observe published first-parent ticket events; absence is ("", "").

        An empty result means no proof. Consumers decide whether an observed
        transition retires a warning or authorizes admission. Inspect only ticket
        events, so unrelated control commits do not each require a tree scan.
        """
        if not isinstance(metadata, dict) or control is None or (
            control.detached or control.branch != self.control_branch
            or not control.working_tree_clean or not control.remote_head
            or control.local_head != control.remote_head
        ):
            return []
        base = metadata.get("control_head")
        if not isinstance(base, str) or not _is_git_identity(base):
            return []
        if base == control.local_head:
            return []
        paths = [f"{path}/{ticket_id}.md" for path in self._workflow_paths().values()]
        # A side branch may delete a ticket even though the published mainline
        # retains it at the merge. Only transitions of the observed first-parent
        # history can supersede this failure.
        lineage = self._git_runtime(
            self.control_worktree, "rev-list", "--first-parent", control.local_head,
            check=False,
        )
        if lineage.returncode != 0 or base not in lineage.stdout.splitlines():
            return []
        events = self._git_runtime(
            self.control_worktree, "log", "--first-parent", "--full-history",
            "--format=%H", "--reverse", f"{base}..{control.local_head}", "--", *paths,
            check=False,
        )
        if events.returncode != 0:
            return []
        history = []
        for commit in [base, *events.stdout.splitlines()]:
            tree = self._git_runtime(
                self.control_worktree, "ls-tree", "--full-tree", commit, "--", *paths,
                check=False,
            )
            if tree.returncode != 0:
                return []
            entries = tree.stdout.splitlines()
            if not entries:
                history.append(("", ""))
                continue
            if len(entries) != 1 or "\t" not in entries[0]:
                return []
            descriptor, path = entries[0].split("\t", 1)
            fields = descriptor.split()
            if len(fields) != 3 or fields[1] != "blob" or path not in paths:
                return []
            history.append((path, fields[2]))
        return history if history[0][0] == f"{self.todo_path}/{ticket_id}.md" else []

    def _historical_failure_retired(
        self, ticket_id: str, metadata: object, state: dict[str, object],
        history: list[tuple[str, str]],
    ) -> bool:
        """Project published ticket lifecycle history, independent of product Git.

        This is not retry or admission authority. Only matching or unidentifiable
        ownership/intents keep an otherwise retired failure current.
        """
        if not history or not isinstance(metadata, dict):
            return False
        for key in ("reconciliation", "delivery", "automatic_retry",
                    "manual_retry_required", "resume_required", "operator_recovery",
                    "force_retry_authorization", "execution_ref_retirement"):
            marker = state.get(key)
            if marker is not None and not isinstance(marker, dict):
                return False
            if isinstance(marker, dict):
                owner = marker.get("ticket_id")
                if key == "execution_ref_retirement":
                    owner = marker.get("branch")
                    if not isinstance(owner, str) or not owner.startswith(
                        "devlegate/work/"
                    ):
                        return False
                    owner = owner.removeprefix("devlegate/work/").partition("/")[0]
                    ticket_owner = ticket_id
                else:
                    ticket_owner = ticket_id
                if not owner or owner == ticket_owner or (
                    metadata.get("execution_id") is not None
                    and marker.get("execution_id") == metadata["execution_id"]
                ):
                    return False
        if state.get("worker_identity") is not None or state.get("phase") != "idle":
            owners = (self._bound_ticket_id(state),)
            if not any(owners) or ticket_id in owners:
                return False
        live = self.live_execution_evidence()
        if live is not None and live.get("ticket_id", ticket_id) == ticket_id:
            return False
        transitioned = False
        removed = False
        # Require original identity through the first transition. Later edits
        # retire the old warning, but deletion followed by recreation is ambiguous.
        for path, blob in history[1:]:
            if not path:
                # Absence alone does not prove a supported lifecycle transition.
                if not transitioned:
                    return False
                removed = True
                continue
            if removed or (not transitioned and blob != history[0][1]):
                return False
            if path != history[0][0]:
                transitioned = True
        return transitioned

    def _collect_status_attempt(
        self, *, allow_workflow_blocked: bool = False
    ) -> StatusSnapshot:
        state, git, store, error = self._collect_guarded_workflow(
            allow_workflow_blocked=allow_workflow_blocked
        )
        return self._make_status_snapshot(state, git, store, workflow_error=error)

    def _collect_guarded_workflow(
        self, *, allow_workflow_blocked: bool = False
    ) -> tuple[dict[str, object], dict[str, GitObservation | None],
               TicketStore | None, DevlegateError | None]:
        state_before, state_token_before = self._status_state_observation()
        self._status_snapshot_hook("after-state-before")
        try:
            git_before = self._status_git_observation()
        except GitObservationError as error:
            raise DevlegateError(f"cannot observe Git checkout: {error}") from error
        self._status_snapshot_hook("after-git-before")
        try:
            workflow_token_before = working_workflow_fingerprint(
                self.control_worktree, self._workflow_paths()
            )
        except FileNotFoundError as error:
            raise SnapshotChanged from error
        except OSError as error:
            raise DevlegateError(f"cannot observe workflow files: {error}") from error
        self._status_snapshot_hook("after-workflow-before")

        ticket_error: DevlegateError | None = None
        ticket_store = None
        try:
            control = git_before["control"]
            ticket_store = self._ticket_store(
                head=control.local_head if control is not None else None,
                working_fingerprint=workflow_token_before,
            )
        except DevlegateError as error:
            ticket_error = error
        except FileNotFoundError as error:
            raise SnapshotChanged from error
        except OSError as error:
            ticket_error = DevlegateError(f"cannot read ticket storage: {error}")

        self._status_snapshot_hook("before-verify")
        try:
            workflow_token_after = working_workflow_fingerprint(
                self.control_worktree, self._workflow_paths()
            )
        except FileNotFoundError as error:
            raise SnapshotChanged from error
        except OSError as error:
            raise DevlegateError(f"cannot observe workflow files: {error}") from error
        try:
            git_after = self._status_git_observation()
        except GitObservationError as error:
            raise DevlegateError(f"cannot observe Git checkout: {error}") from error
        state_after, state_token_after = self._status_state_observation()
        if (
            state_token_before != state_token_after
            or git_before != git_after
            or workflow_token_before != workflow_token_after
        ):
            raise SnapshotChanged
        if ticket_error is not None and not allow_workflow_blocked:
            raise ticket_error
        return state_after, git_after, ticket_store, ticket_error

    def _observe_abandonment_admission(
        self, store: TicketStore, control_head: str, product_head: str,
    ) -> None:
        """Persist an exclusive source/resource binding before analysis effects."""
        self._assert_repository_owner()
        existing = self._state.get("abandonment_admission")
        request = next((
            item for item in store.runnable
            if item.type == "devlegate.abandonment"
        ), None)
        if existing is None and request is None:
            return
        if (request is not None and self._state.get("phase") == "agent_pending"
                and self._runtime_store.no_start_eligibility(
                    self._state,
                ).session_id is not None):
            raise WorkflowBlockedError(
                f"pending abandonment request {request.id} blocks held provider "
                "continuation; resolve the request before retrying; WIP is preserved"
            )
        source = OwnerGitEvidence(self.control_worktree, self._assert_repository_owner)
        try:
            if existing is not None:
                require_quiescence(self._state, self._workers.active_count)
                AbandonmentAdmission.restore(existing).verify(
                    store=store, control=source, control_head=control_head,
                    control_root=self.control_worktree,
                )
                return
            assert request is not None
            self._ticket_reopening(control_head, request.id)
            target = store.by_id[request.target]
            reopening = self._ticket_reopening(control_head, target.id)
            if reopening is not None and target.state == "todo" and (
                self._state["phase"] == "idle" and not self._workers.active_count
            ):
                self._prepare_reopened_ticket(target.id, control_head, reopening)
            require_quiescence(self._state, self._workers.active_count)
            resources = observe_resources(
                repo=self.repo, root=self.execution_worktree_root,
                remote=self.remote_name, target=target,
                control=self.control_worktree, control_head=control_head,
                source=source, runner=self._git_runtime, reopening=reopening,
            )
            if resources["execution_id"] is not None and (
                self._execution_admission(resources["execution_id"]).ticket_id
                != target.id
            ):
                raise WorkflowBlockedError("abandonment target admission differs")
            admission = AbandonmentAdmission.create(
                state=self._state, active_count=self._workers.active_count,
                store=store, request=request, control=source,
                control_head=control_head, product_head=product_head,
                execution_id=new_execution_id(), resources=resources,
                control_root=self.control_worktree,
            )
            cycle = self._runtime_store.open_cycle(target.id)
            self._save_state(
                "idle", abandonment_admission=admission.as_dict(),
                abandonment_target_execution_id=(
                    cycle.execution_id if cycle is not None else None
                ),
            )
        except (EvidenceError, GitObservationError, ExecutionWorkspaceError) as error:
            raise WorkflowBlockedError(
                f"abandonment admission refused: {error}"
            ) from error
        finally:
            source.close()

    def _run_abandonment_analysis(self, store: TicketStore) -> None:
        """Dispatch only the evidence worker; never enter product integration."""
        self._assert_repository_owner()
        value = AbandonmentAdmission.restore(
            self._state.get("abandonment_admission")
        ).as_dict()
        analysis = self._state.get("abandonment_analysis")
        if analysis is not None:
            if not isinstance(analysis, dict):
                raise WorkflowBlockedError("invalid abandonment analysis state")
            if analysis.get("stage") == "reported":
                return
            if analysis.get("stage") == "running":
                identity = _worker_identity_from_value(
                    analysis.get("worker_identity"), value["execution_id"]
                )
                observation = (
                    self._workers.observe(identity)
                    if identity is not None else "unknown"
                )
                if identity is not None and observation == "absent":
                    # The semantic result was never durably received. Record a
                    # failed execution, not an invented summary or an automatic
                    # second process using the same execution identity.
                    report = build_execution_report(
                        execution_id=value["execution_id"],
                        ticket_id=value["request_id"],
                        code_base_head=value["product_head"],
                        control_head=value["control_head"], execution_branch="",
                        execution_path=analysis["workspace"]["path"],
                        workspace_head=None,
                        run=WorkerRunResult(
                            -1, "analysis process lost before durable result", None,
                            None, interruption_kind="process_loss",
                        ),
                    )
                    self._save_state("idle", abandonment_analysis={
                        **analysis, "stage": "reported", "worker_identity": None,
                        "report": report.as_dict(), "interruption": "process_loss",
                    })
                    return
                raise WorkflowBlockedError(
                    "abandonment analysis interrupted; worker ownership is "
                    f"{observation}; inspect the execution containment and recover "
                    "the analysis before retrying (the target remains reserved)"
                )
            if analysis.get("stage") != "prepared":
                raise WorkflowBlockedError("unknown abandonment analysis stage")
        if self._stop_before_admission():
            return
        source = OwnerGitEvidence(self.control_worktree, self._assert_repository_owner)
        product = OwnerGitEvidence(self.repo, self._assert_repository_owner)
        request = store.by_id[value["request_id"]]
        target = store.by_id[value["target_id"]]
        # Admission must still describe the current owned resource observation.
        # The analysis itself receives immutable checkpoints, never this checkout.
        try:
            observed = observe_resources(
                repo=self.repo, root=self.execution_worktree_root,
                remote=self.remote_name, target=target, control=self.control_worktree,
                control_head=value["control_head"], source=source,
                runner=self._git_runtime,
            )
        except (EvidenceError, GitObservationError, ExecutionWorkspaceError) as error:
            raise WorkflowBlockedError(
                f"abandonment resource observation refused: {error}"
            ) from error
        if observed != value["resources"]:
            raise WorkflowBlockedError(
                "abandonment target resource observation changed after admission"
            )
        try:
            bundle = build_abandonment_evidence(
                control=source, product=product, control_head=value["control_head"],
                request=request, target=target, request_path=value["request"]["path"],
                target_path=value["target"]["path"], todo_path=self.todo_path,
                review_path=self.review_path, backlog_path=self.backlog_path,
                accepted_path=self.accepted_path, product_head=value["product_head"],
                admission=value,
            )
            if analysis is None:
                root = self.state_dir / "analysis"
                root.mkdir(mode=0o700, exist_ok=True)
                workspace = EvidenceWorkspace.prepare(root, request.id, bundle)
                analysis = {
                    "stage": "prepared", "workspace": dataclasses.asdict(workspace),
                    "worker_identity": None, "report": None,
                }
                analysis["workspace"]["path"] = str(workspace.path)
                analysis["workspace"]["directory_identity"] = list(
                    workspace.directory_identity
                )
                self._save_state("idle", abandonment_analysis=analysis)
            else:
                saved = analysis["workspace"]
                workspace = EvidenceWorkspace(
                    saved["ticket_id"], Path(saved["path"]), saved["manifest_id"],
                    tuple(saved["directory_identity"]), saved["manifest_sha256"],
                )
                if workspace.path.parent != self.state_dir / "analysis" or (
                    workspace.ticket_id != request.id
                    or workspace.manifest_id != bundle.manifest()["manifest_id"]
                ):
                    raise EvidenceError("persisted analysis workspace binding differs")
                workspace.validate()
            if self._stop_before_admission():
                return

            def persist(**changes: object) -> None:
                nonlocal analysis
                with self._state_write_lock:
                    analysis = {**self._state["abandonment_analysis"], **changes}
                    self._save_state("idle", abandonment_analysis=analysis)

            with EvidenceSocket(bundle, workspace.path / "read.sock") as evidence:
                persist(stage="running", launch_evidence=(
                    self._workers.launch_evidence(value["execution_id"])
                ))
                self._publish_service_snapshot(lifecycle="worker", worker_running=True)
                try:
                    run = self._run_worker(
                        workspace, analysis_prompt(request.body, workspace.manifest_id)
                        + str(self._state.get("abandonment_feedback") or ""),
                        execution_id=value["execution_id"],
                        stop_request=self._stop_event,
                        identity_handler=lambda identity: persist(
                            worker_identity=identity.as_dict()
                        ),
                        interruption_handler=lambda kind: persist(interruption=kind),
                        evidence=evidence,
                    )
                except WorkerAdmissionClosed:
                    persist(stage="prepared")
                    return
                finally:
                    self._publish_service_snapshot(
                        lifecycle="processing", worker_running=False
                    )
            if not run.worker_group_retired:
                raise EvidenceError("analysis containment retirement is unproven")
            if run.interruption_kind is not None and run.transport_error is None:
                run = dataclasses.replace(
                    run,
                    transport_error=f"analysis interrupted: {run.interruption_kind}",
                )
            workspace.validate()
            if run.claim is not None:
                validate_analysis_claim(run.claim, bundle)
            report = build_execution_report(
                execution_id=value["execution_id"], ticket_id=request.id,
                code_base_head=value["product_head"],
                control_head=value["control_head"],
                execution_branch="", execution_path=str(workspace.path),
                workspace_head=None, run=run,
            )
            persist(stage="reported", worker_identity=None, report=report.as_dict())
        except (EvidenceError, GitObservationError, ExecutionWorkspaceError,
                ContainmentError) as error:
            raise WorkflowBlockedError(
                f"abandonment analysis refused: {error}"
            ) from error
        finally:
            source.close()
            product.close()

    def _validate_abandonment_recovery(self, command: OperatorCommand) -> None:
        self._assert_repository_owner()
        admission = AbandonmentAdmission.restore(
            self._state.get("abandonment_admission")
        ).as_dict()
        if (command.ticket_id != admission["request_id"]
            or command.execution_id != admission["execution_id"]
            or not isinstance(command.onto, str) or not _is_git_identity(command.onto)):
            raise DevlegateError(
                "abandonment recovery requires exact request/execution/HEAD"
            )
        require_quiescence(dict(self._state), self._workers.active_count)
        if self._status_runtime(self.control_worktree):
            raise DevlegateError(
                "preserve dirty control edits before abandonment recovery"
            )
        if remote_ref(self.control_worktree, self.remote_name,
                      f"refs/heads/{self.control_branch}",
                      runner=self._git_runtime) != command.onto:
            raise DevlegateError("abandonment recovery control HEAD changed")
        analysis = self._state.get("abandonment_analysis")
        if not isinstance(analysis, dict) or (
            analysis.get("stage") != "running"
            and self._state.get("abandonment_publication") is None
        ):
            raise DevlegateError("no uncertain analyst or publication to recover")
        if command.force and analysis["stage"] != "running":
            raise DevlegateError(
                "termination authorization only applies to a running analyst"
            )

    def _recover_abandonment_owned(self, command: OperatorCommand) -> None:
        self._validate_abandonment_recovery(command)
        admission = self._state["abandonment_admission"]
        analysis = self._state["abandonment_analysis"]
        try:
            if analysis["stage"] == "running":
                identity = _worker_identity_from_value(
                    analysis["worker_identity"], admission["execution_id"]
                )
                recovery = {"request_id": command.request_id,
                            "execution_id": command.execution_id,
                            "observed_head": command.onto, "terminate": command.force,
                            "before": analysis["worker_identity"], "after": None}
                self._save_state("idle", abandonment_analysis={
                    **analysis, "recovery": recovery,
                })
                observation = self._workers.recover_analysis(
                    admission["execution_id"], analysis.get("launch_evidence"),
                    identity, terminate=command.force,
                )
                if observation != "absent":
                    raise EvidenceError("analyst retirement is not proven absent")
                report = build_execution_report(
                    execution_id=admission["execution_id"],
                    ticket_id=admission["request_id"],
                    code_base_head=admission["product_head"],
                    control_head=admission["control_head"], execution_branch="",
                    execution_path=analysis["workspace"]["path"], workspace_head=None,
                    run=WorkerRunResult(-1, "analysis recovered without durable result",
                                        None, None, interruption_kind="process_loss"),
                )
                self._save_state("idle", abandonment_analysis={
                    **analysis, "stage": "reported", "worker_identity": None,
                    "report": report.as_dict(),
                    "recovery": {**recovery, "after": "absent"},
                })
                return
            publication = self._state["abandonment_publication"]
            field = "terminal" if publication["terminal"] is not None else "proposal"
            old = publication[field]
            fetched = fetch_ref(self.control_worktree, self.remote_name,
                                self.control_branch, runner=self._git_runtime)
            if fetched.returncode:
                raise EvidenceError("cannot fetch authorized recovery control HEAD")
            if field == "terminal" and not first_parent_contains(
                self.control_worktree, old["commit"], command.onto, self._git_runtime,
            ):
                report = ExecutionReport.from_dict(analysis["report"])
                saved = analysis["workspace"]
                review = resolve_review(
                    self.control_worktree, command.onto, admission,
                    publication["proposal"]["commit"], saved["manifest_id"], report,
                    review_path=self.review_path, todo_path=self.todo_path,
                    accepted_path=self.accepted_path, runner=self._git_runtime,
                )
                if review is None or review["disposition"] != "accept":
                    raise EvidenceError(
                        "fresh publication lacks exact curator acceptance"
                    )
                changes = terminal_changes(
                    self.control_worktree, command.onto, admission, report,
                    publication["proposal"]["commit"], saved["manifest_id"], review,
                    accepted_path=self.accepted_path, done_path=self.done_path,
                    abandoned_path=self.abandoned_path, runner=self._git_runtime,
                )
                if change_digests(changes) != old["changes"]:
                    raise EvidenceError("fresh reviewed terminal decision differs")
            replacement = reconcile_transaction(
                self.control_worktree, old, command.onto, self._git_runtime,
            )
            history = list(self._state.get("abandonment_recovery_history") or [])
            history.append({"request_id": command.request_id, "previous": old,
                            "replacement": replacement,
                            "authorized_head": command.onto})
            self._save_state("idle", abandonment_publication={
                **publication, field: replacement,
            }, abandonment_recovery_history=history)
            self._sync_control()
        except (EvidenceError, ContainmentError, OSError, ExecutionReportError,
                GitObservationError) as error:
            raise WorkflowBlockedError(
                f"abandonment recovery refused: {error}"
            ) from error

    def _publish_abandonment_transaction(self, transaction: dict) -> None:
        """Resume only the journaled exact commit; remote lease precedes checkout."""
        self._assert_repository_owner()
        try:
            verify_transaction(self.control_worktree, transaction, self._git_runtime)
            self._validate_control_worktree()
            if self._status_runtime(self.control_worktree):
                raise EvidenceError(
                    "control worktree is dirty; preserve edits and repair it"
                )
            fetched = fetch_ref(
                self.control_worktree, self.remote_name, self.control_branch,
                runner=self._git_runtime,
            )
            if fetched.returncode:
                raise EvidenceError("cannot observe abandonment publication remote")
            upstream = remote_ref(
                self.control_worktree, self.remote_name,
                f"refs/heads/{self.control_branch}", runner=self._git_runtime,
            )
            commit, parent = transaction["commit"], transaction["parent"]
            if upstream == parent:
                pushed = push_refs(
                    self.control_worktree, self.remote_name,
                    f"{commit}:refs/heads/{self.control_branch}",
                    options=(
                        f"--force-with-lease=refs/heads/{self.control_branch}:{parent}",
                    ), runner=self._git_runtime,
                )
                upstream = remote_ref(
                    self.control_worktree, self.remote_name,
                    f"refs/heads/{self.control_branch}", runner=self._git_runtime,
                )
                if upstream != commit:
                    raise EvidenceError(
                        pushed.stderr.strip() or "abandonment control publication raced"
                    )
            elif upstream is None or not first_parent_contains(
                self.control_worktree, commit, upstream, self._git_runtime,
            ):
                raise EvidenceError(
                    "abandonment publication parent changed; retained transaction "
                    "requires owner reconciliation before retry"
                )
        except (EvidenceError, GitObservationError, GitAncestryError) as error:
            raise WorkflowBlockedError(str(error)) from error

    def _advance_abandonment(self) -> None:
        """Publish proposal, await an exact curator decision, then commit both moves."""
        self._assert_repository_owner()
        analysis = self._state.get("abandonment_analysis")
        if not isinstance(analysis, dict) or analysis.get("stage") != "reported":
            return
        admission = AbandonmentAdmission.restore(
            self._state.get("abandonment_admission")
        ).as_dict()
        report = ExecutionReport.from_dict(analysis["report"])
        saved = analysis["workspace"]
        workspace = EvidenceWorkspace(
            saved["ticket_id"], Path(saved["path"]), saved["manifest_id"],
            tuple(saved["directory_identity"]), saved["manifest_sha256"],
        )
        try:
            publication = self._state.get("abandonment_publication")
            if publication is None:
                workspace.validate()
                manifest_text = (workspace.path / "manifest.json").read_text()
            else:
                # Once published, immutable control evidence is authoritative.
                # Loss of the scratch evidence directory cannot rerun analysis.
                manifest_text = read_path(
                    self.control_worktree, publication["proposal"]["commit"],
                    f"abandonment-proposals/{report.ticket_id}/"
                    f"{report.execution_id}.manifest.json",
                    runner=self._git_runtime,
                )
            files = proposal_files(
                admission, report, manifest_text,
                workspace.manifest_sha256, workspace.manifest_id,
            )
            head = self._resolve_commit_runtime(self.control_worktree, "HEAD")
            if not isinstance(head, str):
                raise EvidenceError("abandonment control HEAD is unavailable")
            if publication is None:
                source = f"{self.todo_path}/{admission['request_id']}.md"
                destination = f"{self.review_path}/{admission['request_id']}.md"
                body = read_path(self.control_worktree, head, source,
                                 runner=self._git_runtime)
                if body is None:
                    raise EvidenceError("analysis request is not in todo")
                transaction = make_transaction(
                    self.control_worktree, head,
                    {**files, source: None, destination: body},
                    f"Publish abandonment analysis {report.ticket_id} "
                    f"({report.execution_id})", self._git_runtime,
                )
                publication = {"proposal": transaction, "terminal": None}
                self._save_state("idle", abandonment_publication=publication)
                head, _ = self._sync_control()
            verify_proposal(self.control_worktree, head, publication["proposal"],
                            files, self._git_runtime)
            review = resolve_review(
                self.control_worktree, head, admission,
                publication["proposal"]["commit"], workspace.manifest_id, report,
                review_path=self.review_path, todo_path=self.todo_path,
                accepted_path=self.accepted_path, runner=self._git_runtime,
            )
            if review is None:
                return
            if review["disposition"] == "rework":
                # The reviewed proposal remains immutable. A fresh identity and
                # manifest distinguish the next analyst generation on replay.
                admission["execution_id"] = new_execution_id()
                self._save_state(
                    "idle", abandonment_admission=admission,
                    abandonment_analysis=None, abandonment_publication=None,
                    abandonment_feedback=(
                        "\n\nIndependent review of the previous analysis:\n"
                        + review["content"]
                    ),
                )
                return
            changes = terminal_changes(
                self.control_worktree, head, admission, report,
                publication["proposal"]["commit"], workspace.manifest_id, review,
                accepted_path=self.accepted_path, done_path=self.done_path,
                abandoned_path=self.abandoned_path, runner=self._git_runtime,
            )
            terminal = make_transaction(
                self.control_worktree, head, changes,
                f"Abandon {admission['target_id']} via {admission['request_id']} "
                f"({report.execution_id})", self._git_runtime,
            )
            self._save_state("idle", abandonment_publication={
                **publication, "terminal": terminal,
            })
            self._sync_control()
            self._finish_abandonment()
        except (EvidenceError, ExecutionReportError, GitObservationError,
                GitAncestryError) as error:
            raise WorkflowBlockedError(
                f"abandonment review refused: {error}"
            ) from error

    def _finish_abandonment(self, *, target_id: str | None = None,
                            retry: bool = False) -> None:
        """Keep the terminal control decision independent of cleanup progress."""
        self._assert_repository_owner()
        pending = self._state.get("execution_ref_retirement")
        if pending is not None:
            admission = (
                self._state["abandonment_admission"] if target_id is None
                else self._state["abandonment_retirements"][target_id]["admission"]
            )
            if pending["branch"] != admission["resources"]["branch"]:
                # Resume before capturing the journal below: another target's
                # settlement must not be overwritten by a stale local copy.
                self._resume_execution_ref_retirement()
        retirements = dict(self._state.get("abandonment_retirements") or {})
        if target_id is None:
            admission = AbandonmentAdmission.restore(
                self._state.get("abandonment_admission")
            ).as_dict()
            target_id = admission["target_id"]
            execution = self._state["abandonment_target_execution_id"]
            if execution is not None and (
                self._execution_admission(execution).ticket_id != target_id
            ):
                raise WorkflowBlockedError("abandonment implementation cycle differs")
            analysis = self._state["abandonment_analysis"]
            report = ExecutionReport.from_dict(analysis["report"])
            workspace = analysis["workspace"]
            current, _ = self._sync_control()
            files = proposal_files(
                admission, report,
                read_path(
                    self.control_worktree, current,
                    f"abandonment-proposals/{report.ticket_id}/"
                    f"{report.execution_id}.manifest.json",
                    runner=self._git_runtime,
                ), workspace["manifest_sha256"], workspace["manifest_id"],
            )
            verify_terminal(
                self.control_worktree, current, admission, report,
                self._state["abandonment_publication"], files, workspace["manifest_id"],
                review_path=self.review_path, todo_path=self.todo_path,
                accepted_path=self.accepted_path, done_path=self.done_path,
                abandoned_path=self.abandoned_path, runner=self._git_runtime,
            )
            record = {
                "cycle_execution_id": execution,
                "admission": admission, "analysis": self._state["abandonment_analysis"],
                "publication": self._state["abandonment_publication"],
                "cleanup": {"status": "pending", "worktree": "pending",
                             "local_ref": "pending", "candidates": "pending",
                             "code_pins": "pending", "reason": "", "receipts": {}},
            }
            if target_id in retirements and retirements[target_id] != record:
                raise WorkflowBlockedError("conflicting abandonment retirement journal")
            retirements[target_id] = record
            # Terminal publication releases scheduler exclusivity. Cleanup has
            # a separate durable journal and cannot reserve unrelated tickets.
            self._save_state(
                "idle", abandonment_retirements=retirements,
                close_cycles=(execution,) if execution is not None else (),
                cycle_discard=(
                    (execution, "abandonment",
                     record["publication"]["terminal"]["commit"])
                    if execution is not None else None
                ),
                abandonment_target_execution_id=None,
                abandonment_admission=None, abandonment_analysis=None,
                abandonment_publication=None, abandonment_feedback=None,
            )
        record = retirements[target_id]
        cleanup = record["cleanup"]
        if isinstance(cleanup, dict) and (
            cleanup.get("status") == "retired"
            or cleanup.get("status") == "blocked" and not retry
        ):
            return
        admission = AbandonmentAdmission.restore(record["admission"]).as_dict()
        resources = admission["resources"]
        analysis = record["analysis"]
        report = ExecutionReport.from_dict(analysis["report"])
        workspace = analysis["workspace"]
        manager = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, admission["target_id"],
            runner=self._git_runtime, runtime_store=self._runtime_store,
        )
        if resources["generation"] is not None:
            ResourceBinding.for_generation(
                manager, resources["execution_id"], resources["generation"],
            )
        def persist(*, release_resources=(), **changes):
            nonlocal cleanup, retirements
            cleanup = {**cleanup, **changes}
            retirements = {**retirements, target_id: {**record, "cleanup": cleanup}}
            self._save_state("idle", abandonment_retirements=retirements,
                             abandonment_cleanup={"ticket_id": target_id, **cleanup},
                             release_resources=release_resources)

        def terminal_authority():
            self._assert_repository_owner()
            if self._stop_requested():
                raise ShutdownInterrupted
            current, _ = self._sync_control()
            if self._status_runtime(self.control_worktree):
                raise EvidenceError(
                    "control checkout is dirty before abandonment cleanup"
                )
            files = proposal_files(
                admission, report,
                read_path(
                    self.control_worktree, current,
                    f"abandonment-proposals/{report.ticket_id}/"
                    f"{report.execution_id}.manifest.json",
                    runner=self._git_runtime,
                ), workspace["manifest_sha256"], workspace["manifest_id"],
            )
            verify_terminal(
                self.control_worktree, current, admission, report,
                record["publication"], files, workspace["manifest_id"],
                review_path=self.review_path, todo_path=self.todo_path,
                accepted_path=self.accepted_path, done_path=self.done_path,
                abandoned_path=self.abandoned_path, runner=self._git_runtime,
            )
            state = dict(self._state)
            retirement = state.get("execution_ref_retirement")
            if retirement is not None:
                if retirement != {"branch": manager.branch,
                                  "expected_head": resources["local_head"]}:
                    raise EvidenceError("conflicting local ref retirement intent")
                state["execution_ref_retirement"] = None
            require_quiescence(state, self._workers.active_count)
            active = state.get("abandonment_analysis")
            if isinstance(active, dict) and active.get("stage") == "running":
                raise EvidenceError("another abandonment worker ownership is uncertain")
            if str(manager.path) != resources["path"]:
                raise EvidenceError("abandoned resource path differs from admission")
            if self._observe_remote_head(manager.branch) is not None:
                raise EvidenceError(
                    "foreign remote work branch requires operator disposition",
                )
            execution = record["cycle_execution_id"]
            if execution is not None:
                self._require_cycle_candidate_disposal(execution)

        def authority():
            terminal_authority()
            registrations = manager._registrations()
            registration = registrations.get(manager.path.resolve())
            if manager.path.is_symlink() or any(
                path != manager.path.resolve() and item.get("branch") == manager.branch
                for path, item in registrations.items()
            ) or (registration is None and manager.path.exists()):
                raise EvidenceError("abandoned checkout ownership is ambiguous")
            local = self._resolve_commit_runtime(
                self.repo, f"refs/heads/{manager.branch}"
            )
            if resources["generation"] is None:
                if registration is not None or local is not None:
                    raise EvidenceError(
                        "new resources appeared after abandonment admission"
                    )
                return None
            binding = ResourceBinding.for_execution(manager, resources["execution_id"])
            if binding.intent["generation"] != resources["generation"]:
                raise EvidenceError("abandoned resource generation changed")
            binding.require_worker_retirement()
            binding.require_ref(resources["local_head"])
            binding.retire_custody()
            if registration is not None:
                if registration != resources["registration"]:
                    raise EvidenceError("abandoned worktree registration changed")
                owned = binding.require_local(clean=False, read_only=True)
                if owned.head != resources["local_head"]:
                    raise EvidenceError("abandoned worktree checkpoint changed")
                return owned
            return None

        errors = (EvidenceError, ExecutionWorkspaceError, ExecutionReportError,
                  GitObservationError, GitAncestryError, OSError,
                  subprocess.SubprocessError, WorkflowBlockedError)

        def resource(key, observe, authorize, remove, generation):
            """One durable pre/post receipt, independently resumable per resource."""
            receipts = dict(cleanup.get("receipts") or {})
            receipt = receipts.get(key, {"status": "pending", "generation": generation,
                                         "before": None, "after": None, "reason": ""})

            def save(**changes):
                nonlocal receipt
                receipt = {**receipt, **changes}
                receipts[key] = receipt
                persist(receipts=receipts)

            try:
                terminal_authority()
                if receipt["generation"] != generation:
                    raise EvidenceError("retirement resource generation differs")
                observed = observe()
                if receipt["status"] == "absent":
                    if observed is not None:
                        raise EvidenceError(
                            "retired resource was recreated; refusing adoption"
                        )
                    return
                if observed is not None:
                    save(before={"observed": observed, "authorized": False})
                authorize(observed)
                if observed is not None:
                    save(status="removing", before={"observed": observed,
                                                    "authorized": True},
                         after=None, reason="")
                    # Reobserve after authorization immediately before CAS/lease.
                    terminal_authority()
                    if observe() != observed:
                        raise EvidenceError(
                            "resource changed before conditional removal"
                        )
                    authorize(observed)
                    remove(observed)
                after = observe()
                if after is not None:
                    raise EvidenceError("resource remains after conditional removal")
                save(status="absent", after={"observed": None}, reason="")
            except errors as error:
                save(status="blocked", reason=str(error),
                     after={"error": str(error)})

        # An operation can need the source's local worktree or technical pins,
        # independently of candidate availability. Terminal disposition is already
        # settled; retention is neither an absence observation nor a Git failure.
        if self._discard_has_operation_consumer(target_id):
            persist(status="retained",
                    reason="source retained for an operation consumer")
            return

        persist(status="pending", reason="")

        def worktree_observation():
            registrations = manager._registrations()
            registration = registrations.get(manager.path.resolve())
            if manager.path.is_symlink() or (
                registration is None and manager.path.exists()
            ):
                raise EvidenceError("unregistered or symlink target checkout")
            return registration

        def remove_worktree(_observed):
            owned = authority()
            if owned is not None:
                manager.retire_abandoned(owned, resources["local_head"], authority)

        def authorize_local_ref(observed):
            authority()
            if observed is None and self._state.get("execution_ref_retirement") == {
                "branch": manager.branch, "expected_head": resources["local_head"],
            }:
                self._retire_execution_refs(
                    manager.branch, resources["local_head"], abandonment=authority,
                )

        resource("worktree", worktree_observation, lambda _o: authority(),
                 remove_worktree, resources["generation"])
        resource("local_ref", lambda: self._resolve_commit_runtime(
            self.repo, f"refs/heads/{manager.branch}"
        ), authorize_local_ref, lambda _o: self._retire_execution_refs(
            manager.branch, resources["local_head"], abandonment=authority,
        ), resources["generation"])

        def delete_remote(ref, observed):
            self._require_abandonment_remote_authority()
            removed = push_refs(
                self.repo, self.remote_name, f":{ref}",
                options=(f"--force-with-lease={ref}:{observed}",),
                runner=self._git_runtime,
            )
            if removed.returncode:
                raise EvidenceError(
                    removed.stderr.strip() or "remote deletion is ambiguous"
                )

        try:
            terminal_authority()
            execution = record["cycle_execution_id"]
            if execution is not None:
                self._retire_discard_candidates(
                    execution, kind="abandonment",
                    authority=record["publication"]["terminal"]["commit"],
                )
            retained = execution is not None and any(
                not self._runtime_store.candidate(creator).absent
                for creator in self._runtime_store.cycle_candidates(execution)
            )
            persist(candidates="retained" if retained else "absent")
        except (*errors, RuntimeStoreError) as error:
            persist(candidates="blocked", reason=str(error))

        admitted_pins = resources["code_pins"]
        for pin in admitted_pins:
            key = pin["location"] + ":" + pin["ref"]

            def pin_observe(pin=pin):
                if pin["location"] == "local":
                    return self._resolve_commit_runtime(self.repo, pin["ref"])
                return remote_ref(self.repo, self.remote_name, pin["ref"],
                                  runner=self._git_runtime)

            def pin_authority(observed, pin=pin, key=key):
                authority()
                if pin["generation"] is None:
                    raise EvidenceError(pin["gap"] or "pin generation is unproven")
                binding = ResourceBinding.for_execution(manager, pin["execution_id"])
                if binding.intent["generation"] != pin["generation"]:
                    raise EvidenceError("pin generation differs from admission")
                binding.require_worker_retirement()
                if observed is None:
                    before = cleanup.get("receipts", {}).get(key, {}).get("before")
                    if not (before or {}).get("authorized"):
                        raise EvidenceError("pin disappeared without retirement intent")
                    return
                if observed != pin["head"]:
                    raise EvidenceError("pin value changed after admission")
                require_pin(binding, pin)

            def pin_remove(observed, pin=pin):
                if pin["location"] == "remote":
                    delete_remote(pin["ref"], observed)
                else:
                    result = self._git_runtime(
                        self.repo, "update-ref", "--no-deref", "-d", pin["ref"],
                        observed, check=False,
                    )
                    if result.returncode:
                        raise EvidenceError("code pin CAS deletion failed")

            resource(key, pin_observe, pin_authority, pin_remove, pin["generation"])
        try:
            observed_pins = inventory(self.repo, self.remote_name, target_id,
                                      self._git_runtime)
            reopening = self._ticket_reopening(admission["control_head"], target_id)
            if reopening is not None:
                observed_pins = current_cycle_pins(
                    observed_pins, ExecutionReportStore(self.control_worktree).list(
                        target_id,
                    ), self.control_worktree, reopening, runner=self._git_runtime,
                )
            known = {pin["location"] + ":" + pin["ref"] for pin in admitted_pins}
            receipts = dict(cleanup.get("receipts") or {})
            observed = {pin["location"] + ":" + pin["ref"]: pin
                        for pin in observed_pins}
            for key in (set(observed) | set(receipts)) - known - {
                "worktree", "local_ref",
            }:
                old = receipts.get(key, {"generation": None, "before": None})
                receipts[key] = {"generation": old["generation"],
                                 "before": old["before"] or observed.get(key),
                                 "after": {"observed": observed.get(key)},
                                 "status": "blocked" if key in observed else "absent",
                                 "reason": "pin was not admitted; no deletion authority"
                                 if key in observed else ""}
            persist(receipts=receipts)
            if observed_pins:
                raise EvidenceError(
                    "remaining code pins need exact generation authority: "
                    + ", ".join(pin["ref"] for pin in observed_pins)
                )
            persist(code_pins="absent")
        except errors as error:
            persist(code_pins="blocked", reason=str(error))
        receipts = cleanup.get("receipts", {})
        blocked = [f"{key}: {item['reason']}" for key, item in sorted(receipts.items())
                   if item["status"] != "absent"]
        if cleanup["code_pins"] != "absent":
            blocked.append(cleanup["reason"])
        if cleanup["candidates"] == "blocked":
            blocked.append(cleanup["reason"])
        persist(status=("blocked" if blocked else "retained"
                        if cleanup["candidates"] == "retained" else "retired"),
                reason="; ".join(blocked),
                release_resources=((resources["generation"],)
                                   if not blocked and resources["generation"]
                                   and self._runtime_store.custody(
                                       resources["generation"],
                                   )[0] != "released" else ()),
                **{key: receipts[key]["status"] for key in
                   ("worktree", "local_ref")})

    def _admission_barrier(
        self,
        state: dict[str, object],
        ticket_store: TicketStore,
        dirty: bool,
        branch_ok: bool,
        code: GitObservation,
    ) -> AdmissionBarrier | None:
        if not branch_ok:
            reason = "control worktree is unavailable or on the wrong branch"
            if code.detached:
                reason = "detached HEAD is not supported"
            return AdmissionBarrier("blocked", "repository", reason)
        reset = state.get("ticket_reset")
        if isinstance(reset, dict) and reset.get("status") not in {"queued", "started"}:
            return AdmissionBarrier(
                "blocked", "reset",
                f"ticket reset {reset['status']}: "
                f"{reset.get('blocker') or 'in progress'}",
                reset.get("ticket_id"),
            )
        reconciliation = state.get("reconciliation")
        if isinstance(reconciliation, dict) and reconciliation.get("status") in {
            "pending",
            "resolving",
        }:
            return AdmissionBarrier(
                "blocked",
                "reconciliation",
                (
                    "reconciliation recovery in progress: "
                    f"ticket {reconciliation['ticket_id']}; "
                    f"resolution {reconciliation.get('resolution', 'unknown')}"
                    if reconciliation.get("status") == "resolving"
                    else "reconciliation required: "
                    f"ticket {reconciliation['ticket_id']}; "
                    f"original base {reconciliation['original_base']}; "
                    f"observed product {reconciliation['observed_product']}; "
                    f"worker checkpoint {reconciliation['worker_checkpoint']}"
                ),
                reconciliation.get("ticket_id")
                if isinstance(reconciliation.get("ticket_id"), str)
                else None,
            )
        accepted_integration = state.get("delivery")
        if isinstance(accepted_integration, dict):
            ticket_id = accepted_integration.get("ticket_id")
            ticket = (
                ticket_store.by_id.get(ticket_id)
                if isinstance(ticket_id, str)
                else None
            )
            if ticket is None:
                return AdmissionBarrier(
                    "blocked",
                    "accepted-integration",
                    "accepted integration ticket is no longer observable",
                )
            return AdmissionBarrier(
                "none",
                "accepted-integration",
                f"accepted integration recovery in progress: {ticket.id}",
                ticket.id,
            )
        if dirty:
            return AdmissionBarrier(
                "blocked", "repository", "code or control working tree is dirty"
            )
        admitted = state.get("abandonment_admission")
        if admitted is not None:
            try:
                binding = AbandonmentAdmission.restore(admitted).as_dict()
            except EvidenceError as error:
                return AdmissionBarrier("blocked", "abandonment", str(error))
            return AdmissionBarrier(
                "blocked", "abandonment",
                f"admitted abandonment request {binding['request_id']} exclusively "
                f"reserves {binding['target_id']}; reviewed finalization is pending",
                binding["request_id"],
            )
        abandonment = next(
            (
                ticket for ticket in ticket_store.tickets
                if ticket.type == "devlegate.abandonment"
                and ticket.state in {"todo", "review", "accepted"}
            ),
            None,
        )
        if abandonment is not None:
            # Reserve the target until the dedicated evidence/review lifecycle
            # has durably admitted the request. Ordinary workers cannot enter.
            return AdmissionBarrier(
                "blocked", "abandonment",
                f"abandonment request {abandonment.id} reserves {abandonment.target}; "
                "awaiting owner admission to the evidence/review lifecycle",
                abandonment.id,
            )
        boundary = tuple(
            ticket
            for ticket in ticket_store.tickets
            if ticket.state in {"review", "accepted"}
        )
        if len(boundary) > 1:
            return AdmissionBarrier(
                "blocked",
                "scheduler-barrier",
                "multiple tickets occupy the review/accepted serial boundary",
            )
        return None

    @staticmethod
    def _serial_admission_barrier(
        ticket_store: TicketStore,
    ) -> AdmissionBarrier | None:
        boundary = tuple(
            ticket
            for ticket in ticket_store.tickets
            if ticket.state in {"review", "accepted"}
        )
        if not boundary:
            return None
        ticket = boundary[0]
        if ticket.state == "review":
            return AdmissionBarrier(
                "none", "review", f"waiting for review: {ticket.id}", ticket.id
            )
        return AdmissionBarrier(
            "integrate",
            "accepted",
            f"accepted, ready for integration: {ticket.id}",
            ticket.id,
        )

    @staticmethod
    def _dependency_blocked_tickets(
        ticket_store: TicketStore,
    ) -> tuple[Ticket, ...]:
        """Return todo tickets excluded by the ticket store's runnable predicate."""
        return tuple(
            ticket
            for ticket in ticket_store.tickets
            if ticket.state == "todo"
            and any(
                ticket_store.by_id[dependency].state != "done"
                for dependency in ticket.depends_on
            )
        )

    def _make_status_snapshot(
        self,
        state: dict[str, object],
        git_observation: dict[str, GitObservation | None],
        ticket_store: TicketStore | None,
        workflow_error: DevlegateError | None = None,
    ) -> StatusSnapshot:
        code = git_observation["code"]
        control = git_observation["control"]
        assert code is not None
        pending_integration = state.get("delivery")
        lifecycle_integration = (
            (pending_integration["ticket_id"], "in-progress")
            if isinstance(pending_integration, dict)
            and isinstance(pending_integration.get("ticket_id"), str)
            else None
        )
        if ticket_store is None:
            return StatusSnapshot(
                phase=str(state["phase"]),
                bound_ticket_id=None,
                persisted_body_present=False,
                code=code,
                control=control,
                counts=tuple(
                    (state_name, 0)
                    for state_name in WORKFLOW_STATES
                ),
                runnable=(),
                blocked=(),
                review=(),
                accepted=(),
                next_ticket=None,
                plan=ExecutionPlan(
                    "blocked",
                    str(workflow_error or "workflow is invalid"),
                    code=code,
                    control=control,
                ),
                failed_executions=self._evaluate_failed_executions(
                    state.get("failed_executions", {}), TicketStore(()), code, None,
                    str(workflow_error or "workflow is invalid"),
                ),
                lifecycle_integration=lifecycle_integration,
            )
        counts = tuple(
            (name, sum(ticket.state == name for ticket in ticket_store.tickets))
            for name in WORKFLOW_STATES
        )
        runnable = tuple((ticket.id, ticket.title) for ticket in ticket_store.runnable)
        dependency_blocked = tuple(
            (
                ticket.id,
                ticket.title,
                tuple(
                    (dependency, ticket_store.by_id[dependency].state)
                    for dependency in sorted(ticket.depends_on)
                    if ticket_store.by_id[dependency].state != "done"
                ),
            )
            for ticket in self._dependency_blocked_tickets(ticket_store)
        )
        integration_ticket_id = (
            lifecycle_integration[0] if lifecycle_integration is not None else None
        )
        review = tuple(
            (t.id, t.title) for t in ticket_store.tickets if t.state == "review"
        )
        accepted = tuple(
            (t.id, t.title) for t in ticket_store.tickets if t.state == "accepted"
        )
        selected_id = self._active_ticket_id(state)
        bound_phase = str(state["phase"]) in {
            "agent_pending",
            "agent_running",
        }
        dirty = not code.working_tree_clean or not (
            control and control.working_tree_clean
        )
        branch_ok = (
            not code.detached
            and code.branch == self.remote_branch
            and control is not None
            and not control.detached
            and control.branch == self.control_branch
        )
        plan = self._make_execution_plan(
            state,
            ticket_store,
            dirty,
            branch_ok,
            observation=git_observation,
            include_preparation_refusals=True,
        )
        failed_executions, selected_failure = self._status_failures(
            state, git_observation, ticket_store, plan
        )
        if selected_failure is not None:
            reason = selected_failure.nonretryable_reason
            plan = dataclasses.replace(
                plan, action="none",
                reason=("failed execution requires explicit retry" if reason is None
                        else f"failed execution blocks admission: {reason}"),
            )
        next_ticket = (
            (
                ticket_store.by_id[plan.ticket_id].id,
                ticket_store.by_id[plan.ticket_id].title,
            )
            if plan.ticket_id is not None and plan.ticket_id in ticket_store.by_id
            else None
        )
        bound_ticket_id = (
            selected_id if bound_phase and isinstance(selected_id, str) else None
        )
        bound_ticket_title = (
            ticket_store.by_id[bound_ticket_id].title
            if bound_ticket_id is not None and bound_ticket_id in ticket_store.by_id
            else None
        )
        eligible = runnable if plan.action == "run-worker" and not plan.bound else ()
        pre_barrier = self._admission_barrier(
            state, ticket_store, dirty, branch_ok, code
        )
        if pre_barrier is not None:
            global_barrier = pre_barrier
        elif selected_failure is not None:
            global_barrier = AdmissionBarrier(
                "blocked", "failed-execution", plan.reason, selected_failure.ticket_id
            )
        elif bound_ticket_id is not None:
            global_barrier = AdmissionBarrier(
                "blocked",
                "active-execution",
                "active execution is in progress",
                bound_ticket_id,
            )
        elif bound_phase:
            global_barrier = AdmissionBarrier(
                "blocked",
                "scheduler-barrier",
                "persisted bound execution is not observable",
            )
        else:
            global_barrier = self._serial_admission_barrier(ticket_store)
        global_block_reason = (
            BlockedReason(global_barrier.kind, ticket_id=global_barrier.ticket_id)
            if global_barrier is not None
            else None
        )
        blocked_entries = blocked_tickets(
            ticket_store.tickets, dependency_blocked, eligible, bound_ticket_id,
            integration_ticket_id, global_block_reason, BlockedReason,
        )
        return StatusSnapshot(
            phase=str(state["phase"]),
            bound_ticket_id=bound_ticket_id,
            persisted_body_present=bound_phase
            and self._bound_ticket_id(state) is not None,
            code=code,
            control=control,
            counts=counts,
            runnable=runnable,
            blocked=blocked_entries,
            review=review,
            accepted=accepted,
            next_ticket=next_ticket,
            plan=plan,
            failed_executions=failed_executions,
            reconciliation=(
                dict(state["reconciliation"])
                if isinstance(state.get("reconciliation"), dict)
                else None
            ),
            execution_stage=(
                state.get("execution_stage")
                if bound_ticket_id is not None
                and isinstance(state.get("execution_stage"), str)
                else None
            ),
            execution_id=(
                state.get("execution_id")
                if bound_ticket_id is not None
                and isinstance(state.get("execution_id"), str)
                else None
            ),
            bound_ticket_title=bound_ticket_title,
            lifecycle_integration=lifecycle_integration,
            eligible=eligible,
            workspace_cleanup=(
                dict(state["workspace_cleanup"])
                if isinstance(state.get("workspace_cleanup"), dict)
                else None
            ),
            continuation=self._continuation_view(state),
        )

    def _status_failures(
        self, state: dict[str, object],
        git_observation: dict[str, GitObservation | None],
        ticket_store: TicketStore, plan: ExecutionPlan,
    ) -> tuple[tuple[FailedExecution, ...], FailedExecution | None]:
        code = git_observation["code"]
        control = git_observation["control"]
        assert code is not None
        admission_reason = (
            None if plan.action == "run-worker" and not plan.bound else plan.reason
        )
        failures = state.get("failed_executions", {})
        failed_executions = self._evaluate_failed_executions(
            failures, ticket_store, code, control, admission_reason
        )
        selected_failure = None
        current_failures = []
        for failure in failed_executions:
            metadata = failures.get(failure.ticket_id)
            history = self._failed_ticket_history(failure.ticket_id, metadata, control)
            if (plan.action == "run-worker" and not plan.bound
                    and failure.ticket_id == plan.ticket_id
                    and not self._failure_superseded(
                        failure.ticket_id, metadata, state, control, code,
                        history=history,
                    )):
                selected_failure = failure
            if not self._historical_failure_retired(
                failure.ticket_id, metadata, state, history
            ):
                current_failures.append(failure)
        failed_executions = tuple(current_failures)
        live_evidence = self.live_execution_evidence()
        if isinstance(live_evidence, dict):
            active_ticket_id = live_evidence.get("ticket_id")
            failed_executions = tuple(
                failure
                for failure in failed_executions
                if failure.ticket_id != active_ticket_id
                or not isinstance(failures, dict)
                or not isinstance(failures.get(failure.ticket_id), dict)
                or failures[failure.ticket_id].get("execution_id")
                == live_evidence.get("execution_id")
            )
        return failed_executions, selected_failure

    def _make_execution_plan(
        self,
        state: dict[str, object],
        ticket_store: TicketStore,
        dirty: bool,
        branch_ok: bool = True,
        observation: dict[str, GitObservation | None] | None = None,
        include_preparation_refusals: bool = False,
    ) -> ExecutionPlan:
        observation = observation or {}
        code = observation.get("code")
        control = observation.get("control")
        assert isinstance(code, GitObservation)
        identity = {"code": code, "control": control}
        barrier = self._admission_barrier(
            state,
            ticket_store,
            dirty,
            branch_ok,
            code,
        )
        if barrier is not None:
            ticket = (
                ticket_store.by_id.get(barrier.ticket_id)
                if barrier.ticket_id is not None
                else None
            )
            return ExecutionPlan(
                barrier.action,
                barrier.reason,
                ticket.id if ticket is not None else None,
                ticket.title if ticket is not None else None,
                ticket.state if ticket is not None else None,
                False,
                **identity,
            )
        bound_phase = str(state["phase"]) in {
            "agent_pending",
            "agent_running",
        }
        if bound_phase:
            if state["phase"] == "agent_running":
                stage = state.get("execution_stage")
                if stage == "worker-running":
                    identity_value = _worker_identity_from_value(
                        state.get("worker_identity"), state.get("execution_id")
                    )
                    if identity_value is not None:
                        observation = self._workers.observe(identity_value)
                        if observation == "matching-live":
                            reason = (
                                "persisted worker ownership is matching-live; "
                                "startup reconciliation is blocked"
                            )
                        elif observation == "indeterminate":
                            reason = (
                                "persisted worker ownership is indeterminate; "
                                "startup reconciliation is blocked"
                            )
                        else:
                            reason = (
                                "persisted worker ownership is absent; mutation-owner "
                                "reconciliation is required"
                            )
                        return ExecutionPlan(
                            "blocked",
                            reason,
                            **identity,
                        )
                elif stage == "post-worker":
                    return ExecutionPlan(
                        "blocked",
                        "persisted post-worker state awaits mutation-owner "
                        "reconciliation",
                        **identity,
                    )
                return ExecutionPlan(
                    "blocked",
                    "interrupted execution has ambiguous outcome; explicit "
                    "operator handling is required",
                    **identity,
                )
            ticket_id = self._active_ticket_id(state)
            ticket = (
                ticket_store.by_id.get(ticket_id)
                if isinstance(ticket_id, str)
                else None
            )
            if ticket is None:
                return ExecutionPlan(
                    "blocked",
                    "persisted selected ticket is not in managed storage",
                    **identity,
                )
            if ticket.state not in {"todo", "review"}:
                return ExecutionPlan(
                    "blocked",
                    "selected ticket "
                    f"{ticket.id} has unexpected bound execution state {ticket.state}",
                    **identity,
                )
            if state["phase"] == "agent_pending":
                bound_control = self._execution_admission(
                    str(state["execution_id"]),
                ).admitted_control
                if (
                    include_preparation_refusals
                    and isinstance(bound_control, str)
                    and isinstance(control, GitObservation)
                    and bound_control != control.local_head
                ):
                    try:
                        descendant = is_ancestor(
                            self.control_worktree,
                            bound_control,
                            control.local_head,
                            runner=self._git_runtime,
                        )
                    except GitAncestryError:
                        descendant = False
                        adoption_error = (
                            "control revision changed and ancestry cannot be proven "
                            "during preparation"
                        )
                    else:
                        adoption_error = (
                            self._control_descendant_adoption_error(
                                control.local_head, ticket.id, ticket_store,
                            )
                            if descendant
                            else "control history diverged from the execution "
                            "admission generation; per-execution reconciliation is "
                            "required"
                        )
                    if not descendant or adoption_error is not None:
                        return ExecutionPlan(
                            "blocked",
                            adoption_error,
                            ticket.id,
                            ticket.title,
                            ticket.state,
                            True,
                            **identity,
                        )
                inspection = self._inspect_bound_execution_workspace(state)
                if inspection.classification != "REUSABLE":
                    return ExecutionPlan(
                        "blocked",
                        "bound execution workspace is "
                        f"{inspection.classification.lower()}: {inspection.reason}",
                        ticket.id,
                        ticket.title,
                        ticket.state,
                        True,
                        **identity,
                    )
                eligibility = self._runtime_store.no_start_eligibility(state)
                if eligibility.reason is not None:
                    return ExecutionPlan(
                        "blocked", eligibility.reason,
                        ticket.id, ticket.title, ticket.state, True, **identity,
                    )
            return ExecutionPlan(
                "run-worker",
                "resume persisted bound execution",
                ticket.id,
                ticket.title,
                ticket.state,
                True,
                **identity,
            )
        barrier = self._serial_admission_barrier(ticket_store)
        if barrier is not None:
            ticket = (
                ticket_store.by_id.get(barrier.ticket_id)
                if barrier.ticket_id is not None
                else None
            )
            return ExecutionPlan(
                barrier.action,
                barrier.reason,
                ticket.id if ticket is not None else None,
                ticket.title if ticket is not None else None,
                ticket.state if ticket is not None else None,
                False,
                **identity,
            )
        selected = ticket_store.selected()
        reset = state.get("ticket_reset")
        if isinstance(reset, dict) and reset.get("status") == "queued":
            requested = ticket_store.by_id.get(reset.get("ticket_id"))
            if requested is not None and requested in ticket_store.runnable:
                selected = requested
        if selected is None:
            return ExecutionPlan("none", "no runnable tickets", **identity)
        return ExecutionPlan(
            "run-worker",
            "deterministic runnable ticket selection",
            selected.id,
            selected.title,
            selected.state,
            False,
            **identity,
        )

    def _inspect_bound_execution_workspace(
        self, state: dict[str, object]
    ) -> WorkspaceInspection:
        rework = state.get("rework_provenance")
        if (
            isinstance(rework, dict)
            and (state.get("transfer_progress") or {}).get("candidate") is not None
        ):
            previous_execution = rework.get("previous_execution_id")
            previous_checkpoint = rework.get("previous_report_checkpoint")
            previous_control = rework.get("previous_control_head")
            ticket_id = self._bound_ticket_id(state)
            if not all(
                isinstance(value, str) and value
                for value in (
                    previous_execution,
                    previous_checkpoint,
                    previous_control,
                    ticket_id,
                )
            ):
                return WorkspaceInspection(
                    "UNSAFE", "published rework provenance is incomplete"
                )
            try:
                restore_review_binding(
                    rework.get("review"),
                    ticket_id=ticket_id,
                    execution_id=previous_execution,
                    checkpoint=previous_checkpoint,
                    control_head=previous_control,
                )
            except ReviewProvenanceError as error:
                return WorkspaceInspection(
                    "UNSAFE", f"published rework review binding is invalid: {error}"
                )
        return inspect_bound_workspace(self, state)

    @staticmethod
    def _workspace_recovery_ref(ticket_id: str, execution_id: str) -> str:
        return f"refs/devlegate/recovery/workspace/{ticket_id}/{execution_id}"

    def status_view(self) -> StatusSnapshot:
        """Collect a stable, read-only external status view."""
        for _attempt in range(3):
            try:
                snapshot = self._collect_status_attempt(allow_workflow_blocked=True)
                break
            except SnapshotChanged:
                continue
        else:
            raise DevlegateError(
                "project state changed while status snapshot was being collected"
            )
        return snapshot

    def _retry_candidates(self) -> tuple[tuple[str, str, str], ...]:
        for _attempt in range(3):
            try:
                state, git, store, _error = self._collect_guarded_workflow()
                break
            except SnapshotChanged:
                continue
        else:
            raise DevlegateError(
                "project state changed while retry candidates were being collected"
            )
        assert store is not None
        code, control = git["code"], git["control"]
        assert code is not None
        dirty = not code.working_tree_clean or not (
            control and control.working_tree_clean
        )
        branch_ok = (
            not code.detached and code.branch == self.remote_branch
            and control is not None and not control.detached
            and control.branch == self.control_branch
        )
        plan = self._make_execution_plan(
            state, store, dirty, branch_ok, observation=git,
            include_preparation_refusals=True,
        )
        failures, _selected = self._status_failures(state, git, store, plan)
        candidates: list[tuple[str, str, str]] = []
        held = self._runtime_store.no_start_eligibility(state)
        if (plan.ticket_id is not None and (
            plan.reason == NO_START_HOLD or held.session_id is not None
            and held.reason is not None and held.reason == plan.reason
        )):
            candidates.append((plan.ticket_id, plan.ticket_title, plan.reason))
        for failure in failures:
            if failure.retryable:
                candidates.append((failure.ticket_id, failure.title, failure.reason))
        return tuple(candidates)

    def _interactive_retry_candidates(self) -> tuple[RetryCandidate, ...]:
        return tuple(
            RetryCandidate(ticket_id, title, reason,
                           "no-start" if reason == NO_START_HOLD else
                           "provider-continuation" if reason.startswith((
                               "provider continuation", "provider interruption",
                               "transient provider interruption",
                           )) else "failed")
            for ticket_id, title, reason in self._retry_candidates()
        )

    def _retry_interactive_candidate(
        self,
        candidate: RetryCandidate,
        stop_event: threading.Event | None = None,
    ) -> int:
        if stop_event is not None and stop_event.is_set():
            return 0
        with self._lock():
            return self._retry_locked(candidate.ticket_id, stop_event)

    def retry(
        self,
        ticket_id: str | None = None,
        stop_event: threading.Event | None = None,
    ) -> int:
        """Authorize exactly one fresh execution after current-state validation."""
        if stop_event is not None and stop_event.is_set():
            return 0
        if ticket_id is None:
            try:
                interactive = os.isatty(sys.stdin.fileno()) and os.isatty(
                    sys.stdout.fileno()
                )
            except (OSError, ValueError):
                interactive = False
            if not interactive:
                raise DevlegateError(
                    "interactive retry requires a terminal; specify a ticket ID:\n"
                    "devlegate retry <ticket-id>"
                )
            candidates = self._interactive_retry_candidates()
            if not candidates:
                raise DevlegateError("no current executions are retryable")
            print("Retry candidates:")
            for index, candidate in enumerate(candidates, 1):
                print(f"  {index}) {candidate.ticket_id}  {candidate.title}")
                print(f"     {candidate.reason}")
            print("  0) Cancel")
            answer = input("Select number (Enter = cancel): ").strip()
            if not answer or answer == "0":
                return 0
            try:
                index = int(answer)
                if not 1 <= index <= len(candidates):
                    raise ValueError
            except ValueError as error:
                raise DevlegateError("invalid retry selection") from error
            return self._retry_interactive_candidate(candidates[index - 1], stop_event)
        with self._lock():
            return self._retry_owned(ticket_id, stop_event)

    def _retry_owned(
        self,
        ticket_id: str,
        stop_event: threading.Event | None = None,
        force: bool = False,
    ) -> int:
        """Execute retry semantics under an authority lock held by the caller."""
        if stop_event is not None and stop_event.is_set():
            return 0
        self._recover_no_start()
        if self._state.get("phase") == "agent_running" and not force:
            execution_ticket = self._bound_ticket_id()
            if execution_ticket != ticket_id:
                raise DevlegateError(
                    f"ticket {ticket_id} does not match the persisted interrupted "
                    "execution"
                )
            self._reconcile_stranded_execution()
        if force:
            return self._retry_locked(ticket_id, stop_event, True)
        return self._retry_locked(ticket_id, stop_event)

    def _retry_locked(
        self,
        ticket_id: str,
        stop_event: threading.Event | None = None,
        force: bool = False,
    ) -> int:
        eligibility = self._runtime_store.no_start_eligibility(self._state)
        if not force and eligibility.worker is not None:
            command = OperatorCommand(
                secrets.token_hex(16), "retry", _retry_request_fingerprint(ticket_id),
                ticket_id,
            )
            self._admit_operator_command(command)
            if stop_event is None:
                return self.run_iteration()
            with self._stop_context(stop_event):
                return self.run_iteration()
        forced = False
        if force:
            forced_authorization = self._state.get("force_retry_authorization")
            forced = (
                isinstance(forced_authorization, dict)
                and forced_authorization.get("status") == "admitted"
                and forced_authorization.get("ticket_id") == ticket_id
            )
        if not forced:
            candidates = self._retry_candidates()
            candidate_ids = {candidate[0] for candidate in candidates}
            if ticket_id not in candidate_ids:
                raise DevlegateError(f"ticket {ticket_id} is not currently retryable")
        intent = IterationIntent(retry_ticket_id=ticket_id, force_retry=force)
        try:
            if stop_event is None:
                return self.run_iteration(intent)
            with self._stop_context(stop_event):
                return self.run_iteration(intent)
        except ExecutionWorkspaceError as error:
            # Keep the direct retry API's public error contract without making
            # infrastructure failures recoverable in the hosted polling loop.
            raise DevlegateError(str(error)) from error

    def reconcile_control(self, from_head: str, to_head: str) -> int:
        """Adopt an explicitly authorized divergent control history."""
        return self._reconcile_control_owned(from_head, to_head, _take_lock=True)

    # Narrow capabilities for owner-held recovery transactions.  These do not
    # expose the coordinator or permit an extracted module to schedule work.
    def recovery_lock(self):
        return self._lock()

    def reload_ticket_store(self):
        return self._ticket_store()

    @staticmethod
    def recovery_log(message: str) -> None:
        _log(message)

    def validate_control_reconcile_admission(
        self, from_head: str, to_head: str
    ) -> None:
        self._validate_control_reconcile_admission(from_head, to_head)

    def validate_control_worktree(self) -> None:
        self._validate_control_worktree()

    def recovery_save_state(self, state: str, **values: object) -> None:
        self._save_state(state, **values)
        if self._state.get("delivery") is None:
            self._finish_integrated_workspace_cleanup()

    def recovery_worker_observation(self, identity) -> str:
        if self._state.get("execution_interruption_kind") == "worker_stalled":
            return self._observe_stalled_worker(
                self._execution_generation_binding(), identity,
            )
        worker = self._execution_generation_binding().worker_attempt()
        if (worker.identity != identity.as_dict()
                or worker.launch_evidence
                != self._workers.launch_evidence(worker.launch_id)):
            return "indeterminate"
        observation = self._workers.observe(identity)
        if observation == "empty":
            # Empty membership is not boundary destruction. Observe the exact
            # captured leader independently, then retire only this current
            # launch allocation before classifying a lost owner as absent.
            if observe_worker_identity(identity, exact_leader=True) != "absent":
                return "indeterminate"
            if worker.boundary_inode is not None:
                self._retire_known_worker_boundary(worker)
            else:
                # Path/root identity is not proof that this empty allocation
                # belongs to the attempt. Only pre-existing exact stall evidence
                # (handled above) or known-return evidence permits removal.
                return "indeterminate"
            observation = self._workers.observe(identity)
        if (observation == "absent"
                and observe_worker_identity(identity, exact_leader=True) != "absent"):
            return "indeterminate"
        return observation

    @staticmethod
    def recovery_worker_identity(value: object, execution_id: object):
        return _worker_identity_from_value(value, execution_id)

    def recovery_publish_blocked(self, reason: str) -> None:
        self._publish_service_snapshot(lifecycle="blocked", blocked_reason=reason)

    # Recovery workflow capabilities.  These are intentionally small seams:
    # the coordinator remains the only owner of state, locks, Git, and WAL.
    def recovery_bound_ticket_id(self, state: dict[str, object]) -> str | None:
        return self._bound_ticket_id(state)

    def recovery_state(self) -> dict[str, object]:
        return self._state

    def recovery_report_matches_binding(self, report: ExecutionReport) -> None:
        self._report_matches_execution_binding(report)

    def recovery_report_matches_state(self, report: ExecutionReport) -> None:
        self._report_matches_execution_state(report)

    def recovery_workspace(self):
        return self._execution_workspace_for_recovery()

    def recovery_has_recorded_publication(self) -> bool:
        return self._runtime_store.execution_source(
            str(self._state.get("execution_id")),
        ) is not None

    def recovery_publish_report(self, report: ExecutionReport) -> ExecutionReport:
        try:
            return self._publish_checkpoint_report(report)
        except (RuntimeStoreError, GitObservationError) as error:
            raise WorkflowBlockedError(str(error)) from error

    def recovery_product(self, base: str) -> dict[str, object]:
        return self._observe_product_generation(base)

    def recovery_prove_product(self) -> None:
        self._execution_generation_binding()

    def recovery_zero_delta(
        self, report: ExecutionReport, product: dict[str, object]
    ) -> bool:
        return self._is_zero_delta_stale_product_drift(
            report.code_base_head, report.workspace_head, product
        )

    def recovery_zero_delta_payload(
        self, report: ExecutionReport, product: dict[str, object]
    ) -> dict[str, object]:
        return self._zero_delta_retry_payload(report, product)

    def recovery_ticket_title(self, ticket_id: str) -> str:
        return self._ticket_store().by_id[ticket_id].title

    def recovery_execution_remote(self, branch: str) -> str | None:
        return self._observe_remote_head(branch)

    def recovery_persist_reconciliation(
        self,
        report: ExecutionReport,
        product: dict[str, object],
    ) -> None:
        self._persist_product_reconciliation(report, product)

    def recovery_report_from_store(
        self, ticket_id: str, execution_id: str
    ) -> ExecutionReport:
        self._validate_control_worktree()
        return ExecutionReportStore(self.control_worktree).read(ticket_id, execution_id)

    def recovery_validate_control(self) -> None:
        self._validate_control_worktree()

    def recovery_apply_lifecycle(self, report: ExecutionReport) -> str:
        return self._apply_execution_lifecycle(report).head

    def recovery_finalize_lifecycle(
        self, report: ExecutionReport, control_head: str
    ) -> None:
        publication = self._apply_execution_lifecycle(report)
        if publication.head != control_head:
            raise WorkflowBlockedError(
                "recovered lifecycle publication moved before settlement"
            )
        self._finalize_execution_lifecycle(report, publication)

    def recovery_observe_product_generation(self) -> None:
        self._prove_product_generation()

    def recovery_sync_control(self) -> tuple[str, str | None]:
        return self._sync_control()

    def recovery_fetch_product(self) -> bool:
        result = fetch_ref(
            self.repo,
            self.remote_name,
            self.remote_branch,
            prune=True,
            runner=self._git_runtime,
        )
        return result.returncode == 0

    def recovery_code_observation(self):
        return self._git_observation(self.repo, self.remote_branch)

    def recovery_control_observation(self):
        return self._git_observation(self.control_worktree, self.control_branch)

    def recovery_integrate_accepted(
        self, ticket_id: str, code, control,
    ) -> tuple[str, str]:
        return self._integrate_accepted(ticket_id, code, control)

    def recovery_publish_ready(self) -> None:
        self._publish_service_snapshot(lifecycle="ready", worker_running=False)
        self._refresh_published_status()

    def recovery_workspace_manager(self, ticket_id: str):
        """Provide the workspace capability without exposing the coordinator."""
        manager = ExecutionWorkspaceManager(
            self.repo, self.execution_worktree_root, ticket_id,
            runner=self._git_runtime, runtime_store=self._runtime_store,
        )
        cycle = self._runtime_store.open_cycle(ticket_id)
        if cycle is not None:
            ResourceBinding.for_execution(manager, cycle.execution_id)
        return manager

    def normalize_stranded_execution(self, interruption: str) -> None:
        self._normalize_stranded_execution(interruption)

    def _reconcile_control_owned(
        self, from_head: str, to_head: str, *, _take_lock: bool = False
    ) -> int:
        """Replace only the local control lineage after repeated exact proof."""
        try:
            return reconcile_control_lineage(
                self,
                from_head,
                to_head,
                repo=self.repo,
                control_worktree=self.control_worktree,
                take_lock=_take_lock,
            )
        except ValueError as error:
            raise DevlegateError(str(error)) from error

    def reconciliation_pending(self) -> dict[str, object]:
        """Return detached pending evidence, never an alias of owner state."""
        reconciliation = self._state.get("reconciliation")
        if (
            not isinstance(reconciliation, dict)
            or reconciliation.get("status") != "pending"
        ):
            raise DevlegateError(
                "reconciliation has no pending transaction"
            )
        return copy.deepcopy(reconciliation)

    def _continue_retained_checkpoint(self) -> int:
        """Re-enter checkpoint publication with independently bound evidence."""
        self._assert_repository_owner()
        reconciliation = self._state.get("reconciliation")
        if (
            not isinstance(reconciliation, dict)
            or reconciliation.get("status") not in {"pending", "resolving"}
            or (self._state.get("transfer_progress") or {}).get("active_installation")
        ):
            raise DevlegateError("no retained checkpoint eligible for continuation")
        ticket_id = reconciliation["ticket_id"]
        original_base = reconciliation["original_base"]
        checkpoint = reconciliation["worker_checkpoint"]
        was_resolving = reconciliation["status"] == "resolving"
        if not isinstance(reconciliation.get("execution_report"), dict):
            raise DevlegateError("retained reconciliation report is missing")
        report = ExecutionReport.from_dict(reconciliation["execution_report"])
        binding = self._execution_generation_binding()
        self._require_report_generation_identity(report)
        self._report_matches_execution_binding(report)
        binding.require_worker_retirement()
        start_head = self._require_worker_start(binding)
        binding.require_checkpoint_result(checkpoint, before=start_head)
        manager = binding.manager
        if (
            report.workspace_head != checkpoint
            or report.code_base_head != original_base
            or report.execution_id != reconciliation["execution_id"]
            or report.ticket_id != ticket_id
            or report.control_head != reconciliation["control_head"]
            or report.execution_branch != reconciliation["execution_branch"]
            or report.execution_path != reconciliation["execution_path"]
        ):
            raise DevlegateError("retained reconciliation report binding is invalid")
        if binding.require_local(clean=True).head != checkpoint:
            raise DevlegateError("execution workspace changed before resume")
        require_pin(binding, {
            "location": "local", "ref": reconciliation["evidence_ref"],
            "head": checkpoint,
        })
        if self._observe_remote_head(manager.branch) is not None:
            raise DevlegateError("unowned remote workspace ref; preserve occupant")
        product = self._observe_product_generation(original_base)
        if not product["stable"]:
            if not was_resolving:
                raise DevlegateError(
                    f"same-base reconciliation cannot resume: {product['reason']}"
                )
            # The resume intent alone admitted no publication. Re-enter the
            # common recovery stage; it will settle any exact publication WAL
            # first, or preserve H for transfer if publication never began.
            automatic_target(self, original_base, product)
        self._validate_control_worktree()
        recorded_control = str(reconciliation["control_head"])
        control_head = resolve_commit(
            self.control_worktree, "HEAD", runner=self._git_runtime
        )
        control_remote = self._observe_remote_head(self.control_branch)
        if control_head != recorded_control or control_remote != recorded_control:
            raise DevlegateError("control revision changed during reconciliation")
        store = self._ticket_store(head=control_head, require_clean=True)
        ticket = store.by_id.get(ticket_id)
        if ticket is None or ticket.state not in {"todo", "review"}:
            raise DevlegateError("reconciliation ticket is no longer compatible")
        if not was_resolving:
            self._save_state("idle", reconciliation={
                **reconciliation, "status": "resolving", "resolution": "resume",
            })
        # Re-observe immediately after the durable write-ahead intent.
        product = self._observe_product_generation(original_base)
        if not product["stable"]:
            automatic_target(self, original_base, product)
        if self._observe_remote_head(manager.branch) is not None:
            raise DevlegateError("unowned remote workspace ref; preserve occupant")
        self._save_state(
            "agent_running",
            local_head=original_base,
            remote_head=original_base,
            changed_paths="",
            control_head=recorded_control,
            execution_start_head=start_head,
            execution_stage="post-checkpoint",
            pending_execution_report=report.as_dict(),
            worker_identity=None,
            execution_interruption_kind=reconciliation.get("interruption_kind"),
        )
        self._recover_checkpoint_publication()
        report = self._recover_lifecycle_report()
        return self._complete_execution_lifecycle(report)

    def _resumed_after_worker_stall(self, ticket_id: str) -> bool:
        failures = self._state.get("failed_executions", {})
        failure = (
            failures.get(ticket_id) if isinstance(failures, dict) else None
        )
        intent = self._resource_intent()
        if not isinstance(failure, dict) or failure.get("interruption_kind") != (
            "worker_stalled"
        ) or not isinstance(intent, dict):
            return False
        predecessor = intent.get("predecessor_execution")
        return isinstance(predecessor, str) and predecessor == failure.get(
            "execution_id"
        )

    def _reconcile_stranded_execution(self) -> str | None:
        """Classify a lost owner and normalize only current generation evidence."""
        try:
            stage = self._state.get("execution_stage")
            if stage in {None, "pre-checkpoint"}:
                raise ValueError(
                    f"unsafe execution stage {stage or 'unknown'} requires explicit "
                    "recovery"
                )
            self._require_execution_generation(clean=False)
            self._execution_generation_binding().worker_attempt()
            return recover_stranded_execution(self, self._state)
        except (
            ValueError, ContainmentError, ExecutionWorkspaceError, OSError,
        ) as error:
            raise DevlegateError(str(error)) from error

    def _observe_stalled_worker(self, binding: ResourceBinding, identity) -> str:
        receipt = binding.worker_attempt()
        stall = binding.worker_stall(receipt)
        launch = receipt.launch_evidence
        stamp = [stall.boundary_device, stall.boundary_inode]
        if (
            identity is None
            or identity.as_dict() != receipt.identity
            or identity.containment_id is None
            or launch != self._workers.launch_evidence(
                receipt.launch_id,
            )
        ):
            raise ValueError("worker stall containment or process binding differs")
        observation = self._workers.observe_bound_containment(launch, stamp)
        if observation == "empty":
            if observe_worker_identity(identity, exact_leader=True) != "absent":
                return "indeterminate"
            retire = getattr(self._workers.containment_provider, "retire_empty", None)
            if retire is None:
                return "indeterminate"
            retire(receipt.launch_id, launch, stamp)
            observation = self._workers.observe_bound_containment(launch, stamp)
        if observation == "absent" and (
            observe_worker_identity(identity, exact_leader=True) != "absent"
            or launch != self._workers.launch_evidence(
                receipt.launch_id,
            )
        ):
            return "indeterminate"
        with self._snapshot_lock:
            self._watchdog_view = (identity.execution_id, None)
        return observation

    def _normalize_stranded_execution(self, interruption_kind: str) -> None:
        state = self._state
        try:
            self._require_execution_generation(clean=False)
            binding = self._execution_generation_binding()
            receipt = binding.worker_attempt()
            if state.get("execution_stage") == "post-worker":
                binding.require_worker_retirement()
                if interruption_kind == "worker_stalled":
                    identity = self.recovery_worker_identity(
                        receipt.identity, state.get("execution_id"),
                    )
                    if self._observe_stalled_worker(binding, identity) != "absent":
                        raise ValueError("worker stall retirement is no longer proven")
            observed_identity = receipt.identity
            if observed_identity is not None and (
                state.get("worker_identity") != observed_identity
                and state.get("execution_stage") != "post-worker"
            ):
                raise ExecutionWorkspaceError(
                    "worker handoff receipt differs from runtime process identity"
                )
        except (ExecutionWorkspaceError, OSError) as error:
            raise DevlegateError(str(error)) from error
        required = (
            "local_head",
            "remote_head",
            "execution_base_head",
            "execution_branch",
            "execution_path",
            "execution_id",
        )
        if not all(
            isinstance(state.get(field), str) and state[field] for field in required
        ):
            raise DevlegateError(
                "persisted interrupted execution binding is incomplete"
            )
        if self._observe_remote_head(str(state["execution_branch"])) is not None:
            raise DevlegateError(
                "foreign remote work branch; preserve occupant"
            )
        self._assert_product_checkout_unchanged(
            self.current_branch, str(state["local_head"])
        )
        product_ref = f"{self.remote_name}/{self.remote_branch}"
        product_fetch = fetch_ref(
            self.repo,
            self.remote_name,
            self.remote_branch,
            prune=True,
            runner=self._git_runtime,
        )
        product_remote = resolve_commit(
            self.repo, product_ref, runner=self._git_runtime
        )
        if product_fetch.returncode or product_remote != state["remote_head"]:
            raise DevlegateError(
                "product generation changed before interrupted execution recovery"
            )
        self._validate_control_worktree()
        status = self._status_runtime(self.control_worktree)
        if status:
            raise DevlegateError("control working tree is dirty")
        control_fetch = fetch_ref(
            self.control_worktree,
            self.remote_name,
            self.control_branch,
            prune=True,
            runner=self._git_runtime,
        )
        control_ref = f"{self.remote_name}/{self.control_branch}"
        control_head = resolve_commit(
            self.control_worktree, control_ref, runner=self._git_runtime
        )
        if control_fetch.returncode or control_head is None:
            raise DevlegateError("cannot freshly observe control remote")
        local_control = resolve_commit(
            self.control_worktree, "HEAD", runner=self._git_runtime
        )
        try:
            control_is_ancestor = local_control is not None and is_ancestor(
                self.control_worktree,
                local_control,
                control_head,
                runner=self._git_runtime,
            )
        except GitAncestryError as error:
            raise DevlegateError(
                "local control history could not be observed during recovery"
            ) from error
        if not control_is_ancestor:
            raise DevlegateError("local control history diverged during recovery")
        self._prove_bound_ticket_descendant(
            control_head,
            self._execution_admission().admitted_control,
            str(self._bound_ticket_id(state)),
            self._admitted_ticket().body,
        )
        if local_control != control_head:
            merged = merge_fast_forward(
                self.control_worktree, control_ref, runner=self._git_runtime
            )
            if merged.returncode:
                raise DevlegateError(
                    "cannot fast-forward compatible control descendant"
                )
        ticket_store = self._ticket_store(head=control_head, require_clean=True)
        ticket = ticket_store.by_id.get(str(self._bound_ticket_id(state)))
        if (
            ticket is None
            or ticket.state != "todo"
            or ticket not in ticket_store.runnable
            or ticket.body != self._admitted_ticket().body
        ):
            raise DevlegateError("persisted execution ticket is not safely recoverable")
        base_head = str(state["execution_base_head"])
        manager = self._execution_generation_binding().manager
        if (
            state["execution_branch"] != manager.branch
            or Path(str(state["execution_path"])) != manager.path
        ):
            raise DevlegateError("persisted execution workspace binding is invalid")
        try:
            manager._validate_base(base_head)
            manager._validate_branch(base_head)
            registrations = manager._registrations()
            workspace = manager._validate_existing(
                registrations.get(manager.path.resolve()), base_head
            )
            start_head = state.get("execution_start_head")
            if not isinstance(start_head, str) or not start_head:
                raise ExecutionWorkspaceError("execution start HEAD is unavailable")
            if workspace.head != start_head:
                raise ExecutionWorkspaceError(
                    "execution worktree HEAD does not match execution start HEAD"
                )
            manager.verify_submodules(workspace)
        except (ExecutionWorkspaceError, OSError) as error:
            raise DevlegateError(
                f"cannot safely normalize interrupted execution: {error}"
            ) from error
        failures = state.get("failed_executions", {})
        if not isinstance(failures, dict):
            failures = {}
        failures = {
            **failures,
            str(self._bound_ticket_id(state)): {
                "execution_id": state["execution_id"],
                "generation": state["execution_base_head"],
                "product_head": state["local_head"],
                "remote_head": state["remote_head"],
                "control_head": control_head,
                "todo_fingerprint": _todo_fingerprint(
                    self.control_worktree, self.todo_path
                )[0],
                "reason": f"interrupted: {interruption_kind.replace('_', ' ')}",
                "interrupted": True,
                "interruption_kind": interruption_kind,
                "manual_retry_required": (
                    isinstance(state.get("manual_retry_required"), dict)
                    and state["manual_retry_required"].get("execution_id")
                    == state["execution_id"]
                ),
            },
        }
        if receipt.state == WorkerAttemptState.IDENTIFIED:
            self._record_worker_effect(binding.record_worker_retirement)
        self._save_state(
            "idle",
            handled_remote_head=state["remote_head"],
            handled_control_head=control_head,
            handled_todo_fingerprint=_todo_fingerprint(
                self.control_worktree, self.todo_path
            )[0],
            interrupted_execution_id=state["execution_id"],
            failed_executions=failures,
        )
        with self._snapshot_lock:
            self._watchdog_view = None
        self._publish_service_snapshot(lifecycle="ready", worker_running=False)
        self._refresh_published_status()

    def _agent_render_context(self) -> RenderContext:
        return RenderContext(
            control_branch=self.control_branch,
            backlog_path=self.backlog_path,
            todo_path=self.todo_path,
            review_path=self.review_path,
            accepted_path=self.accepted_path,
            done_path=self.done_path,
            abandoned_path=self.abandoned_path,
            product_branch=self.remote_branch,
        )

    def init_project_result(self, conflicts: str = "abort") -> dict[str, object]:
        try:
            _total, changed = initialize_project(
                self.repo,
                self._agent_render_context(),
                conflicts=conflicts,
                state_dir=self.state_dir,
            )
        except AgentProtocolError as error:
            raise DevlegateError(str(error)) from error
        return {"result": "initialized", "rendered": changed}

    def init_project(self, conflicts: str = "abort") -> int:
        result = self.init_project_result(conflicts)
        print(
            "initialized Devlegate project protocol templates "
            f"and rendered {result['rendered']} agent protocol artifacts"
        )
        return 0

    def render_result(self, check: bool = False) -> dict[str, object]:
        try:
            total, changed = render_project(
                self.repo, self._agent_render_context(), check=check
            )
        except AgentProtocolError as error:
            raise DevlegateError(str(error)) from error
        return {
            "result": "current" if check else "rendered",
            "artifacts": total,
            "changed": changed,
            "check": check,
        }

    def render(self, check: bool = False) -> int:
        result = self.render_result(check)
        if check:
            print("generated agent protocol artifacts are current")
        else:
            print(
                f"rendered {result['artifacts']} agent protocol artifacts "
                f"({result['changed']} changed)"
            )
        return 0

    def upgrade_templates_result(self, check: bool = False) -> dict[str, object]:
        try:
            total, templates, rendered = upgrade_project_templates(
                self.repo, self._agent_render_context(), check=check
            )
        except AgentProtocolError as error:
            raise DevlegateError(str(error)) from error
        return {
            "result": "current" if check else "upgraded",
            "artifacts": total,
            "templates": templates,
            "rendered": rendered,
            "check": check,
        }

    def check_result(
        self, *, emit_output: bool = False
    ) -> tuple[int, dict[str, object]]:
        """Run read-only configuration and checkout diagnostics."""

        def write(*args: object) -> None:
            if emit_output:
                print(*args)

        write(f"Devlegate {__version__} preflight")
        status = self._status_runtime(self.repo)
        control_observation = self._status_git_observation()["control"]
        todo_fingerprint, todo_count = _todo_fingerprint(
            self.control_worktree, self.todo_path
        )
        ticket_store = None
        ticket_error = ""
        try:
            ticket_store = self._ticket_store()
        except DevlegateError as error:
            ticket_error = str(error)
        project_context_error = ""
        try:
            load_project_context(self.repo)
        except ProjectContextError as error:
            project_context_error = str(error)
        local_head = self._resolve_commit_runtime(self.repo, "HEAD") or ""
        remote_ref = f"{self.remote_name}/{self.remote_branch}"
        remote_head = self._resolve_commit_runtime(self.repo, remote_ref) or ""
        generation_differs = (
            str(self._state.get("handled_remote_head", "")) != remote_head
            or str(self._state.get("handled_control_head", ""))
            != (
                self._resolve_commit_runtime(self.control_worktree, "HEAD") or ""
                if self.control_worktree.is_dir()
                else ""
            )
            or str(self._state.get("handled_todo_fingerprint", "")) != todo_fingerprint
        )
        phase = str(self._state.get("phase"))
        owner_live = self._mutation_owner_live()
        platform_supported = hosted_runtime_supported()
        checks = [
            (
                "Platform",
                platform_supported,
                "Linux hosted runtime supported"
                if platform_supported
                else HOSTED_RUNTIME_ERROR,
            ),
            (
                "OPENCODE_MODEL",
                bool(self.opencode_model),
                "set OPENCODE_MODEL in the effective configuration",
            ),
            ("repository root", self.repo.is_dir(), str(self.repo)),
            (
                "product branch",
                bool(self.current_branch) and self.current_branch == self.remote_branch,
                f"current={self.current_branch or '<detached>'}, "
                f"configured={self.remote_branch or '<unset>'}",
            ),
            (
                "configured remote",
                self._remote_exists_for_status(),
                self.remote_name,
            ),
            (
                "poll interval",
                self.poll_interval.isdecimal(),
                "POLL_INTERVAL must be an integer",
            ),
            ("OpenCode executable", shutil.which(self.opencode_bin) is not None, ""),
            (
                "state directory",
                not self.state_dir.is_symlink()
                and (not self.state_dir.exists() or self.state_dir.is_dir()),
                str(self.state_dir),
            ),
            (
                "working tree clean",
                not bool(status),
                "",
            ),
            ("ticket schema", not ticket_error, ticket_error),
            ("dependency graph", not ticket_error, ticket_error),
            (
                "project context",
                not project_context_error,
                project_context_error,
            ),
            (
                "control worktree",
                control_observation is not None,
                f"{self.control_worktree} (run 'devlegate control init')",
            ),
            (
                "control branch",
                control_observation is not None
                and control_observation.branch == self.control_branch,
                self.control_branch,
            ),
            (
                "control remote",
                control_observation is not None
                and control_observation.remote_head is not None,
                f"{self.remote_name}/{self.control_branch}",
            ),
            *[
                (
                    f"workflow directory ({state})",
                    (self.control_worktree / configured_path).is_dir(),
                    str(self.control_worktree / configured_path),
                )
                for state, configured_path in self._workflow_paths().items()
            ],
            (
                "control working tree clean",
                control_observation is not None
                and control_observation.working_tree_clean,
                "",
            ),
            (
                "runtime state",
                phase == "idle" or owner_live,
                (
                    "idle"
                    if phase == "idle"
                    else (
                        f"phase={phase}, stage="
                        f"{self._state.get('execution_stage') or 'none'}; "
                        "mutation owner is active"
                        if owner_live
                        else (
                            f"phase={phase}, stage="
                            f"{self._state.get('execution_stage') or 'none'}; "
                            "mutation-owner reconciliation is required"
                        )
                    )
                ),
            ),
        ]
        failed = False
        check_results: list[dict[str, object]] = []
        for name, passed, detail in checks:
            label = "OK" if passed else "FAIL"
            suffix = f": {detail}" if detail else ""
            check_results.append({"name": name, "passed": passed, "detail": detail})
            write(f"{label:4}  {name}{suffix}")
            failed |= not passed
        if status:
            write("Dirty working tree details:")
            for line in status.rstrip().splitlines():
                write(f"  {line}")
            for name, count in _status_summary(status).items():
                write(f"{name.replace('_', ' ')}: {count}")
        write(f"local HEAD: {local_head}")
        write(f"known remote HEAD: {remote_head or '<unknown>'}")
        display_counts = None
        if remote_head:
            try:
                ahead, behind = self._ahead_behind_runtime(
                    self.repo, local_head, remote_head
                )
                display_counts = f"{ahead} {behind}"
            except GitObservationError:
                display_counts = "<unknown>"
            write(f"ahead/behind: {display_counts}")
        write(f"todo files: {todo_count}")
        write(f"todo fingerprint: {todo_fingerprint}")
        if self.control_worktree.is_dir():
            write(
                "control HEAD: "
                + (
                    control_observation.local_head
                    if control_observation is not None
                    else "<unknown>"
                )
            )
        ticket_counts = None
        selected = None
        if ticket_store is not None:
            ticket_counts = {
                state: sum(ticket.state == state for ticket in ticket_store.tickets)
                for state in WORKFLOW_STATES
            }
            write("Ticket storage:")
            for state in WORKFLOW_STATES:
                write(f"  {state}: {ticket_counts[state]}")
            write(f"Runnable tickets: {len(ticket_store.runnable)}")
            selected = ticket_store.selected()
            if selected is not None:
                write(f"Next runnable: {selected.id} - {selected.title}")
        elif ticket_error:
            write(f"Ticket storage: invalid: {ticket_error}")
        write(f"work generation differs from persisted: {generation_differs}")
        write(
            "remote information is from the existing remote-tracking ref; "
            "check does not fetch"
        )
        details = {
            "ready": not failed,
            "checks": check_results,
            "local_head": local_head,
            "known_remote_head": remote_head or None,
            "ahead_behind": display_counts,
            "todo_files": todo_count,
            "todo_fingerprint": todo_fingerprint,
            "work_generation_differs": generation_differs,
            "dirty_files": status.rstrip().splitlines(),
            "dirty_summary": _status_summary(status),
            "remote_note": (
                "remote information is from the existing remote-tracking ref; "
                "check does not fetch"
            ),
            "control_head": (
                control_observation.local_head
                if control_observation is not None
                else None
            ),
            "ticket_counts": ticket_counts,
            "runnable_tickets": (
                len(ticket_store.runnable) if ticket_store is not None else None
            ),
            "next_runnable": (
                {"id": selected.id, "title": selected.title}
                if selected is not None
                else None
            ),
        }
        write("\nNot ready." if failed else "\nReady.")
        return (1 if failed else 0), details

    def check(self) -> int:
        result, _details = self.check_result(emit_output=True)
        return result
