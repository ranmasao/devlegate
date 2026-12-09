# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Read-only validation of persisted runtime state."""

import re

from devlegate.abandonment_admission import AbandonmentAdmission
from devlegate.abandonment_evidence import EvidenceError
from devlegate.execution_result import ExecutionReport, ExecutionReportError
from devlegate.reconciliation import has_valid_evidence_identity
from devlegate.review_provenance import ReviewProvenanceError, restore_review_binding
from devlegate.ticket_reset import validate as validate_ticket_reset
from devlegate.worker_supervisor import WorkerProcessIdentity


class DevlegateError(Exception):
    """A user-facing startup error."""


def _is_git_identity(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 40
        and all(character in "0123456789abcdef" for character in value.lower())
    )


def _worker_identity_from_value(
    value: object, execution_id: object | None = None
) -> WorkerProcessIdentity | None:
    if value is None:
        return None
    if (
        not isinstance(value, dict)
        or not set(value).issubset(
            {
                "execution_id",
                "pid",
                "pgid",
                "sid",
                "boot_id",
                "start_time",
                "containment_id",
            }
        )
        or set(value)
        < {
            "execution_id",
            "pid",
            "pgid",
            "sid",
            "boot_id",
            "start_time",
        }
    ):
        raise DevlegateError("invalid worker identity")
    if execution_id is not None and value["execution_id"] != execution_id:
        raise DevlegateError("worker identity does not match execution identity")
    if (
        not isinstance(value["execution_id"], str)
        or not value["execution_id"]
        or not all(
            isinstance(value[field], int)
            and not isinstance(value[field], bool)
            and value[field] > 0
            for field in ("pid", "pgid", "sid")
        )
        or not isinstance(value["start_time"], int)
        or isinstance(value["start_time"], bool)
        or value["start_time"] < 0
        or not isinstance(value["boot_id"], str)
        or not value["boot_id"]
        or (
            "containment_id" in value
            and value["containment_id"] is not None
            and not isinstance(value["containment_id"], str)
        )
    ):
        raise DevlegateError("invalid worker identity")
    return WorkerProcessIdentity(
        value["execution_id"],
        value["pid"],
        value["pgid"],
        value["sid"],
        value["boot_id"],
        value["start_time"],
        value.get("containment_id"),
    )


