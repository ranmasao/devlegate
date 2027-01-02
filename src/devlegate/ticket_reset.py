# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Owner-only ticket reset admission, cancellation and replay.

Transport request IDs are deliberately not lifecycle identities. The durable
operation is found by canonical ticket and control lineage on every invocation.
"""

import copy
import re
import secrets
import subprocess

from devlegate.abandonment_publication import encoded, make_transaction
from devlegate.clean_preview import _blob, _control_identity, _tree, canonical_digest
from devlegate.execution_result import ExecutionReportStore
from devlegate.execution_workspace import (
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
)
from devlegate.git import is_ancestor, path_object, remote_ref, resolve_ref_commit
from devlegate.operational_log import service_log
from devlegate.resource_binding import ResourceBinding
from devlegate.tickets import (
    is_canonical_ticket_name,
    parse_ticket_text,
    requeue_transition,
)
from devlegate.worker_supervisor import WorkerSupervisionError

SCHEMA = "devlegate.ticket-reset.v1"
STAGES = {"stopping-worker", "retiring-old-generation", "requeue",
          "releasing-candidates", "queued", "started"}


def log_progress(intent, outcome):
    detail = (
        f"ticket reset ticket_id={intent['ticket_id']} "
        f"operation_id={intent['operation_id']}"
    )
    if intent["status"] == "started":
        detail += f" execution_id={intent['fresh_execution_id']}"
    service_log(f"{detail} stage={intent['status']} {outcome}")


def log_blocked(owner, intent, reason, previous):
    """Report a changed blocker without exposing arbitrary error or worker data."""
    key = (intent["operation_id"], intent["status"], reason)
    if reason == previous or getattr(owner, "_reset_logged_blocker", None) == key:
        return
    owner._reset_logged_blocker = key
    descriptions = {
        "stopping-worker": "worker retirement could not be proven",
        "retiring-old-generation": "resource retirement could not be proven",
        "requeue": "requeue publication or activation could not be proven",
        "releasing-candidates": "candidate retirement could not be proven",
        "queued": "fresh worker launch or retirement could not be proven",
    }
    log_progress(intent, f"blocked reason={descriptions[intent['status']]}")


def validate(state):
    try:
        _validate(state)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("invalid durable ticket reset state") from error


def _validate(state):
    boundaries = state.get("reset_boundaries", {})
    if not isinstance(boundaries, dict) or any(
        not isinstance(ticket_id, str)
        or not is_canonical_ticket_name(f"{ticket_id}.md")
        or not isinstance(executions, list)
        or any(not isinstance(item, str) or not item for item in executions)
        for ticket_id, executions in boundaries.items()
    ):
        raise ValueError("invalid durable reset continuation boundaries")
    intent = state.get("ticket_reset")
    if intent is None:
        return
    if not isinstance(intent, dict) or not {
        "schema", "operation_id", "ticket_id", "status", "control", "blob",
        "source", "source_state", "prior_execution", "prior_reports", "binding",
        "retirement", "transaction", "blocker", "admission_revision",
        "admission_sha256",
        "fresh_execution_id", "fresh_generation", "fresh_configuration",
        "cycle_execution_id", "binding_execution",
        "installation_attempt", "worker_launch_id",
    } == set(intent):
        raise ValueError("invalid durable ticket reset fields")
    if intent["schema"] != SCHEMA or intent["status"] not in STAGES:
        raise ValueError("invalid durable ticket reset stage")
    if intent["binding"] is not None and (
        not isinstance(intent["binding"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", intent["binding"])
    ):
        raise ValueError("invalid reset resource generation reference")
    if intent["installation_attempt"] is not None and (
        intent["binding"] is None or not isinstance(intent["installation_attempt"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", intent["installation_attempt"])
    ):
        raise ValueError("invalid reset application slot")
    if intent["worker_launch_id"] is not None and (
        intent["binding"] is None or not isinstance(intent["worker_launch_id"], str)
        or not re.fullmatch(r"[0-9a-f]{32}", intent["worker_launch_id"])
    ):
        raise ValueError("invalid reset worker attempt reference")
    prior = intent["prior_execution"]
    if prior is not None and (
        not isinstance(prior, dict)
        or set(prior) != {
            "execution_id", "execution_resource_generation", "phase",
        }
    ):
        raise ValueError("invalid reset prior execution reference")
    if intent["cycle_execution_id"] is not None and (
        not isinstance(intent["cycle_execution_id"], str)
        or not intent["cycle_execution_id"]
    ):
        raise ValueError("invalid reset implementation cycle identity")
    token = intent["operation_id"]
    if not isinstance(token, str) or len(token) != 32 or any(
        c not in "0123456789abcdef" for c in token
    ):
        raise ValueError("invalid durable ticket reset identity")
    if not isinstance(intent["prior_reports"], list) or any(
        not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", item)
        for item in intent["prior_reports"]
    ):
        raise ValueError("invalid durable ticket reset report boundary")
    for key in ("ticket_id", "source", "source_state", "admission_revision"):
        if not isinstance(intent[key], str) or not intent[key]:
            raise ValueError("invalid durable ticket reset admission")
    if not is_canonical_ticket_name(f"{intent['ticket_id']}.md") or not re.fullmatch(
        r"[0-9a-f]{40}", intent["blob"],
    ):
        raise ValueError("invalid durable ticket reset ticket identity")
    if intent["admission_sha256"] != canonical_digest(_immutable(intent)):
        raise ValueError("durable ticket reset admission identity changed")
    if not isinstance(intent["retirement"], dict) or (
        intent["blocker"] is not None and not isinstance(intent["blocker"], str)
    ):
        raise ValueError("invalid durable ticket reset progress")
    fresh = intent["fresh_execution_id"]
    if fresh is None:
        if intent["fresh_generation"] is not None or (
            intent["fresh_configuration"] is not None or intent["status"] == "started"
        ):
            raise ValueError("reset fresh execution identity is incomplete")
    elif not isinstance(fresh, str) or not re.fullmatch(r"[0-9a-f]{32}", fresh) or (
        not isinstance(intent["fresh_generation"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", intent["fresh_generation"])
        or not isinstance(intent["fresh_configuration"], dict)
        or set(intent["fresh_configuration"]) != {
            "opencode_bin", "opencode_model", "opencode_agent",
        }
        or any(not isinstance(v, str) for v in intent["fresh_configuration"].values())
    ):
        raise ValueError("invalid reset fresh execution binding")
    if (intent["status"] in {"requeue", "releasing-candidates", "queued", "started"}
            and intent["retirement"].get("status") != "completed"):
        raise ValueError("ticket reset has no proven resource retirement")


def _immutable(intent):
    return {key: intent[key] for key in (
        "schema", "operation_id", "ticket_id", "control", "blob", "source",
        "source_state", "prior_execution", "prior_reports", "binding",
        "admission_revision", "cycle_execution_id", "binding_execution",
        "installation_attempt", "worker_launch_id",
    )}


def _control(owner, head):
    return _control_identity(owner, owner.control_worktree, head)


def response(intent):
    blocker = intent["blocker"] if intent["status"] != "started" else None
    return {
        "accepted": True, "ticket_id": intent["ticket_id"],
        "operation_id": intent["operation_id"],
        "status": "blocked" if blocker else intent["status"],
        "stage": intent["status"], "reason": blocker,
        "fresh_execution_id": intent["fresh_execution_id"],
    }


def active(owner):
    intent = owner._state.get("ticket_reset")
    return isinstance(intent, dict) and intent["status"] not in {"queued", "started"}


def _owns_execution(state, ticket_id, execution_id, generation):
    binding = state.get("execution_resource_generation")
    return (
        isinstance(execution_id, str)
        and state.get("execution_id") == execution_id
        and (binding is None and generation is None or (
            isinstance(binding, str) and binding == generation
        ))
    )


def owns_fresh(state, intent, ticket_id, execution_id):
    return (
        intent["ticket_id"] == ticket_id
        and intent["fresh_execution_id"] == execution_id
        and intent["fresh_generation"] is not None
        and _owns_execution(state, ticket_id, execution_id, intent["fresh_generation"])
    )


def queued_for_worker(state, admission, ticket_id, execution_id):
    intent = state.get("ticket_reset")
    if admission is not None and isinstance(intent, dict) and (
        intent["status"] == "queued"
        and intent["operation_id"] == admission["operation_id"]
        and intent["fresh_generation"] == admission["fresh_generation"]
        and owns_fresh(state, intent, ticket_id, execution_id)
    ):
        return intent
    return None


def cancelling(owner, ticket_id, execution_id):
    intent = owner._state.get("ticket_reset")
    return (
        isinstance(intent, dict) and intent["status"] == "stopping-worker"
        and intent["ticket_id"] == ticket_id and intent["prior_execution"] is not None
        and intent["prior_execution"].get("execution_id") == execution_id
        and _owns_prior(owner, intent)
    )


def _owns_prior(owner, intent):
    prior = intent["prior_execution"]
    if prior is None:
        return owner._bound_ticket_id() != intent["ticket_id"]
    binding = prior.get("execution_resource_generation")
    return owner._bound_ticket_id() == intent["ticket_id"] and _owns_execution(
        owner._state, intent["ticket_id"], prior.get("execution_id"),
        binding,
    )


def bind_fresh(owner, intent, binding, *, pending):
    """Bind only at admission, including replay of the pre-preparation boundary."""
    if intent["fresh_execution_id"] is not None or intent["status"] != "queued":
        raise ValueError("reset fresh admission is already bound or no longer queued")
    resource = binding.intent
    if (
        resource["ticket_id"] != intent["ticket_id"]
        or resource["ticket_blob"] != intent["blob"]
        or resource.get("predecessor_execution") is not None
        or not is_ancestor(
            owner.control_worktree, intent["transaction"]["commit"],
            resource["control"],
            runner=owner._git_runtime,
        )
    ):
        raise ValueError("reset fresh admission does not match the queued requeue")
    if pending:
        from devlegate.recovery import validate_execution_binding

        validate_execution_binding(
            owner._state, ticket_id=owner._bound_ticket_id(), require_pre_worker=True,
        )
        if (
            owner._state.get("execution_stage") is not None
            or resource["control"] != owner._execution_admission().admitted_control
            or not binding.creation_pending()
            or not _namespace_absent(owner, binding.manager)
        ):
            raise ValueError("cannot prove unbound reset admission is pre-launch")
    return {
        **intent, "fresh_execution_id": resource["execution_id"],
        "fresh_generation": resource["generation"],
        "fresh_configuration": owner.reset_worker_configuration(),
    }


def _save(owner, intent, *, release_resources=(), cancel_resources=(), **fields):
    persisted, revision = owner._runtime_store.observe()
    if persisted != owner._state or persisted.get("ticket_reset") != intent:
        raise ValueError("reset runtime authority changed; restart required")
    owner._save_state(
        str(owner._state["phase"]), ticket_reset={**intent, **fields},
        expected_store_revision=revision,
        release_resources=release_resources,
        cancel_resources=cancel_resources,
    )


def admit(owner, ticket_id):
    with owner._runtime_store.owner_session():
        return _admit(owner, ticket_id)


def _admit(owner, ticket_id):
    owner._assert_repository_owner()
    if not isinstance(ticket_id, str) or not is_canonical_ticket_name(
        f"{ticket_id}.md"
    ):
        raise ValueError("reset requires one canonical ticket ID")
    if owner._state_write_uncertain:
        raise ValueError("reset runtime write outcome uncertain; restart required")
    previous = owner._state.get("ticket_reset")
    if previous is not None and previous["ticket_id"] == ticket_id:
        if previous["status"] != "started":
            return response(previous)
        if owner._state.get("phase") == "agent_running" and (
            owns_fresh(
                owner._state, previous, ticket_id, owner._state.get("execution_id"),
            )
            and owner.reset_worker_configuration() == previous["fresh_configuration"]
        ):
            # A lost acknowledgement must not cancel the fresh worker that this
            # very operation just established, or widen its disposal scope.
            return response(previous)
    elif active(owner):
        raise ValueError("another ticket reset is in progress")
    # Queue claim is not native RESET admission. Observe without excluding
    # lifecycle ingress/writes, then compare this exact authority at the gate.
    owner._require_fresh_reset_admission()
    head, _remote_head = owner._sync_control()
    # Control synchronization can settle independently admitted observations and
    # advance the native revision. Bind the plan after that owner work returns.
    owner._require_fresh_reset_admission()
    observed_state, observed_revision = owner._runtime_store.observe()
    if observed_state != owner._state:
        raise ValueError("reset runtime authority changed; restart required")
    control = _control(owner, head)
    if owner._status_runtime(owner.control_worktree):
        raise ValueError("reset blocked: control worktree is dirty")
    workflow = owner._workflow_paths()
    tree = _tree(owner.control_worktree, head, *workflow.values())
    matches = [(state, f"{path}/{ticket_id}.md") for state, path in workflow.items()
               if f"{path}/{ticket_id}.md" in tree]
    if len(matches) != 1:
        raise ValueError("unknown or ambiguous canonical ticket identity")
    state, source = matches[0]
    ticket = parse_ticket_text(
        owner.control_worktree / source, state,
        _blob(owner.control_worktree, tree[source]),
    )
    requeue_transition(ticket)
    if owner.service_snapshot().worker_running and (
        owner._bound_ticket_id() != ticket_id
    ):
        raise ValueError("reset blocked: another ticket's worker owns the service")
    for key in ("delivery", "abandonment_admission",
                "abandonment_publication"):
        if owner._state.get(key) is not None:
            raise ValueError(f"reset blocked by pending owner transaction: {key}")
    reconciliation = owner._state.get("reconciliation")
    transfer = owner._state.get("transfer_progress") or {}
    application_attempt = None
    application_source = None
    settled_human_install = reconciliation is not None and (
        reconciliation.get("status") == "resolved"
        and reconciliation.get("automatic") is True
        and reconciliation.get("externally_resolved") is True
        and reconciliation["ticket_id"] == ticket_id
        and reconciliation.get("resumed_execution_id")
        == owner._state.get("execution_id")
        and owner._state.get("phase") == "agent_pending"
        and owner._state.get("worker_identity") is None
        and not owner._runtime_store.worker_started(
            str(owner._state.get("execution_id")),
        )
    )
    if settled_human_install:
        installed = owner._execution_generation_binding()
        checkpoint = reconciliation["worker_checkpoint"]
        installed.require_unlaunched_install(checkpoint)
        if installed.require_local(clean=True).head != checkpoint:
            raise ValueError(
                "reset installed resolution checkpoint changed"
            )
    elif reconciliation is not None and not (
        owner._bound_ticket_id() == ticket_id
        and reconciliation.get("resumed_execution_id")
        == owner._state.get("execution_id")
        and owner._runtime_store.worker_started(str(owner._state.get("execution_id")))
    ):
        active_binding = transfer.get("active_installation")
        if not (
            reconciliation.get("status") == "pending"
            and reconciliation["ticket_id"] == ticket_id
            and owner._bound_ticket_id() == ticket_id
            and isinstance(active_binding, str)
            and (isinstance(transfer.get("conflict"), dict)
                 or owner._runtime_store.installation(active_binding)[0] is not None)
        ):
            raise ValueError(
                "reset blocked by pending owner transaction: reconciliation"
            )
        from devlegate.active_transfer import ActiveTransfer

        predecessor = owner._execution_generation_binding()
        transaction = ActiveTransfer.admitted(owner, predecessor, reconciliation)
        if transaction.installation_started:
            if transaction.binding.installation()[2]:
                raise ValueError(
                    "native installation is settled; continue the current transfer "
                    "to record custody release before RESET"
                )
            application_attempt = transaction.identity.attempt
            application_source = transaction.source
            application_source.observe_disposition(
                application_attempt=application_attempt,
            )
        else:
            transaction.require_source(transaction.identity)
    reports = ExecutionReportStore(owner.control_worktree).list(ticket_id)
    current = owner._bound_ticket_id() == ticket_id
    reopening = owner._ticket_reopening(head, ticket_id)
    if reopening:
        reports = [report for report in reports if reopening.includes(
            owner.control_worktree, report.control_head, runner=owner._git_runtime,
        )]
        if current and owner._state.get("phase") == "idle":
            current = reopening.includes(
                owner.control_worktree, owner._execution_admission().admitted_control,
                runner=owner._git_runtime,
            )
    if reconciliation is not None and not current:
        raise ValueError("reset cannot discard a reconciliation from a prior opening")
    cycle = owner._runtime_store.open_cycle(ticket_id)
    if cycle is not None and reopening and not reopening.includes(
        owner.control_worktree, cycle.admitted_control, runner=owner._git_runtime,
    ):
        with owner._state_write_lock:
            owner._require_fresh_reset_admission()
            if owner._state != observed_state:
                raise ValueError("reset runtime authority changed; select again")
        owner._prepare_reopened_ticket(
            ticket_id, head, reopening, reset_admission=True,
        )
        observed_state, observed_revision = owner._runtime_store.observe()
        cycle = owner._runtime_store.open_cycle(ticket_id)
        current = owner._bound_ticket_id() == ticket_id
    live_reports = [
        report for report in reports if not report_is_discarded(owner, report)
    ]
    for report in live_reports:
        admitted = owner._execution_admission(report.execution_id)
        if (admitted.ticket_id != ticket_id
                or admitted.admitted_control != report.control_head):
            raise ValueError("reset report differs from immutable admission")
    if ticket.state == "todo" and not live_reports and not current and cycle is None:
        manager = _manager(owner, ticket_id)
        if _namespace_absent(owner, manager):
            with owner._state_write_lock:
                owner._require_fresh_reset_admission()
                if owner._state != observed_state:
                    raise ValueError("reset runtime authority changed; select again")
                owner.wake()
            return {"accepted": True, "ticket_id": ticket_id,
                    "status": "already-fresh", "reason": None}
    binding = owner._resource_intent() if (
        current
    ) else None
    if application_source is not None:
        binding = copy.deepcopy(application_source.intent)
    rework = owner._state.get("rework_provenance")
    if (isinstance(rework, dict) and binding is not None
            and binding.get("transfer_origin") is not None
            and owner._state["phase"] == "agent_pending"
            and owner._state.get("worker_identity") is None
            and not owner._runtime_store.worker_started(
                str(owner._state.get("execution_id")),
            )):
        from devlegate.transfer_transaction import ReworkTransfer

        transaction = ReworkTransfer(
            owner, ResourceBinding(_manager(owner, ticket_id), binding), rework,
        )
        if not transaction.installed:
            if transaction.installation_started:
                if transaction.binding.installation()[2]:
                    raise ValueError(
                        "native installation is settled; continue the current transfer "
                        "to record custody release before RESET"
                    )
                application_attempt = transaction.identity.attempt
                transaction.source.observe_disposition(
                    application_attempt=application_attempt,
                )
            # The unlaunched attempt has no managed checkout of its own. Reset
            # may discard its exact reviewed source, not adopt arbitrary material.
            else:
                transaction.require_source(transaction.identity)
            binding = copy.deepcopy(transaction.source.intent)
    if binding is None and not current:
        candidates = []
        manager = _manager(owner, ticket_id)
        for report in live_reports:
            try:
                candidate = ResourceBinding.for_execution(manager, report.execution_id)
                candidate.require_local(clean=False, read_only=True)
            except (ExecutionWorkspaceError, ValueError, OSError, RuntimeError):
                continue
            candidates.append(candidate.intent)
        if len(candidates) == 1:
            binding = copy.deepcopy(candidates[0])
    if binding is not None:
        admitted = owner._execution_admission(binding["execution_id"])
        if cycle is None or cycle.cycle_id != admitted.cycle_id or any(
            binding.get(field) != expected for field, expected in (
                ("ticket_id", admitted.ticket_id),
                ("control", admitted.admitted_control),
                ("ticket_blob", admitted.admitted_spec_blob),
                ("base", admitted.admitted_base),
            )
        ):
            raise ValueError("reset resource differs from the target cycle admission")
        _prove_lineage(owner, binding, head, ticket_id)
        # A remote workspace branch has no owner publication authority. Preserve
        # a foreign occupant and the source before admitting destructive reset.
        if owner._observe_remote_head(binding["ref"]) is not None:
            raise ValueError("foreign remote work branch; preserve occupant")
    if current and owner._state["phase"] not in {
        "idle", "agent_pending", "agent_running",
    }:
        raise ValueError("reset blocked by pending execution publication")
    if current and owner._state["phase"] != "idle" and owner._state.get(
        "execution_stage"
    ) not in {
        None, "worker-launch", "worker-running", "post-worker", "pre-checkpoint",
        "checkpointing",
        "post-checkpoint", "publishing", "post-publication",
    }:
        raise ValueError("reset blocked by pending execution checkpoint/publication")
    if current and owner._state["phase"] == "agent_running" and owner._state.get(
        "execution_stage",
    ) in {
        "post-checkpoint", "publishing", "post-publication",
    }:
        from devlegate.execution_result import ExecutionReport

        pending = ExecutionReport.from_dict(
            owner._state.get("pending_execution_report"),
        )
        owner._require_checkpoint_authority(pending)
    owner._require_fresh_reset_admission()
    persisted, revision = owner._runtime_store.observe()
    if (persisted != owner._state or persisted != observed_state
            or revision != observed_revision):
        raise ValueError("reset runtime authority changed; restart required")
    intent = {
        "schema": SCHEMA, "operation_id": secrets.token_hex(16),
        "ticket_id": ticket_id, "status": "stopping-worker",
        "control": {"head": head, "resource": control}, "blob": tree[source],
        "source": source, "source_state": state,
        # Phase freezes the pre-launch/retirement proof boundary. Assignment,
        # path/ref and resource preconditions remain in their exact relations.
        "prior_execution": {
            key: owner._state[key] for key in (
                "execution_id", "execution_resource_generation", "phase",
            )
        } if current else None,
        "prior_reports": [r.execution_id for r in reports],
        "binding": binding["generation"] if binding is not None else None,
        "binding_execution": binding["execution_id"] if binding is not None else None,
        "installation_attempt": application_attempt,
        "worker_launch_id": None,
        "cycle_execution_id": cycle.execution_id if cycle is not None else None,
        "retirement": {}, "transaction": None, "blocker": None,
        "admission_revision": revision,
        "fresh_execution_id": None, "fresh_generation": None,
        "fresh_configuration": None,
    }
    intent["admission_sha256"] = canonical_digest(_immutable(intent))
    if binding is not None:
        worker_binding = _reserved_binding(owner, intent)
        worker = worker_binding.find_worker_attempt()
        identity = owner._state.get("worker_identity") if current else None
        if identity is not None and (worker is None or worker.identity != identity):
            raise ValueError("reset worker identity differs from native attempt")
        if worker is not None:
            if (owner._workers.launch_evidence(worker.launch_id)
                    != worker.launch_evidence):
                raise ValueError("reset worker launch-root identity differs")
            intent["worker_launch_id"] = worker.launch_id
            intent["admission_sha256"] = canonical_digest(_immutable(intent))
    with owner._state_write_lock:
        owner._require_fresh_reset_admission()
        if owner._state != observed_state:
            raise ValueError("reset runtime authority changed; select again")
        owner._save_state(
            str(owner._state["phase"]), ticket_reset=intent,
            expected_store_revision=revision,
        )
    log_progress(intent, "admitted")
    return response(intent)


def poll_worker(owner):
    """Run on the worker's owner thread, never on an IPC thread."""
    with owner._operator_command_lock:
        command = owner._claim_waiting_operator_command(reset_only=True)
        if command is None:
            return
    try:
        owner._admit_operator_command(command)
    except Exception:
        # A rejected request (including one for a different ticket) must not
        # interrupt the worker whose owner happened to process it.
        if command.admission_error is None:
            raise
    finally:
        with owner._operator_command_lock:
            owner._forget_operator_command(command)


