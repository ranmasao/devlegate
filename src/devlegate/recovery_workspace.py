# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Fail-closed read-only inspection of an admitted execution workspace.

This module classifies the pre-worker boundary without changing the repository.
Runtime state, Git authority, and worker scheduling remain capabilities of the
serialized ``ServiceEngine`` owner.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from devlegate.execution_workspace import (
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
    WorkspaceInspection,
)
from devlegate.recovery import validate_execution_binding
from devlegate.resource_binding import ResourceBinding
from devlegate.worker_attempt import WorkerAttemptState


class WorkspaceRecoveryCapabilities(Protocol):
    """Narrow owner operations required by read-only workspace inspection."""

    def recovery_workspace_manager(
        self, ticket_id: str
    ) -> ExecutionWorkspaceManager: ...

    def recovery_bound_ticket_id(self, state: dict[str, object]) -> str | None: ...


def inspect_bound_workspace(
    owner: WorkspaceRecoveryCapabilities, state: dict[str, object]
) -> WorkspaceInspection:
    """Classify a persisted pre-worker binding without changing the repository."""
    values = (owner.recovery_bound_ticket_id(state), *(
        state.get(field)
        for field in (
            "execution_id",
            "execution_base_head",
            "execution_branch",
            "execution_path",
        )
    ))
    if not all(isinstance(value, str) and value for value in values):
        return WorkspaceInspection(
            "UNSAFE", "persisted execution workspace binding is incomplete"
        )
    ticket_id, execution_id, base_head, branch, path = values
    try:
        validate_execution_binding(state, ticket_id=ticket_id, require_pre_worker=True)
        manager = owner.recovery_workspace_manager(ticket_id)
    except (ValueError, ExecutionWorkspaceError, OSError) as error:
        return WorkspaceInspection("UNSAFE", str(error))
    intent = None
    if state.get("execution_resource_generation") is not None:
        try:
            binding = ResourceBinding.for_generation(
                manager, execution_id, state["execution_resource_generation"],
            )
            if branch != manager.branch or Path(path) != manager.path:
                return WorkspaceInspection(
                    "UNSAFE", "persisted execution workspace binding is invalid",
                )
            intent = binding.intent
            rework = state.get("rework_provenance")
            if (
                state.get("phase") == "agent_pending"
                and state.get("worker_identity") is None
                and not binding.store(manager).worker_started(execution_id)
                and isinstance(rework, dict)
                and not (state.get("transfer_progress") or {}).get("candidate")
                and (intent.get("transfer_origin")
                     or binding.custody()[0] == "preparing")
            ):
                # Only the REWORK transaction can prove and complete its effects.
                # This is permission to route to preparation, not to launch.
                return WorkspaceInspection("REUSABLE", "REWORK preparation is pending")
            if binding.creation_pending():
                return WorkspaceInspection(
                    "REUSABLE", "generation intent is untouched; creation is pending"
                )
            binding.require_local(clean=False)
        except (ExecutionWorkspaceError, OSError, ValueError) as error:
            return WorkspaceInspection(
                "UNSAFE", f"generation identity unproven: {error}"
            )
    else:
        return WorkspaceInspection("UNSAFE", "execution has no resource authorization")
    expected_head = state.get("execution_start_head")
    topology = manager.inspect(
        base_head, expected_head if isinstance(expected_head, str) else None
    )
    if topology.classification == "REUSABLE":
        return topology

    worker = binding.find_worker_attempt()
    if (topology.reason == "execution worktree is dirty"
            and worker is not None
            and (worker.state in {
                WorkerAttemptState.CLOSED, WorkerAttemptState.LAUNCH_FAILED,
            } or binding.store(manager).worker_started(execution_id))):
        workspace = binding.require_local(clean=False)
        if workspace.head == worker.start:
            return WorkspaceInspection(
                "REUSABLE",
                "no-start workspace retains exact START and local custody", workspace,
            )

    # The generation gate above proves the exact installed local checkpoint.
    # Preserve pre-worker edits independently of review candidate publication.
    if (
        topology.reason == "execution worktree is dirty"
        and state.get("phase") == "agent_pending"
        and state.get("worker_identity") is None
        and not binding.store(manager).worker_started(execution_id)
        and isinstance(state.get("rework_provenance"), dict)
        and ((state.get("transfer_progress") or {}).get("candidate") is not None
             or isinstance(intent, dict) and intent.get("predecessor_execution"))
    ):
        try:
            workspace = binding.require_local(clean=False)
        except (ExecutionWorkspaceError, OSError) as error:
            return WorkspaceInspection("UNSAFE", str(error))
        return WorkspaceInspection(
            "REUSABLE", "dirty rework workspace has exact local custody", workspace,
        )

    return WorkspaceInspection(
        "UNSAFE",
        f"historical workspace reconstruction is unsupported: {topology.reason}",
    )