def validate_state_invariant(state: dict[str, object]) -> None:
    if {"selected_ticket_body", "selected_ticket_title", "selected_ticket_dependencies",
        "execution_control_head", "execution_admitted_base_head", "selected_ticket_id",
        "execution_ticket_id"} & state.keys():
        raise DevlegateError(
            "retired runtime assignment fields require quiescent disposition"
        )
    transition = state.get("execution_product_transition")
    if transition is not None and (
        not isinstance(transition, dict) or transition.get("status") != "adopted"
    ):
        raise DevlegateError(
            "unsettled obsolete product transition cannot be replayed; settle it "
            "with the admitting runtime before upgrading, preserving state "
            "and resources"
        )
    if "operator_recovery" in state:
        raise DevlegateError(
            "pending operator recovery cannot be replayed; settle it before upgrading"
        )
    receipts = state.get("mutable_receipts", {})
    if state.get("clean_reset_intent") is not None or (
        isinstance(receipts, dict) and any(
            isinstance(receipt, dict) and receipt.get("method") == "clean-apply"
            for receipt in receipts.values()
        )
    ):
        raise DevlegateError(
            "obsolete clean reset state cannot be replayed; settle it with the "
            "admitting runtime before upgrading, preserving state and resources"
        )
    try:
        validate_ticket_reset(state)
    except ValueError as error:
        raise DevlegateError(str(error)) from error
    phase = state["phase"]
    admission = state.get("abandonment_admission")
    if admission is not None:
        if "abandonment_target_execution_id" not in state or (
            state["abandonment_target_execution_id"] is not None and (
                not isinstance(state["abandonment_target_execution_id"], str)
                or not state["abandonment_target_execution_id"]
            )
        ):
            raise DevlegateError("abandonment implementation cycle identity is missing")
        try:
            binding = AbandonmentAdmission.restore(admission).as_dict()
        except EvidenceError as error:
            raise DevlegateError(str(error)) from error
        if phase != "idle":
            raise DevlegateError("abandonment admission conflicts with execution phase")
        analysis = state.get("abandonment_analysis")
        if analysis is not None:
            if not isinstance(analysis, dict) or not {
                "stage", "workspace", "worker_identity", "report",
            }.issubset(analysis) or set(analysis) - {
                "stage", "workspace", "worker_identity", "report", "interruption",
                "launch_evidence", "recovery",
            }:
                raise DevlegateError("invalid abandonment analysis state")
            stage = analysis["stage"]
            if stage not in {"prepared", "running", "reported"}:
                raise DevlegateError("invalid abandonment analysis stage")
            workspace = analysis["workspace"]
            if not isinstance(workspace, dict) or set(workspace) != {
                "ticket_id", "path", "manifest_id", "directory_identity",
                "manifest_sha256",
            } or workspace["ticket_id"] != binding["request_id"]:
                raise DevlegateError("invalid abandonment evidence workspace")
            for field in ("manifest_id", "manifest_sha256"):
                digest = workspace[field]
                if not isinstance(digest, str) or len(digest) != 64 or any(
                    char not in "0123456789abcdef" for char in digest
                ):
                    raise DevlegateError("invalid abandonment manifest identity")
            identity = workspace["directory_identity"]
            if not isinstance(identity, list) or len(identity) != 2 or any(
                type(item) is not int or item < 0 for item in identity
            ) or not isinstance(workspace["path"], str) or not (
                workspace["path"].startswith("/")
            ):
                raise DevlegateError(
                    "invalid abandonment workspace filesystem identity"
                )
            _worker_identity_from_value(
                analysis["worker_identity"], binding["execution_id"]
            )
            if stage != "running" and analysis["worker_identity"] is not None:
                raise DevlegateError("abandonment analysis still owns a worker")
            if stage == "reported":
                try:
                    report = ExecutionReport.from_dict(analysis["report"])
                except ExecutionReportError as error:
                    raise DevlegateError(str(error)) from error
                if (
                    report.execution_id != binding["execution_id"]
                    or report.ticket_id != binding["request_id"]
                    or report.control_head != binding["control_head"]
                    or report.code_base_head != binding["product_head"]
                    or report.execution_path != workspace["path"]
                    or report.execution_branch != ""
                    or report.workspace_head is not None
                ):
                    raise DevlegateError("abandonment analysis report binding differs")
            elif analysis["report"] is not None:
                raise DevlegateError("abandonment analysis has a premature result")
    elif state.get("abandonment_analysis") is not None:
        raise DevlegateError("abandonment analysis has no durable admission")
    publication = state.get("abandonment_publication")
    if publication is not None:
        if not isinstance(publication, dict) or set(publication) != {
            "proposal", "terminal",
        } or admission is None or not isinstance(
            state.get("abandonment_analysis"), dict
        ):
            raise DevlegateError("invalid abandonment publication journal")
        if state["abandonment_analysis"]["stage"] != "reported":
            raise DevlegateError("abandonment publication precedes retained result")
        for field in ("proposal", "terminal"):
            transaction = publication[field]
            if field == "terminal" and transaction is None:
                continue
            if not isinstance(transaction, dict) or set(transaction) != {
                "parent", "commit", "changes",
            } or not all(_is_git_identity(transaction[key])
                         for key in ("parent", "commit")):
                raise DevlegateError("invalid abandonment control transaction")
            changes = transaction["changes"]
            if not isinstance(changes, dict) or not changes or not all(
                isinstance(path, str) and isinstance(content, (str, type(None)))
                for path, content in changes.items()
            ):
                raise DevlegateError("invalid abandonment transaction contents")
            if any(content is not None and (
                len(content) != 64 or any(char not in "0123456789abcdef"
                                          for char in content)
            ) for content in changes.values()):
                raise DevlegateError("invalid abandonment transaction digest")
    retirements = state.get("abandonment_retirements")
    if retirements is not None:
        if not isinstance(retirements, dict):
            raise DevlegateError("invalid abandonment retirement journal")
        for target, record in retirements.items():
            if not isinstance(record, dict) or set(record) != {
                "admission", "analysis", "publication", "cleanup", "cycle_execution_id",
            }:
                raise DevlegateError("invalid abandonment retirement record")
            if not isinstance(record["publication"], dict) or (
                record["publication"].get("terminal") is None
            ):
                raise DevlegateError("abandonment retirement lacks terminal identity")
            validate_state_invariant({
                "phase": "idle", "abandonment_admission": record["admission"],
                "abandonment_analysis": record["analysis"],
                "abandonment_publication": record["publication"],
                "abandonment_target_execution_id": record["cycle_execution_id"],
            })
            if record["admission"]["target_id"] != target or (
                record["publication"]["terminal"] is None
            ):
                raise DevlegateError("abandonment retirement lacks terminal identity")
            cleanup = record["cleanup"]
            if not isinstance(cleanup, dict) or set(cleanup) != {
                "status", "worktree", "local_ref", "upstream_ref", "code_pins",
                "reason", "receipts",
            } or cleanup["status"] not in {"pending", "blocked", "retired"} or (
                not isinstance(cleanup["reason"], str)
            ) or any(cleanup[field] not in {"pending", "removing", "absent", "blocked"}
                     for field in (
                         "worktree", "local_ref", "upstream_ref", "code_pins",
            )):
                raise DevlegateError("invalid abandonment cleanup progress")
            if not isinstance(cleanup["receipts"], dict) or any(
                not isinstance(key, str) or not isinstance(receipt, dict)
                or set(receipt) != {"status", "generation", "before", "after", "reason"}
                or receipt["status"] not in {"pending", "removing", "absent", "blocked"}
                or not isinstance(receipt["reason"], str)
                for key, receipt in cleanup["receipts"].items()
            ):
                raise DevlegateError("invalid per-resource abandonment receipt")
    resource = state.get("execution_resource_binding")
    if resource is not None:
        if not isinstance(resource, dict):
            raise DevlegateError("invalid execution resource generation intent")
        generation = resource.get("generation")
        if (
            resource.get("version") != 1
            or not isinstance(generation, str)
            or len(generation) != 64
            or any(character not in "0123456789abcdef" for character in generation)
            or any(
                not _is_git_identity(resource.get(field))
                for field in ("base", "control", "ticket_blob")
            )
            or any(
                resource.get(field) != state.get(state_field)
                for field, state_field in (
                    ("execution_id", "execution_id"),
                    ("path", "execution_path"),
                )
            )
            or resource.get("ref") != f"refs/heads/{state.get('execution_branch')}"
            or resource.get("remote_ref") != resource.get("ref")
            or not isinstance(resource.get("common"), str)
            or not resource["common"].startswith("/")
            or not isinstance(resource.get("remote"), str)
            or not isinstance(resource.get("prior_path_exists"), bool)
        ):
            raise DevlegateError("invalid execution resource generation intent")
    valid_phases = {
        "idle",
        "merge_pending",
        "agent_pending",
        "agent_running",
    }
    if phase not in valid_phases:
        raise DevlegateError(f"invalid state phase: {phase}")
    cleanup = state.get("workspace_cleanup")
    if cleanup is not None:
        if not isinstance(cleanup, dict) or cleanup.get("status") not in {
            "initializing",
            "clean",
            "partial",
            "blocked",
            "reconciled",
            "applied",
            # A completed accepted integration records its per-ticket
            # retirement result before the next idle snapshot is saved.
            "retired",
        }:
            raise DevlegateError("invalid workspace cleanup status")
        if "scan_complete" in cleanup and not isinstance(
            cleanup.get("scan_complete"), bool
        ):
            raise DevlegateError("invalid workspace cleanup scan state")
        if "decisions" in cleanup and not isinstance(
            cleanup.get("decisions"), list
        ):
            raise DevlegateError("invalid workspace cleanup decisions")
    cleanup_event = state.get("workspace_cleanup_event")
    if cleanup_event is not None:
        if not isinstance(cleanup_event, dict) or cleanup_event.get(
            "status"
        ) not in {"retired", "blocked", "skipped"}:
            raise DevlegateError("invalid workspace cleanup event")
        if not isinstance(cleanup_event.get("ticket_id"), str):
            raise DevlegateError("invalid workspace cleanup event identity")
    retirement = state.get("execution_ref_retirement")
    if retirement is not None and (
        not isinstance(retirement, dict)
        or not isinstance(retirement.get("branch"), str)
        or not retirement["branch"].startswith("devlegate/work/")
        or not _is_git_identity(retirement.get("expected_head"))
    ):
        raise DevlegateError("invalid execution ref retirement intent")
    reconciliation = state.get("reconciliation")
    if reconciliation is not None:
        if not isinstance(reconciliation, dict) or reconciliation.get(
            "status"
        ) not in {"pending", "resolving", "resolved"}:
            raise DevlegateError("invalid reconciliation state")
        required_reconciliation = (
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
        )
        if not all(
            isinstance(reconciliation.get(field), str) and reconciliation[field]
            for field in required_reconciliation
        ):
            raise DevlegateError("invalid reconciliation identity")
        status = reconciliation["status"]
        if "rewrite_stage" in reconciliation:
            raise DevlegateError("finish the obsolete pending rewrite before upgrading")
        if status == "resolving" and reconciliation.get("resolution") != "resume":
            raise DevlegateError("resolving reconciliation must be a resume")
        if "resolution" in reconciliation and reconciliation["resolution"] not in {
            None,
            "resume",
            "update-base",
        }:
            raise DevlegateError("invalid reconciliation resolution")
        if "reason" in reconciliation and not isinstance(
            reconciliation["reason"], str
        ):
            raise DevlegateError("invalid reconciliation reason")
        if "retry_authorized" in reconciliation and reconciliation[
            "retry_authorized"
        ] is not True:
            raise DevlegateError("invalid retained execution retry authorization")
        if "execution_remote_head" in reconciliation and not (
            reconciliation["execution_remote_head"] is None
            or _is_git_identity(reconciliation["execution_remote_head"])
        ):
            raise DevlegateError("invalid reconciliation execution remote identity")
        resumed = reconciliation.get("resumed_execution_id")
        if resumed is not None and (
            not isinstance(resumed, str) or not re.fullmatch(r"[0-9a-f]{32}", resumed)
            or resumed == reconciliation["execution_id"]
            or status != "resolved" or reconciliation.get("resolution") != "update-base"
            or not has_valid_evidence_identity(reconciliation)
            or not _is_git_identity(reconciliation.get("effective_base"))
            or not _is_git_identity(reconciliation.get("displaced_checkpoint"))
            or not isinstance(reconciliation.get("externally_resolved"), bool)
            or "execution_report" not in reconciliation
        ):
            raise DevlegateError("invalid reconciled transfer continuation")
        if "execution_report" in reconciliation:
            report_binding = reconciliation
            while "installed_source" in report_binding:
                prior = report_binding["installed_source"]
                source_head = (report_binding.get("displaced_checkpoint")
                               if report_binding.get("resumed_execution_id")
                               else report_binding["worker_checkpoint"])
                if (
                    not isinstance(prior, dict)
                    or prior.get("status") != "resolved"
                    or prior.get("automatic") is not True
                    or prior.get("externally_resolved") is not False
                    or not has_valid_evidence_identity(prior)
                    or prior.get("resumed_execution_id")
                    != report_binding.get("execution_id")
                    or prior.get("effective_base") != report_binding["original_base"]
                    or prior.get("worker_checkpoint") != source_head
                    or prior.get("execution_report")
                    != reconciliation["execution_report"]
                    or any(prior.get(key) != reconciliation[key] for key in (
                        "ticket_id", "control_head", "execution_branch",
                        "execution_path",
                    ))
                ):
                    raise DevlegateError("invalid installed reconciliation source")
                report_binding = prior
            checkpoint_field = (
                "displaced_checkpoint" if report_binding.get("resumed_execution_id")
                else "worker_checkpoint"
            )
            try:
                report = ExecutionReport.from_dict(
                    reconciliation["execution_report"]
                )
            except ExecutionReportError as error:
                raise DevlegateError(
                    "invalid retained reconciliation report"
                ) from error
            if not all(
                actual == report_binding.get(expected)
                for actual, expected in (
                    (report.ticket_id, "ticket_id"),
                    (report.execution_id, "execution_id"),
                    (report.code_base_head, "original_base"),
                    (report.control_head, "control_head"),
                    (report.execution_branch, "execution_branch"),
                    (report.execution_path, "execution_path"),
                    (report.workspace_head, checkpoint_field),
                )
            ):
                raise DevlegateError(
                    "retained reconciliation report binding is invalid"
                )
    _validate_transfer_progress(state)
    failures = state.get("failed_executions", {})
    if not isinstance(failures, dict) or not all(
        isinstance(ticket_id, str)
        and isinstance(value, dict)
        and all(
            isinstance(value.get(field), str)
            for field in (
                "execution_id",
                "product_head",
                "remote_head",
                "control_head",
                "todo_fingerprint",
                "reason",
            )
        )
        for ticket_id, value in failures.items()
    ):
        raise DevlegateError("invalid state: failed execution metadata is invalid")

    def validate_automatic_retry(value: object, *, current: bool) -> None:
        if value is None:
            return
        if not isinstance(value, dict):
            raise DevlegateError("invalid automatic retry state")
        status = value.get("status")
        current_statuses = {"pending", "pending_admission", "admitted"}
        terminal_statuses = {"completed", "not_admitted"}
        valid_statuses = current_statuses if current else terminal_statuses
        if status not in valid_statuses:
            raise DevlegateError("invalid automatic retry status")
        required = {
            "status",
            "reason",
            "ticket_id",
            "stale_execution_id",
            "original_base",
            "worker_checkpoint",
            "product_head",
            "control_head",
        }
        if status in {"pending_admission", "admitted", "completed"}:
            required.add("fresh_execution_id")
        if status == "not_admitted" and "fresh_execution_id" in value:
            required.add("fresh_execution_id")
        if status == "completed":
            required.add("completed_conclusion")
        if not required.issubset(value):
            raise DevlegateError("automatic retry identity is incomplete")
        allowed = required
        if set(value) != allowed:
            raise DevlegateError("automatic retry fields are invalid")
        for field in (
            "reason",
            "ticket_id",
            "stale_execution_id",
            "worker_checkpoint",
        ):
            if not isinstance(value.get(field), str) or not value[field]:
                raise DevlegateError("automatic retry identity is invalid")
        for field in ("original_base", "product_head", "control_head"):
            if not _is_git_identity(value.get(field)):
                raise DevlegateError("automatic retry Git identity is invalid")
        if "fresh_execution_id" in required and (
            not isinstance(value.get("fresh_execution_id"), str)
            or not value["fresh_execution_id"]
        ):
            raise DevlegateError("automatic retry fresh execution is invalid")
        if "completed_conclusion" in required and (
            not isinstance(value.get("completed_conclusion"), str)
            or not value["completed_conclusion"]
        ):
            raise DevlegateError("automatic retry conclusion is invalid")

    validate_automatic_retry(state.get("automatic_retry"), current=True)
    validate_automatic_retry(state.get("last_automatic_retry"), current=False)
    identity = _worker_identity_from_value(
        state.get("worker_identity"), state.get("execution_id")
    )
    interruption_kind = state.get("execution_interruption_kind")
    if interruption_kind is not None and (
        not isinstance(interruption_kind, str)
        or interruption_kind
        not in {
            "operator_abort",
            "service_shutdown",
            "process_loss",
            "worker_stalled",
            "ticket_reset",
        }
    ):
        raise DevlegateError("invalid execution interruption kind")
    manual_retry = state.get("manual_retry_required")
    if manual_retry is not None and (
        not isinstance(manual_retry, dict)
        or set(manual_retry)
        != {
            "ticket_id",
            "execution_id",
            "generation",
            "request_id",
        }
        or any(
            not isinstance(manual_retry.get(field), str) or not manual_retry[field]
            for field in ("ticket_id", "execution_id", "generation", "request_id")
        )
    ):
        raise DevlegateError("invalid manual retry marker")
    if phase == "idle" and identity is not None:
        raise DevlegateError("invalid idle state: worker identity is still active")
    accepted_integration = state.get("accepted_integration")
    if accepted_integration is not None:
        if phase != "idle":
            raise DevlegateError(
                "accepted integration state is only valid while idle"
            )
        product_transition = (
            accepted_integration.get("product_transition")
            if isinstance(accepted_integration, dict)
            else None
        )
        integration_keys = (
            set(accepted_integration)
            if isinstance(accepted_integration, dict)
            else set()
        )
        if (
            not isinstance(accepted_integration, dict)
            or not {"ticket_id", "checkpoint", "control_head"}.issubset(
                integration_keys
            )
            or integration_keys - {
                "ticket_id",
                "checkpoint",
                "control_head",
                "control_predecessor",
                "product_transition",
                "execution_id",
            }
            or not (
                isinstance(accepted_integration.get("ticket_id"), str)
                and bool(accepted_integration["ticket_id"])
                and _is_git_identity(accepted_integration.get("checkpoint"))
                and _is_git_identity(accepted_integration.get("control_head"))
                and (
                    "control_predecessor" not in accepted_integration
                    or _is_git_identity(
                        accepted_integration.get("control_predecessor")
                    )
                )
                and (
                    "execution_id" not in accepted_integration
                    or (
                        isinstance(accepted_integration.get("execution_id"), str)
                        and bool(accepted_integration["execution_id"])
                    )
                )
            )
            or (
                product_transition is not None
                and (
                    not isinstance(product_transition, dict)
                    or set(product_transition)
                    not in (
                        {"status", "admitted_base", "predecessor"},
                        {
                            "status",
                            "admitted_base",
                            "predecessor",
                            "integration",
                        },
                    )
                    or product_transition.get("status")
                    not in {"merging", "merged", "published"}
                    or not _is_git_identity(product_transition.get("admitted_base"))
                    or not _is_git_identity(product_transition.get("predecessor"))
                    or (
                        product_transition.get("status") in {"merged", "published"}
                        and not _is_git_identity(
                            product_transition.get("integration")
                        )
                    )
                )
            )
        ):
            raise DevlegateError("invalid accepted integration state")
    if phase == "idle":
        return
    if phase == "merge_pending":
        required_fields = (
            "local_head",
            "remote_head",
            "changed_paths",
            "control_head",
        )
        if not all(isinstance(state.get(field), str) for field in required_fields):
            raise DevlegateError(
                "invalid merge_pending state: synchronization coordinates "
                "are incomplete"
            )
        return
    required_fields = ("local_head", "remote_head", "changed_paths")
    if not all(isinstance(state.get(field), str) for field in required_fields):
        raise DevlegateError(
            f"invalid {phase} state: synchronization coordinates are incomplete"
        )
    has_id = isinstance(state.get("execution_id"), str) and bool(state["execution_id"])
    if not has_id:
        raise DevlegateError(
            f"invalid {phase} state: selected ticket binding is incomplete"
        )
    if not isinstance(state.get("control_head"), str):
        raise DevlegateError(
            f"invalid {phase} state: control revision identity is incomplete"
        )
    stage = state.get("execution_stage")
    if stage is not None and stage not in {
        "worker-launch",
        "worker-running",
        "post-worker",
        "pre-checkpoint",
        "checkpointing",
        "post-checkpoint",
        "publishing",
        "post-publication",
        "lifecycle",
    }:
        raise DevlegateError("invalid execution stage")
    if phase == "agent_running" and stage == "worker-running" and identity is None:
        raise DevlegateError("worker-running state requires worker identity")
    if (
        phase == "agent_running"
        and stage
        in {
            "worker-launch",
            "post-worker",
            "pre-checkpoint",
            "checkpointing",
            "post-checkpoint",
            "publishing",
            "post-publication",
            "lifecycle",
        }
        and identity is not None
    ):
        raise DevlegateError("later execution stage cannot retain worker identity")
    if phase == "agent_running" and stage in {
        "checkpointing",
        "post-checkpoint",
        "publishing",
        "post-publication",
    }:
        pending = state.get("pending_execution_report")
        try:
            report = ExecutionReport.from_dict(pending)
        except ExecutionReportError as error:
            raise DevlegateError(
                f"invalid {stage} state: pending execution report is invalid"
            ) from error
        if stage == "checkpointing":
            if report.workspace_head is not None:
                raise DevlegateError(
                    "invalid checkpointing state: checkpoint identity is premature"
                )
        elif not report.workspace_head:
            raise DevlegateError(
                f"invalid {stage} state: checkpoint identity is missing"
            )
        if not _is_git_identity(state.get("execution_start_head")):
            raise DevlegateError(
                f"invalid {stage} state: execution start HEAD is missing or invalid"
            )
    execution_fields = (
        "execution_base_head",
        "execution_branch",
        "execution_path",
        "execution_id",
    )
    if phase in {"agent_pending", "agent_running"} and (
        not all(
            field in state for field in (*execution_fields, "execution_remote_head")
        )
        or not all(
            isinstance(state.get(field), str) and state[field]
            for field in execution_fields
        )
        or not (
            state.get("execution_remote_head") is None
            or (
                isinstance(state.get("execution_remote_head"), str)
                and bool(state["execution_remote_head"])
            )
        )
    ):
        raise DevlegateError(
            "invalid state: execution workspace binding is incomplete"
        )
    if "execution_remote_head" in state and not (
        state["execution_remote_head"] is None
        or (
            isinstance(state["execution_remote_head"], str)
            and bool(state["execution_remote_head"])
        )
    ):
        raise DevlegateError(
            "invalid state: execution remote revision identity is invalid"
        )
    if phase == "agent_pending" and "worker_identity" not in state:
        raise DevlegateError(
            "agent_pending state requires persisted worker ownership marker"
        )
    rework = state.get("rework_provenance")
    if rework is not None:
        if not isinstance(rework, dict):
            raise DevlegateError("invalid state: rework provenance is malformed")
        ticket_id = resource.get("ticket_id") if isinstance(resource, dict) else None
        review = rework.get("review")
        if not isinstance(ticket_id, str) and isinstance(review, dict):
            artifact = review.get("path")
            parts = artifact.split("/") if isinstance(artifact, str) else []
            if len(parts) == 3 and parts[0] == "reviews" and parts[2].endswith(".md"):
                ticket_id = parts[1]
        previous_execution = rework.get("previous_execution_id")
        previous_checkpoint = rework.get("previous_report_checkpoint")
        previous_control = rework.get("previous_control_head")
        if not all(
            isinstance(item, str)
            for item in (
                ticket_id,
                previous_execution,
                previous_checkpoint,
                previous_control,
            )
        ):
            raise DevlegateError(
                "invalid state: rework execution binding is incomplete"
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
            raise DevlegateError(f"invalid state: {error}") from error


def _validate_transfer_progress(state):
    rework = state.get("rework_provenance")
    obsolete = {"preparation_stage", "confirmation", "candidate", "conflict",
                "resolution_error"}
    if isinstance(rework, dict) and obsolete & rework.keys():
        if state.get("phase") in {"agent_pending", "agent_running"}:
            raise DevlegateError("finish the obsolete pending REWORK before upgrading")
    progress = state.get("transfer_progress")
    if progress is None:
        return
    if not isinstance(progress, dict) or not progress.keys() <= {
        "active_binding", "conflict", "confirmation",
        "resolution_error", "candidate", "automatic",
    }:
        raise DevlegateError("invalid transfer progress")
    active = progress.get("active_binding")
    if active is not None:
        source = state.get("reconciliation") or {}
        if (
            not isinstance(active, dict)
            or state.get("phase") != "idle"
            or source.get("status") != "pending"
            or active.get("ticket_id") != source.get("ticket_id")
            or active.get("execution_id") == source.get("execution_id")
            or not _is_git_identity(active.get("base"))
            or active.get("base") == source.get("original_base")
            or active.get("prior_remote") != source.get("execution_remote_head")
            or ("automatic" in progress and progress["automatic"] is not True)
        ):
            raise DevlegateError("invalid active transfer admission")
    elif (state.get("phase") != "agent_pending" or not isinstance(rework, dict)
          or "automatic" in progress):
        raise DevlegateError("invalid reviewed transfer admission")
    conflict, candidate = progress.get("conflict"), progress.get("candidate")
    if conflict is not None and (
        not isinstance(conflict, dict) or candidate is not None
    ):
        raise DevlegateError("invalid transfer conflict")
    confirmation = progress.get("confirmation")
    if confirmation is not None and (
        conflict is None or not isinstance(confirmation, dict)
        or not isinstance(confirmation.get("request_id"), str)
        or not isinstance(confirmation.get("source_digest"), str)
    ):
        raise DevlegateError("invalid transfer confirmation")
    if candidate is not None and (
        not isinstance(candidate, dict)
        or candidate.keys() != {"path", "head", "tree", "effect", "resolved"}
        or not _is_git_identity(candidate["head"])
        or not _is_git_identity(candidate["tree"])
        or not isinstance(candidate["resolved"], bool)
    ):
        raise DevlegateError("invalid installed transfer candidate")