class ResetStop:
    """Compose the service stop policy with the admitted ticket cancellation."""

    def __init__(self, owner, ticket_id, execution_id):
        self.owner, self.ticket_id, self.execution_id = owner, ticket_id, execution_id

    def __getattr__(self, name):
        return getattr(self.owner._stop_event, name)

    @property
    def kind(self):
        if self.owner._state_write_uncertain:
            return "ticket_reset"
        if cancelling(self.owner, self.ticket_id, self.execution_id):
            return "ticket_reset"
        return getattr(self.owner._stop_event, "kind", None)


def _manager(owner, ticket_id):
    return ExecutionWorkspaceManager(
        owner.repo, owner.execution_worktree_root, ticket_id, runner=owner._git_runtime,
        runtime_store=owner._runtime_store,
    )


def _prove_lineage(owner, binding, control_head, ticket_id):
    if binding["ticket_id"] != ticket_id or not is_ancestor(
        owner.control_worktree, binding["control"], control_head,
        runner=owner._git_runtime,
    ):
        raise ValueError("reset resource belongs to a foreign control lineage")
    if path_object(
        owner.control_worktree, binding["control"], f"{owner.todo_path}/{ticket_id}.md",
        runner=owner._git_runtime,
    ) != binding["ticket_blob"]:
        raise ValueError("reset generation has no exact canonical ticket admission")


