# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

from pathlib import Path

import pytest

from devlegate import recovery_workspace
from devlegate.execution_workspace import WorkspaceInspection
from devlegate.git import GitAncestryError
from devlegate.reconciliation import (
    prove_linear_lineage,
    same_parent_replacement,
)
from devlegate.recovery import (
    classify_stage,
    classify_stranded_execution,
    interruption_kind,
    validate_execution_binding,
)
from devlegate.recovery_transactions import recover_stranded_execution
from devlegate.recovery_workspace import inspect_bound_workspace


def test_recovery_classification_does_not_authorize_operator_stop():
    state = {
        "phase": "agent_running",
        "execution_stage": "worker-running",
        "execution_interruption_kind": "operator_abort",
        "execution_ticket_id": "TASK-1",
    }

    assert interruption_kind(state) == "operator_abort"
    assert classify_stranded_execution(state).action == "prove-worker-absent"
    assert classify_stage("post-worker") == "worker"


def test_recovery_binding_fails_closed_for_worker_or_result_ownership():
    state = {
        "phase": "agent_pending",
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "execution_base_head": "base",
        "execution_branch": "devlegate/TASK-1",
        "execution_path": "/tmp/worktree",
        "worker_identity": None,
        "pending_execution_report": None,
    }

    assert validate_execution_binding(state, require_pre_worker=True)[0] == "TASK-1"
    state["worker_identity"] = {"pid": 1}
    try:
        validate_execution_binding(state, require_pre_worker=True)
    except ValueError as error:
        assert "worker ownership" in str(error)
    else:
        raise AssertionError("worker ownership must fail closed")

    state["worker_identity"] = None
    del state["worker_identity"]
    with pytest.raises(ValueError, match="persisted worker ownership"):
        validate_execution_binding(state, require_pre_worker=True)


def test_lineage_proofs_reject_merges():
    parents = {"a": ("root",), "b": ("a",), "merge": ("a", "other")}
    proof = prove_linear_lineage("root", ["a", "b"], parents)
    assert proof.valid
    assert not prove_linear_lineage("root", ["merge"], parents).valid
    assert same_parent_replacement("a", "replacement", {"a": ("root",)}) is False


class _WorkerRecoveryOwner:
    def __init__(self, observation):
        self.observation = observation
        self.normalized = []
        self.blocked = []

    def recovery_worker_identity(self, value, execution_id):
        return (value, execution_id)

    def recovery_worker_observation(self, identity):
        return self.observation

    def normalize_stranded_execution(self, interruption):
        self.normalized.append(interruption)

    def recovery_publish_blocked(self, reason):
        self.blocked.append(reason)


def test_stranded_transaction_normalizes_only_after_absence_proof():
    owner = _WorkerRecoveryOwner("absent")
    state = {
        "phase": "agent_running",
        "execution_stage": "worker-running",
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "worker_identity": {"pid": 1},
    }

    assert recover_stranded_execution(owner, state) == "TASK-1"
    assert owner.normalized == ["process_loss"]
    assert owner.blocked == []


def test_stranded_transaction_blocks_live_worker_without_normalization():
    owner = _WorkerRecoveryOwner("matching-live")
    state = {
        "phase": "agent_running",
        "execution_stage": "worker-running",
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "worker_identity": {"pid": 1},
    }

    try:
        recover_stranded_execution(owner, state)
    except ValueError as error:
        assert "still alive" in str(error)
    else:
        raise AssertionError("live worker must block recovery")
    assert owner.normalized == []
    assert owner.blocked


@pytest.mark.parametrize("stage", [None, "pre-checkpoint"])
def test_stranded_transaction_refuses_legacy_stage_without_mutation(stage):
    owner = _WorkerRecoveryOwner("absent")
    state = {
        "phase": "agent_running",
        "execution_stage": stage,
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "worker_identity": None,
    }

    with pytest.raises(ValueError, match="unsafe execution stage"):
        recover_stranded_execution(owner, state)
    assert owner.normalized == []
    assert owner.blocked


def test_stalled_interruption_requires_absence_and_preserves_reason():
    state = {
        "phase": "agent_running",
        "execution_stage": "worker-running",
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "worker_identity": {"pid": 1},
        "execution_interruption_kind": "worker_stalled",
    }
    owner = _WorkerRecoveryOwner("matching-live")
    try:
        recover_stranded_execution(owner, state)
    except ValueError:
        pass
    else:
        raise AssertionError("stalled worker still alive must block recovery")
    assert not owner.normalized

    owner = _WorkerRecoveryOwner("absent")
    assert recover_stranded_execution(owner, state) == "TASK-1"
    assert owner.normalized == ["worker_stalled"]


class _WorkspaceManager:
    branch = "devlegate/TASK-1"
    path = Path("/tmp/execution")

    def inspect(self, _base, _expected):
        return WorkspaceInspection("UNSAFE", "execution branch is missing")

    def _registrations(self):
        return {}


class _WorkspaceOwner:
    repo = Path("/tmp/repo")

    def recovery_workspace_manager(self, _ticket_id):
        return _WorkspaceManager()

    def recovery_git(self, _cwd, *_args, check=False):
        class Result:
            returncode = 1
            stdout = ""

        return Result()

    def recovery_reports(self, _ticket_id):
        return []


def test_workspace_inspection_allows_only_unattached_missing_branch_rebuild(
    monkeypatch,
):
    state = {
        "phase": "agent_pending",
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "execution_base_head": "base",
        "execution_branch": "devlegate/TASK-1",
        "execution_path": "/tmp/execution",
        "worker_identity": None,
        "pending_execution_report": None,
    }

    monkeypatch.setattr(
        recovery_workspace, "run_git", _WorkspaceOwner().recovery_git
    )
    result = inspect_bound_workspace(_WorkspaceOwner(), state)

    assert result.classification == "RECOVERABLE"


def test_workspace_inspection_fails_closed_when_ancestry_cannot_be_observed(
    monkeypatch,
):
    class ExistingBranchManager(_WorkspaceManager):
        def inspect(self, _base, _expected):
            return WorkspaceInspection("UNSAFE", "execution worktree is missing")

    class ExistingBranchOwner(_WorkspaceOwner):
        def recovery_workspace_manager(self, _ticket_id):
            return ExistingBranchManager()

        def recovery_git(self, _cwd, *args, check=False):
            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            result = Result()
            reference = "refs/heads/devlegate/TASK-1"
            if args == ("show-ref", "--verify", reference):
                result.stdout = f"{'a' * 40} {reference}\n"
            elif args == ("rev-parse", "--verify", f"{reference}^{{commit}}"):
                result.stdout = "a" * 40 + "\n"
            return result

    state = {
        "phase": "agent_pending",
        "execution_ticket_id": "TASK-1",
        "execution_id": "exec-1",
        "execution_base_head": "base",
        "execution_branch": "devlegate/TASK-1",
        "execution_path": "/tmp/execution",
        "worker_identity": None,
        "pending_execution_report": None,
    }

    monkeypatch.setattr(
        recovery_workspace, "run_git", ExistingBranchOwner().recovery_git
    )
    monkeypatch.setattr(
        recovery_workspace,
        "is_ancestor",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(GitAncestryError("unreadable")),
    )

    result = inspect_bound_workspace(ExistingBranchOwner(), state)

    assert result.classification == "UNSAFE"
    assert "cannot prove" in result.reason