def _binding(owner, intent):
    manager = _manager(owner, intent["ticket_id"])
    binding = (_reserved_binding(owner, intent)
               if intent["binding"] is not None else None)
    if binding is not None:
        manager = binding.manager
    # Complete absence proves a nonconflicting namespace without authorizing
    # any deletion or adopting an unbound historical generation.
    if _namespace_absent(owner, manager):
        if binding is not None and intent["retirement"].get("status") in {
            "worktree-pending", "local-pending", "completed",
        }:
            # Lost final-ref ACK still needs the exact retirement WAL to release
            # custody; absence alone is neither settlement nor a new owner.
            binding._validate_intent()
            return binding
        return None
    if intent["binding"] is not None:
        binding._validate_intent()
        return binding
    raise ValueError("reset resources have no exact independent generation binding")


def _reserved_binding(owner, intent):
    manager = _manager(owner, intent["ticket_id"])
    return ResourceBinding.for_generation(
        manager, intent["binding_execution"], intent["binding"],
    )


def _namespace_absent(owner, manager):
    """Never infer mutable remote absence from a local snapshot or IO failure."""
    registrations = manager._registrations()
    if manager.branch == f"devlegate/work/{manager.ticket_id}":
        if manager.unbound_namespace_present(registrations):
            return False
        observed = owner._git_runtime(
            owner.repo, "ls-remote", "--heads", owner.remote_name,
            f"refs/heads/{manager.branch}", f"refs/heads/{manager.branch}/*",
            check=False,
        )
        if observed.returncode:
            raise ValueError("cannot observe unbound remote workspace namespace")
        return not observed.stdout.strip()
    ref = f"refs/heads/{manager.branch}"
    if manager.path.exists() or manager.path.is_symlink() or any(
        p == manager.path.resolve() or r.get("branch") == manager.branch
        for p, r in registrations.items()
    ) or resolve_ref_commit(owner.repo, ref, runner=owner._git_runtime) is not None or (
        remote_ref(owner.repo, owner.remote_name, ref, runner=owner._git_runtime)
        is not None
    ):
        return False
    return True


def advance(owner):
    with owner._runtime_store.owner_session():
        return _advance(owner)


def _advance(owner):
    """Advance durable stages; any uncertain effect holds the scheduler closed."""
    from devlegate.runtime_state_validation import DevlegateError

    owner._assert_repository_owner()
    if not active(owner):
        return
    intent = owner._state["ticket_reset"]
    try:
        if (intent["status"] != "releasing-candidates"
                and not _owns_prior(owner, intent)):
            raise ValueError("reset prior execution or generation no longer matches")
        if intent["status"] == "stopping-worker":
            prior = intent["prior_execution"]
            execution_id = prior.get("execution_id") if prior is not None else None
            if owner._workers.owns(execution_id):
                return
            if intent["binding"] is not None:
                binding = _reserved_binding(owner, intent)
                binding._validate_intent()
                worker = binding.find_worker_attempt()
                if (None if worker is None else worker.launch_id) != (
                    intent["worker_launch_id"]
                ):
                    raise ValueError("reset worker attempt differs from admission")
                from devlegate.runtime_state_validation import (
                    _worker_identity_from_value,
                )

                if worker is not None:
                    identity = _worker_identity_from_value(
                        worker.identity, worker.execution_id,
                    )
                    projected = owner._state.get("worker_identity")
                    if (execution_id == worker.execution_id and projected is not None
                            and projected != worker.identity):
                        raise ValueError(
                            "reset worker identity differs from native attempt",
                        )
                    if not worker.settled:
                        if worker.boundary_inode is not None:
                            from devlegate.worker_attempt import WorkerAttemptState

                            binding.require_current()
                            owner._retire_known_worker_boundary(worker)
                            owner._record_worker_effect(
                                binding.settle_worker, worker.launch_id,
                                WorkerAttemptState.RETIRED if identity is not None
                                else WorkerAttemptState.FAST_EXIT, worker.returncode,
                            )
                            if identity is None and execution_id == worker.execution_id:
                                # FAST_EXIT changes the native read projection to
                                # post-worker. Mirror that derived stage locally
                                # before reset's exact state/revision comparison.
                                owner._state = {**owner._state,
                                                "execution_stage": "post-worker"}
                        elif identity is None:
                            raise ValueError("worker retirement cannot be proved")
                        else:
                            owner._workers.retire(
                                identity,
                                launch_id=worker.launch_id,
                                evidence=worker.launch_evidence,
                            )
                            owner._record_worker_effect(binding.record_worker_retirement)
                    else:
                        owner._require_handoff_worker_retirement(binding)
                if prior is not None and prior.get("phase") != "idle":
                    unlaunched = binding.is_unlaunched_transfer()
                    if unlaunched:
                        binding.require_unlaunched_install()
                    elif binding.is_unlaunched_handoff():
                        binding.require_unlaunched_handoff(binding._expected_head())
                        unlaunched = True
                    elif binding.intent["execution_id"] != execution_id:
                        # Waiting REWORK targets the retired reviewed generation.
                        # Its own pending execution never reached worker admission.
                        binding.require_worker_retirement()
                    elif (prior.get("phase") == "agent_pending"
                          and binding.find_worker_attempt() is None):
                        # The serialized owner admits SQL before launch. RESET
                        # disposes this never-launched subject without inventing
                        # a worker identity, completion or retirement fact.
                        unlaunched = True
                    if not unlaunched:
                        binding.require_worker_retirement()
            _save(owner, intent, status="retiring-old-generation", blocker=None)
            intent = owner._state["ticket_reset"]
            log_progress(intent, "worker retirement proven")
        if intent["status"] == "retiring-old-generation":
            binding = _binding(owner, intent)
            intent = owner._state["ticket_reset"]
            if binding is not None:
                from devlegate.clean_reset import retire_ticket_generation

                retire_ticket_generation(owner, binding)
            else:
                _save(owner, intent, retirement={"status": "completed"})
            intent = owner._state["ticket_reset"]
            _save(owner, intent, status="requeue", blocker=None)
            intent = owner._state["ticket_reset"]
            log_progress(intent, "old generation retirement proven")
        if intent["status"] == "requeue":
            head = intent["control"]["head"]
            if intent["transaction"] is None:
                observed = owner._resolve_commit_runtime(owner.control_worktree, "HEAD")
                if observed != head:
                    raise ValueError("reset control lineage changed before requeue")
                audit_path = (
                    f"resets/{intent['ticket_id']}/{intent['operation_id']}.json"
                )
                changes: dict[str, str | None] = {
                    audit_path: encoded({
                        "schema": SCHEMA, "ticket_id": intent["ticket_id"],
                        "operation_id": intent["operation_id"],
                        "ticket_blob": intent["blob"],
                        "prior_reports": intent["prior_reports"],
                        "cancelled_execution": (
                            intent["prior_execution"].get("execution_id")
                            if intent["prior_execution"] else None
                        ),
                        "disposition": "reset; prior attempt is not a continuation",
                        "resource_generation": intent["binding"],
                    }),
                }
                if intent["source_state"] != "todo":
                    changes[intent["source"]] = None
                    changes[f"{owner.todo_path}/{intent['ticket_id']}.md"] = _blob(
                        owner.control_worktree, intent["blob"],
                    )
                transaction = make_transaction(
                    owner.control_worktree, head, changes,
                    f"Reset {intent['ticket_id']} ({intent['operation_id']})",
                    owner._git_runtime,
                    blob_sources=(
                        {f"{owner.todo_path}/{intent['ticket_id']}.md":
                         intent["source"]}
                        if intent["source_state"] != "todo" else None
                    ),
                )
                if path_object(
                    owner.control_worktree, transaction["commit"],
                    f"{owner.todo_path}/{intent['ticket_id']}.md",
                    runner=owner._git_runtime,
                ) != intent["blob"]:
                    raise ValueError("reset requeue changed the exact ticket blob")
                _save(owner, intent, transaction=transaction)
                intent = owner._state["ticket_reset"]
            owner._publish_abandonment_transaction(intent["transaction"])
            current_control, _upstream = owner._sync_control()
            if path_object(
                owner.control_worktree, current_control,
                f"{owner.todo_path}/{intent['ticket_id']}.md",
                runner=owner._git_runtime,
            ) != intent["blob"]:
                raise ValueError(
                    "reset requeue was superseded by a canonical ticket change",
                )
            failures = dict(owner._state.get("failed_executions", {}))
            failures.pop(intent["ticket_id"], None)
            fields: dict = {
                "ticket_reset": {
                    **intent, "status": "releasing-candidates", "blocker": None,
                },
                "failed_executions": failures, "handled_todo_fingerprint": "",
            }
            for key in (
                "automatic_retry", "force_retry_authorization", "resume_required",
                "manual_retry_required", "rework_provenance",
            ):
                value = owner._state.get(key)
                if isinstance(value, dict) and value.get("ticket_id") == (
                    intent["ticket_id"]
                ):
                    fields[key] = None
            current = intent["prior_execution"] is not None
            if current:
                fields["rework_provenance"] = None
                fields["transfer_progress"] = None
                fields["reconciliation"] = None
                fields["automatic_retry"] = None
                fields["force_retry_authorization"] = None
                fields["resume_required"] = None
            persisted, revision = owner._runtime_store.observe()
            if persisted != owner._state:
                raise ValueError(
                    "reset runtime authority changed before queue activation",
                )
            owner._save_state(
                "idle" if current else str(owner._state["phase"]),
                clear_execution=current, clear_pre_worker_generation=current,
                close_cycles=(
                    (intent["cycle_execution_id"],)
                    if intent["cycle_execution_id"] is not None else ()
                ),
                cycle_discard=(
                    (intent["cycle_execution_id"], "reset",
                     intent["transaction"]["commit"])
                    if intent["cycle_execution_id"] is not None else None
                ),
                expected_store_revision=revision,
                **fields,
                reset_boundaries={
                    **owner._state.get("reset_boundaries", {}),
                    intent["ticket_id"]: intent["prior_reports"],
                },
            )
            intent = owner._state["ticket_reset"]
        if intent["status"] == "releasing-candidates":
            if intent["cycle_execution_id"] is not None:
                owner._retire_discard_candidates(
                    intent["cycle_execution_id"], kind="reset",
                    authority=intent["transaction"]["commit"],
                )
            _save(owner, intent, status="queued", blocker=None)
            log_progress(
                owner._state["ticket_reset"], "requeue published and activated",
            )
            owner.wake()
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError,
            ExecutionWorkspaceError, WorkerSupervisionError, DevlegateError) as error:
        current = owner._state["ticket_reset"]
        if active(owner) and current["operation_id"] == intent["operation_id"]:
            try:
                if not owner._state_write_uncertain:
                    _save(owner, current, blocker=str(error))
            finally:
                log_blocked(owner, current, str(error), current["blocker"])
        raise


def report_is_discarded(owner, report):
    boundary = owner._state.get("reset_boundaries", {}).get(report.ticket_id, [])
    if report.execution_id in boundary:
        return True
    intent = owner._state.get("ticket_reset")
    return isinstance(intent, dict) and report.ticket_id == intent["ticket_id"] and (
        report.execution_id in intent["prior_reports"]
    )


def require_control(owner, binding):
    """Reobserve exact admission lineage before each resource effect."""
    intent = owner._state["ticket_reset"]
    if intent["status"] != "retiring-old-generation" or (
        intent["binding"] != binding.intent["generation"]
        or not _owns_prior(owner, intent)
    ):
        raise ValueError("reset does not own this generation retirement")
    head = owner._resolve_commit_runtime(owner.control_worktree, "HEAD")
    if head != intent["control"]["head"] or _control(owner, head) != (
        intent["control"]["resource"]
    ):
        raise ValueError("reset control lineage or checkout identity changed")
    if owner._status_runtime(owner.control_worktree):
        raise ValueError("reset control worktree changed")
