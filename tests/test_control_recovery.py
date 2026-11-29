# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: F403, F405, I001
"""Retry, reconciliation, recovery, and worker-identity engine semantics."""

from _control_support import *  # noqa: F403,F405

from contextlib import nullcontext
from collections import Counter
import hashlib
import json
import devlegate.runtime as runtime_module

import devlegate.recovery_transactions as recovery_transactions
from devlegate.git import resolve_commit
from devlegate.worker_egress import WorkerClaim


def _replace_raw_state(devlegate, **values):
    state = dict(devlegate._state)
    state.update(values)
    devlegate._runtime_store.replace(state)
    devlegate._state = devlegate._runtime_store.load()


class _ControlLineageOwner:
    def __init__(self):
        self.admissions = 0
        self.reset = False

    def recovery_lock(self):
        return nullcontext()

    def validate_control_reconcile_admission(self, _from_head, _to_head):
        self.admissions += 1

    def validate_control_worktree(self):
        pass

    def reload_ticket_store(self):
        pass

    def recovery_log(self, _message):
        pass


def _control_lineage_runner(
    refs, *, race=None, unreadable_after_create=False, unreadable_initially=False
):
    calls = []
    evidence_reads = 0

    def runner(_cwd, *args, check):
        nonlocal evidence_reads
        calls.append(args)
        if args[:3] == ("show-ref", "--verify", "--quiet"):
            reference = args[3]
            if reference.startswith("refs/devlegate/recovery/control/"):
                evidence_reads += 1
                if unreadable_initially and evidence_reads == 1:
                    return subprocess.CompletedProcess(
                        [], 128, "", "repository unreadable"
                    )
                if unreadable_after_create and evidence_reads == 2:
                    return subprocess.CompletedProcess(
                        [], 128, "", "repository unreadable"
                    )
            if reference in refs:
                return subprocess.CompletedProcess([], 0, "", "")
            return subprocess.CompletedProcess([], 1, "", "")
        if args[:2] == ("show-ref", "--verify"):
            reference = args[2]
            if reference in refs:
                return subprocess.CompletedProcess(
                    [], 0, f"{refs[reference]} {reference}\n", ""
                )
            return subprocess.CompletedProcess([], 128, "", "opaque diagnostic")
        if args[:2] == ("rev-parse", "--verify"):
            reference = args[2].removesuffix("^{commit}")
            if reference in refs:
                return subprocess.CompletedProcess([], 0, f"{refs[reference]}\n", "")
            return subprocess.CompletedProcess([], 128, "", "opaque diagnostic")
        if args[0] == "update-ref":
            _, reference, object_id, _expected_old = args
            if race is not None:
                refs[reference] = race
                return subprocess.CompletedProcess([], 1, "", "reference exists")
            refs[reference] = object_id
            return subprocess.CompletedProcess([], 0, "", "")
        if args[:2] == ("reset", "--hard"):
            return subprocess.CompletedProcess([], 0, "", "")
        raise AssertionError(args)

    return runner, calls


def test_control_lineage_absent_evidence_is_created_and_reproved(monkeypatch, tmp_path):
    source, target = "a" * 40, "b" * 40
    refs = {}
    runner, calls = _control_lineage_runner(refs)
    owner = _ControlLineageOwner()
    monkeypatch.setattr(recovery_transactions, "run_git", runner)

    recovery_transactions.reconcile_control_lineage(
        owner, source, target, repo=tmp_path, control_worktree=tmp_path, take_lock=True
    )

    evidence = f"refs/devlegate/recovery/control/{source}-{target}"
    assert refs[evidence] == source
    assert ("update-ref", evidence, source, "") in calls
    assert ("reset", "--hard", target) in calls
    assert owner.admissions == 3


@pytest.mark.parametrize(
    ("existing", "unreadable", "expected_writes"),
    [
        (
            None,
            False,
            "create-and-adopt",
        ),
        (
            "a" * 40,
            False,
            "adopt-existing",
        ),
        (
            "c" * 40,
            False,
            "reject-conflict",
        ),
        (None, True, "reject-unreadable"),
    ],
)
def test_control_lineage_effects_follow_proven_evidence(
    monkeypatch, tmp_path, existing, unreadable, expected_writes
):
    """Evidence probes may evolve; the guarded writes and their proof may not."""
    source, target = "a" * 40, "b" * 40
    evidence = f"refs/devlegate/recovery/control/{source}-{target}"
    refs = {} if existing is None else {evidence: existing}
    runner, calls = _control_lineage_runner(
        refs, unreadable_initially=unreadable
    )
    monkeypatch.setattr(recovery_transactions, "run_git", runner)

    succeeds = not unreadable and (existing is None or existing == source)
    if succeeds:
        recovery_transactions.reconcile_control_lineage(
            _ControlLineageOwner(), source, target,
            repo=tmp_path, control_worktree=tmp_path, take_lock=True,
        )
    else:
        with pytest.raises(ValueError):
            recovery_transactions.reconcile_control_lineage(
                _ControlLineageOwner(), source, target,
                repo=tmp_path, control_worktree=tmp_path, take_lock=True,
            )

    assert not any(call[0] in {"fetch", "push", "ls-remote"} for call in calls)
    writes = [call for call in calls if call[0] in {"update-ref", "reset"}]
    if expected_writes == "create-and-adopt":
        assert writes == [
            ("update-ref", evidence, source, ""),
            ("reset", "--hard", target),
        ]
    elif expected_writes == "adopt-existing":
        assert writes == [("reset", "--hard", target)]
    else:
        assert writes == []

    if succeeds:
        reset_at = calls.index(("reset", "--hard", target))
        assert ("show-ref", "--verify", evidence) in calls[:reset_at]
        assert (
            "rev-parse", "--verify", f"{evidence}^{{commit}}"
        ) in calls[:reset_at]


@pytest.mark.parametrize("existing", ["a" * 40, "c" * 40])
def test_control_lineage_replay_never_overwrites_evidence(
    monkeypatch, tmp_path, existing
):
    source, target = "a" * 40, "b" * 40
    evidence = f"refs/devlegate/recovery/control/{source}-{target}"
    refs = {evidence: existing}
    runner, calls = _control_lineage_runner(refs)
    owner = _ControlLineageOwner()
    monkeypatch.setattr(recovery_transactions, "run_git", runner)

    if existing == source:
        recovery_transactions.reconcile_control_lineage(
            owner,
            source,
            target,
            repo=tmp_path,
            control_worktree=tmp_path,
            take_lock=True,
        )
        assert ("reset", "--hard", target) in calls
    else:
        with pytest.raises(ValueError, match="another commit"):
            recovery_transactions.reconcile_control_lineage(
                owner,
                source,
                target,
                repo=tmp_path,
                control_worktree=tmp_path,
                take_lock=True,
            )
        assert ("reset", "--hard", target) not in calls
    assert not any(call[0] == "update-ref" for call in calls)


@pytest.mark.parametrize("race", ["a" * 40, "c" * 40])
def test_control_lineage_create_race_adopts_only_matching_pin(
    monkeypatch, tmp_path, race
):
    source, target = "a" * 40, "b" * 40
    refs = {}
    runner, calls = _control_lineage_runner(refs, race=race)
    monkeypatch.setattr(recovery_transactions, "run_git", runner)

    if race == source:
        recovery_transactions.reconcile_control_lineage(
            _ControlLineageOwner(), source, target,
            repo=tmp_path, control_worktree=tmp_path, take_lock=False,
        )
        assert ("reset", "--hard", target) in calls
    else:
        with pytest.raises(ValueError, match="another commit"):
            recovery_transactions.reconcile_control_lineage(
                _ControlLineageOwner(), source, target,
                repo=tmp_path, control_worktree=tmp_path, take_lock=False,
            )
        assert ("reset", "--hard", target) not in calls


def test_control_lineage_unreadable_evidence_never_resets(monkeypatch, tmp_path):
    source, target = "a" * 40, "b" * 40
    refs = {}
    runner, calls = _control_lineage_runner(refs, unreadable_after_create=True)
    monkeypatch.setattr(recovery_transactions, "run_git", runner)

    with pytest.raises(ValueError, match="cannot observe control recovery evidence"):
        recovery_transactions.reconcile_control_lineage(
            _ControlLineageOwner(), source, target,
            repo=tmp_path, control_worktree=tmp_path, take_lock=False,
        )

    assert not any(call[:2] == ("reset", "--hard") for call in calls)


def test_control_lineage_initial_evidence_failure_never_creates_or_resets(
    monkeypatch, tmp_path
):
    source, target = "a" * 40, "b" * 40
    runner, calls = _control_lineage_runner({}, unreadable_initially=True)
    monkeypatch.setattr(recovery_transactions, "run_git", runner)

    with pytest.raises(ValueError, match="cannot observe control recovery evidence"):
        recovery_transactions.reconcile_control_lineage(
            _ControlLineageOwner(), source, target,
            repo=tmp_path, control_worktree=tmp_path, take_lock=False,
        )

    assert not any(call[0] == "update-ref" for call in calls)
    assert not any(call[:2] == ("reset", "--hard") for call in calls)


@pytest.mark.parametrize("invalid_evidence", ["dangling", "annotated-tag"])
def test_control_lineage_invalid_evidence_ref_never_mutates(
    tmp_path, monkeypatch, invalid_evidence
):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    source = git(working, "rev-parse", "HEAD").stdout.strip()
    evidence = f"refs/devlegate/recovery/control/{source}-{source}"
    git_dir = working / git(working, "rev-parse", "--git-dir").stdout.strip()
    if invalid_evidence == "dangling":
        evidence_path = git_dir / evidence
        evidence_path.parent.mkdir(parents=True)
        evidence_path.write_text(f"{'1':0>40}\n")
    else:
        git(working, "tag", "-a", "invalid-evidence", "-m", "invalid evidence")
        tag = git(working, "rev-parse", "refs/tags/invalid-evidence").stdout.strip()
        git(working, "update-ref", evidence, tag)
    calls = []
    real_git = recovery_transactions.run_git

    def trace(repo, *args, **kwargs):
        calls.append(args)
        return real_git(repo, *args, **kwargs)

    monkeypatch.setattr(recovery_transactions, "run_git", trace)
    with pytest.raises(ValueError, match="cannot observe control recovery evidence"):
        recovery_transactions.reconcile_control_lineage(
            _ControlLineageOwner(), source, source,
            repo=working, control_worktree=working, take_lock=False,
        )

    assert not any(call[0] == "update-ref" for call in calls)
    assert not any(call[:2] == ("reset", "--hard") for call in calls)

def test_accepted_integration_state_requires_idle_and_exact_identity():
    complete = {
        "ticket_id": "T-1",
        "checkpoint": "a" * 40,
        "control_head": "b" * 40,
    }
    with pytest.raises(DevlegateError, match="invalid accepted integration state"):
        runtime.ServiceEngine._validate_state_invariant(
            {"phase": "idle", "accepted_integration": {"ticket_id": "T-1"}}
        )
    with pytest.raises(DevlegateError, match="only valid while idle"):
        runtime.ServiceEngine._validate_state_invariant(
            {"phase": "agent_running", "accepted_integration": complete}
        )
    runtime.ServiceEngine._validate_state_invariant(
        {
            "phase": "idle",
            "accepted_integration": {
                **complete,
                "control_predecessor": "c" * 40,
            },
        }
    )

def test_product_authorization_requires_full_commit_id(tmp_path, monkeypatch):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = runtime.ServiceEngine(config)
    with pytest.raises(DevlegateError, match="full product commit ID"):
        engine.submit_reconcile_authorize_product(
            "T-1", "execution-1", "a" * 39, request_id="short-target",
        )

def test_worker_gate_clears_bound_state_and_bound_state_requires_control_head(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    head = git(working, "rev-parse", "HEAD").stdout.strip()
    control_head = git(
        next((state / "worktrees").glob("*/control")), "rev-parse", "HEAD"
    ).stdout.strip()

    with pytest.raises(DevlegateError, match="control revision identity"):
        devlegate._save_state(
            "agent_pending",
            local_head=head,
            remote_head=head,
            changed_paths="",
            selected_ticket_id="T-1",
            selected_ticket_body="work",
        )
    devlegate._save_state(
        "agent_pending",
        local_head=head,
        remote_head=head,
        changed_paths="",
        control_head=control_head,
        selected_ticket_id="T-1",
        selected_ticket_body="work",
        execution_ticket_id="T-1",
        execution_base_head=head,
        execution_control_head=control_head,
        execution_branch="devlegate/work/T-1",
        execution_path=str(devlegate.execution_worktree_root / "work" / "T-1"),
        execution_id="attempt-1",
        execution_remote_head=None,
        worker_identity=None,
    )
    assert devlegate._state["control_head"] == control_head

def test_restarted_owner_refuses_pending_state_without_ownership_marker(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    workspace = fixture_workspace(devlegate, base, "unmarked-pending")
    _persist_pending_execution(
        devlegate, state, workspace, base, "unmarked-pending"
    )
    payload = state_payload(state)
    payload.pop("worker_identity")
    devlegate._runtime_store.replace(payload)
    before = state_payload(state)
    assert "worker_identity" not in before

    def forbidden_fetch(*_args, **_kwargs):
        raise AssertionError("fetch reached")

    def forbidden_save(*_args, **_kwargs):
        raise AssertionError("state written")

    from devlegate.worker_supervisor import WorkerSupervisor

    monkeypatch.setattr(runtime_module, "fetch_ref", forbidden_fetch)
    monkeypatch.setattr(runtime_module.ServiceEngine, "_save_state", forbidden_save)
    monkeypatch.setattr(
        WorkerSupervisor,
        "run",
        lambda *_args, **_kwargs: pytest.fail("worker launched"),
    )

    with pytest.raises(
        DevlegateError,
        match="agent_pending state requires persisted worker ownership marker",
    ):
        Devlegate(config)
    assert state_payload(state) == before

def test_once_worker_completes_one_lifecycle_attempt(tmp_path):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0

    result = invoke(working, "--once", config=config)

    assert result.returncode == 1
    payload = state_payload(state)
    assert payload["phase"] == "idle"
    assert "selected_ticket_id" not in payload
    assert payload["handled_control_head"]
    assert "execution failed" in result.stdout
    control = next((state / "worktrees").glob("*/control"))
    assert list((control / "executions/T-1").glob("*.json"))

@pytest.mark.parametrize("amend_ticket", [False, True])
@pytest.mark.parametrize("successful", [False, True])
def test_lifecycle_reconciles_compatible_control_descendant_without_worker(
    tmp_path, monkeypatch, amend_ticket, successful
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(_workspace, _prompt, **_kwargs):
        if successful:
            (_workspace.path / "checkpoint.txt").write_text("completed evidence\n")
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "done", (), ()), None
            )
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(
        devlegate,
        "_apply_execution_lifecycle",
        lambda _report: (_ for _ in ()).throw(
            DevlegateError("simulated lifecycle interruption")
        ),
    )
    with pytest.raises(DevlegateError, match="simulated lifecycle interruption"):
        run_test_iteration(devlegate)
    payload = state_payload(state)
    original_control = payload["execution_control_head"]

    architect = tmp_path / "architect"
    git(tmp_path, "clone", tmp_path / "remote.git", architect)
    git(architect, "config", "user.email", "test@example.com")
    git(architect, "config", "user.name", "Test User")
    git(architect, "switch", "-c", "architect-control", "origin/devlegate/control")
    (architect / "kanban/todo/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Future"\n---\nfuture\n'
    )
    if amend_ticket:
        ticket = architect / "kanban/todo/T-1.md"
        ticket.write_text(ticket.read_text() + "\nAmended requirements.\n")
    git(architect, "add", "-A")
    git(architect, "commit", "-m", "add future ticket")
    descendant = git(architect, "rev-parse", "HEAD").stdout.strip()
    git(architect, "push", "origin", "HEAD:refs/heads/devlegate/control")
    control = next((state / "worktrees").glob("*/control"))

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("lifecycle recovery launched a worker"),
    )
    assert run_test_iteration(recovered) == (0 if successful else 1)
    assert recovered._state["phase"] == "idle"
    ticket_path = control / f"kanban/{'review' if successful else 'todo'}/T-1.md"
    assert ticket_path.is_file()
    if amend_ticket:
        assert "Amended requirements." in ticket_path.read_text()
    assert (control / "kanban/todo/T-2.md").is_file()
    lifecycle = git(control, "rev-parse", "HEAD").stdout.strip()
    assert git(control, "rev-parse", f"{lifecycle}^").stdout.strip() == descendant
    report_path = next((control / "executions/T-1").glob("*.json"))
    report = json.loads(report_path.read_text())
    assert report["control_head"] == original_control

def test_lifecycle_recovery_replays_after_fast_forwarded_validation_failure(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    monkeypatch.setattr(
        devlegate,
        "_apply_execution_lifecycle",
        lambda _report: (_ for _ in ()).throw(
            DevlegateError("simulated lifecycle interruption")
        ),
    )
    with pytest.raises(DevlegateError, match="simulated lifecycle interruption"):
        run_test_iteration(devlegate)
    original_control = devlegate._state["execution_control_head"]

    architect = tmp_path / "architect"
    git(tmp_path, "clone", tmp_path / "remote.git", architect)
    git(architect, "config", "user.email", "test@example.com")
    git(architect, "config", "user.name", "Test User")
    git(architect, "switch", "-c", "architect-control", "origin/devlegate/control")
    (architect / "kanban/todo/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Future"\n---\nfuture\n'
    )
    git(architect, "add", "-A")
    git(architect, "commit", "-m", "add future ticket")
    descendant = git(architect, "rev-parse", "HEAD").stdout.strip()
    git(architect, "push", "origin", "HEAD:refs/heads/devlegate/control")

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered,
        "_apply_lifecycle_once",
        lambda _report, **_kwargs: (_ for _ in ()).throw(
            WorkflowBlockedError("simulated validation failure")
        ),
    )
    with pytest.raises(WorkflowBlockedError, match="simulated validation failure"):
        run_test_iteration(recovered)
    control = next((state / "worktrees").glob("*/control"))
    assert git(control, "rev-parse", "HEAD").stdout.strip() == descendant

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("lifecycle recovery launched a worker"),
    )
    assert run_test_iteration(recovered) == 1
    assert recovered._state["phase"] == "idle"
    lifecycle = git(control, "rev-parse", "HEAD").stdout.strip()
    assert git(control, "rev-parse", f"{lifecycle}^").stdout.strip() == descendant
    report_path = next((control / "executions/T-1").glob("*.json"))
    assert json.loads(report_path.read_text())["control_head"] == original_control

def test_legacy_lifecycle_commit_replays_on_control_descendant_without_worker(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    monkeypatch.setattr(
        devlegate,
        "_apply_execution_lifecycle",
        lambda _report: (_ for _ in ()).throw(
            DevlegateError("simulated lifecycle interruption")
        ),
    )
    with pytest.raises(DevlegateError, match="simulated lifecycle interruption"):
        run_test_iteration(devlegate)
    pending = devlegate._state["pending_execution_report"]
    report = ExecutionReport.from_dict(pending)
    original_apply = Devlegate._apply_lifecycle_once
    original_apply(devlegate, report)
    legacy_state = dict(devlegate._state)
    legacy_state.pop("pending_execution_report")
    devlegate._runtime_store.replace(legacy_state)

    architect = tmp_path / "architect"
    git(tmp_path, "clone", tmp_path / "remote.git", architect)
    git(architect, "config", "user.email", "test@example.com")
    git(architect, "config", "user.name", "Test User")
    git(architect, "switch", "-c", "architect-control", "origin/devlegate/control")
    (architect / "kanban/todo/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Future"\n---\nfuture\n'
    )
    git(architect, "add", "-A")
    git(architect, "commit", "-m", "add future ticket")
    git(architect, "push", "origin", "HEAD:refs/heads/devlegate/control")

    control = next((state / "worktrees").glob("*/control"))
    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("legacy lifecycle recovery launched a worker"),
    )
    assert run_test_iteration(recovered) == 1
    assert recovered._state["phase"] == "idle"
    assert (control / "kanban/todo/T-1.md").is_file()
    assert (control / "kanban/todo/T-2.md").is_file()
    assert ExecutionReportStore(control).read("T-1", report.execution_id) == report

def test_execution_start_head_is_persisted_before_worker(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base_head = git(working, "rev-parse", "HEAD").stdout.strip()

    def worker(workspace, _prompt, **_kwargs):
        assert workspace.head == base_head
        assert devlegate._state["execution_base_head"] == base_head
        assert devlegate._state["execution_start_head"] == base_head
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    assert state_payload(state)["phase"] == "idle"

def test_checkpoint_rejects_worker_created_history_and_preserves_it(tmp_path):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    control = next((state / "worktrees").glob("*/control"))
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    (workspace.path / "worker-commit.txt").write_text("worker history\n")
    git(workspace.path, "add", "worker-commit.txt")
    git(workspace.path, "commit", "-m", "worker-owned commit")
    worker_head = git(workspace.path, "rev-parse", "HEAD").stdout.strip()

    with pytest.raises(ExecutionWorkspaceError, match="history changed"):
        manager.checkpoint(workspace, "attempt-1")

    assert git(workspace.path, "rev-parse", "HEAD").stdout.strip() == worker_head
    assert (workspace.path / "worker-commit.txt").read_text() == "worker history\n"
    assert (
        "Devlegate checkpoint"
        not in git(workspace.path, "log", "-1", "--pretty=%s").stdout
    )
    assert not (control / "executions").exists()

def test_worker_created_commit_cannot_reach_lifecycle_or_publication(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "worker-commit.txt").write_text("worker history\n")
        git(workspace.path, "add", "worker-commit.txt")
        git(workspace.path, "commit", "-m", "worker-owned commit")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="post-worker execution integrity failed"):
        run_test_iteration(devlegate)

    execution = next((state / "worktrees").glob("*/work/T-1"))
    control = next((state / "worktrees").glob("*/control"))
    assert git(execution, "log", "-1", "--pretty=%s").stdout.strip() == (
        "worker-owned commit"
    )
    assert not (control / "kanban/review/T-1.md").exists()
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))
    assert not git(
        control, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.strip()

def test_same_base_publication_race_stays_unresolved(tmp_path, monkeypatch):
    devlegate, working, state = _pending_resume_fixture(tmp_path, monkeypatch)
    reconciliation = devlegate._state["reconciliation"]
    branch = reconciliation["execution_branch"]
    external = reconciliation["original_base"]
    control = next((state / "worktrees").glob("*/control"))
    original_git = runtime._git
    raced = False

    def racing_git(repo, *args, check=True):
        nonlocal raced
        if (
            not raced
            and args[:1] == ("push",)
            and any(f"refs/heads/{branch}" in arg for arg in args)
        ):
            raced = True
            git(
                working,
                "push",
                "origin",
                f"{external}:refs/heads/{branch}",
            )
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime, "_git", racing_git)
    with pytest.raises(DevlegateError, match="remote changed during publication"):
        run_test_iteration(devlegate)
    assert raced
    assert devlegate._state["reconciliation"]["status"] == "resolving"
    assert not (control / "kanban/review/T-1.md").exists()
    assert (
        git(
            working, "ls-remote", "origin", f"refs/heads/{branch}"
        ).stdout.split()[0]
        == external
    )

def test_completed_worker_is_checkpointed_published_and_submitted_to_review(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = 0

    def worker(workspace, _prompt, **_kwargs):
        nonlocal calls
        calls += 1
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0
    assert calls == 1
    control = next((state / "worktrees").glob("*/control"))
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (execution / "implementation.txt").read_text() == "worker change\n"
    assert git(execution, "log", "-1", "--pretty=%s").stdout.strip() == (
        "T-1: Control ticket"
    )
    message = git(execution, "log", "-1", "--format=%B").stdout
    assert "Worker result:\nimplemented" in message
    assert "Devlegate-Execution:" in message
    remote_control = git(
        control, "ls-remote", "origin", "refs/heads/devlegate/control"
    ).stdout.split()[0]
    assert remote_control == git(control, "rev-parse", "HEAD").stdout.strip()
    control_message = git(control, "log", "-1", "--format=%B").stdout
    assert git(control, "log", "-1", "--pretty=%s").stdout.strip() == (
        "T-1: Control ticket (completed)"
    )
    assert "Worker result:\nimplemented" in control_message
    assert "Devlegate-Execution:" in control_message
    assert not (control / "kanban/todo/T-1.md").exists()
    assert (control / "kanban/review/T-1.md").is_file()
    reports = list((control / "executions/T-1").glob("*.json"))
    assert len(reports) == 1
    assert json.loads(reports[0].read_text())["conclusion"] == "completed"
    assert (
        git(working, "rev-parse", "HEAD").stdout.strip()
        == git(working, "rev-parse", "origin/main").stdout.strip()
    )
    assert not (working / "implementation.txt").exists()

def test_checkpointing_recovery_recreates_missing_checkpoint_without_worker(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    from devlegate.resource_binding import ResourceBinding

    original_begin = ResourceBinding.begin_operation
    failed = False

    def fail_once(binding, operation, details):
        nonlocal failed
        if operation == "checkpoint" and not failed:
            failed = True
            raise ExecutionWorkspaceError("simulated checkpoint crash")
        return original_begin(binding, operation, details)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    # Before the independent WAL there is no uncertain Git effect to replay.
    monkeypatch.setattr(ResourceBinding, "begin_operation", fail_once)
    with pytest.raises(DevlegateError, match="checkpoint failed"):
        run_test_iteration(devlegate)
    assert devlegate._state["execution_stage"] == "checkpointing"
    assert devlegate._state["pending_execution_report"]["workspace_head"] is None

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("checkpoint recovery reran worker"),
    )
    assert run_test_iteration(recovered) == 0
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/review/T-1.md").is_file()
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (execution / "partial.txt").read_text() == "preserve\n"

@pytest.mark.parametrize("retirement", ["missing", "contradictory"])
def test_checkpoint_refuses_unproven_worker_retirement_without_effects(
    tmp_path, monkeypatch, retirement
):
    from devlegate.resource_binding import ResourceBinding

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    original_record = ResourceBinding.record_worker_retirement

    def record(binding):
        if retirement == "missing":
            trace.clear()
            return
        original_record(binding)
        path = next(binding.directory.glob("worker-retired.*.json"))
        payload = json.loads(path.read_text())
        payload["worker"]["extra"] = "tampered-retirement"
        path.write_text(json.dumps(payload, indent=2) + "\n")
        trace.clear()

    monkeypatch.setattr(ResourceBinding, "record_worker_retirement", record)
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="worker (group )?retirement"):
        run_test_iteration(devlegate)
    assert not any(
        args[0] in {"add", "commit", "fetch", "push", "update-ref"}
        for args in trace
    )
    generation = state_payload(state)["execution_resource_binding"]["generation"]
    evidence = next((state / "worktrees").glob(f"*/bindings/{generation}"))
    assert not (evidence / "checkpoint-intent.json").exists()
    assert not (evidence / "checkpoint-receipt.json").exists()
    execution = next((state / "worktrees").glob("*/work/T-1"))
    control = next((state / "worktrees").glob("*/control"))
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == base
    assert not git(
        execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.strip()
    assert "T-1: Control ticket" not in git(
        execution, "log", "--all", "--format=%s"
    ).stdout
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))


def test_checkpoint_refuses_report_identity_drift_without_effects(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    original_save = devlegate._save_state
    tampered = False

    def save(phase, **fields):
        nonlocal tampered
        original_save(phase, **fields)
        if not tampered and fields.get("execution_stage") == "checkpointing":
            tampered = True
            report = dict(devlegate._state["pending_execution_report"])
            report["control_head"] = "0" * 40
            original_save(phase, pending_execution_report=report)
            trace.clear()

    monkeypatch.setattr(devlegate, "_save_state", save)
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="durable execution binding"):
        run_test_iteration(devlegate)
    assert tampered
    assert not any(
        args[0] in {"add", "commit", "fetch", "push", "update-ref"}
        for args in trace
    )
    generation = state_payload(state)["execution_resource_binding"]["generation"]
    evidence = next((state / "worktrees").glob(f"*/bindings/{generation}"))
    assert not (evidence / "checkpoint-intent.json").exists()
    assert not (evidence / "checkpoint-receipt.json").exists()
    execution = next((state / "worktrees").glob("*/work/T-1"))
    control = next((state / "worktrees").glob("*/control"))
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == git(
        working, "rev-parse", "HEAD"
    ).stdout.strip()
    assert not git(
        execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.strip()
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))


def test_checkpoint_replay_refuses_tampered_retirement_before_effect(
    tmp_path, monkeypatch
):
    from devlegate.resource_binding import ResourceBinding

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    original_begin = ResourceBinding.begin_operation
    failed = False

    def fail_once(binding, operation, details):
        nonlocal failed
        if operation == "checkpoint" and not failed:
            failed = True
            raise ExecutionWorkspaceError("simulated checkpoint crash")
        return original_begin(binding, operation, details)

    monkeypatch.setattr(ResourceBinding, "begin_operation", fail_once)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="checkpoint failed"):
        run_test_iteration(devlegate)
    generation = state_payload(state)["execution_resource_binding"]["generation"]
    retirement = next(
        (state / "worktrees").glob(f"*/bindings/{generation}/worker-retired.*.json")
    )
    retirement.unlink()
    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("checkpoint recovery reran worker"),
    )
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)
    with pytest.raises(DevlegateError, match="worker group retirement is unproven"):
        run_test_iteration(recovered)
    assert not any(
        args[0] in {"add", "commit", "fetch", "push", "update-ref"}
        for args in trace
    )
    evidence = retirement.parent
    assert not (evidence / "checkpoint-intent.json").exists()
    assert not (evidence / "checkpoint-receipt.json").exists()
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (execution / "partial.txt").read_text() == "preserve\n"
    assert not git(
        execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.strip()
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))


def test_checkpoint_replay_refuses_contradictory_start_pin_before_effect(
    tmp_path, monkeypatch
):
    from devlegate.resource_binding import ResourceBinding

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    original_begin = ResourceBinding.begin_operation
    failed = False

    def fail_once(binding, operation, details):
        nonlocal failed
        if operation == "checkpoint" and not failed:
            failed = True
            raise ExecutionWorkspaceError("simulated checkpoint crash")
        return original_begin(binding, operation, details)

    monkeypatch.setattr(ResourceBinding, "begin_operation", fail_once)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="checkpoint failed"):
        run_test_iteration(devlegate)
    assert failed

    generation = state_payload(state)["execution_resource_binding"]["generation"]
    evidence = next((state / "worktrees").glob(f"*/bindings/{generation}"))
    retirement = next(evidence.glob("worker-retired.*.json"))
    for path in (evidence / "worker-intent.json", evidence / "worker-receipt.json"):
        payload = json.loads(path.read_text())
        payload["start"] = "1" * 40
        path.write_text(json.dumps(payload, indent=2) + "\n")
    payload = json.loads(retirement.read_text())
    payload["worker"]["start"] = "1" * 40
    retirement.write_text(json.dumps(payload, indent=2) + "\n")

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args, **_kwargs: pytest.fail("checkpoint recovery reran worker"),
    )
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)
    with pytest.raises(DevlegateError, match="execution start HEAD differs"):
        run_test_iteration(recovered)
    assert not any(
        args[0] in {"add", "commit", "fetch", "push", "update-ref"} for args in trace
    )
    assert not (evidence / "checkpoint-intent.json").exists()
    assert not (evidence / "checkpoint-receipt.json").exists()
    assert not list(evidence.glob("pins/**"))
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (execution / "partial.txt").read_text() == "preserve\n"
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == git(
        working, "rev-parse", "HEAD"
    ).stdout.strip()
    assert not git(
        execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.strip()
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))


def test_checkpoint_refuses_contradictory_start_before_checkpoint_intent(
    tmp_path, monkeypatch
):
    from devlegate.resource_binding import ResourceBinding

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    original_begin = ResourceBinding.begin_operation
    original_finish = ResourceBinding.finish_operation

    def wrong_start(binding, operation, details):
        if operation == "worker":
            details = {**details, "start": "1" * 40}
        return original_begin(binding, operation, details)

    def wrong_finish(binding, operation, details):
        if operation == "worker":
            details = {**details, "start": "1" * 40}
        return original_finish(binding, operation, details)

    monkeypatch.setattr(ResourceBinding, "begin_operation", wrong_start)
    monkeypatch.setattr(ResourceBinding, "finish_operation", wrong_finish)
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "change.txt").write_text("worker change\n")
        trace.clear()
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="execution start HEAD differs"):
        run_test_iteration(devlegate)
    effects = {"add", "commit", "fetch", "push", "update-ref"}
    assert not any(args[0] in effects for args in trace), [
        args for args in trace if args[0] in effects
    ]
    generation = state_payload(state)["execution_resource_binding"]["generation"]
    evidence = next((state / "worktrees").glob(f"*/bindings/{generation}"))
    assert not (evidence / "checkpoint-intent.json").exists()
    assert not (evidence / "checkpoint-receipt.json").exists()
    assert not list(evidence.glob("pins/**"))
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (execution / "change.txt").read_text() == "worker change\n"
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == git(
        working, "rev-parse", "HEAD"
    ).stdout.strip()
    assert not git(
        execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.strip()
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))


@pytest.mark.parametrize("dirty_after_checkpoint", [False, True])
def test_checkpointing_recovery_recognizes_existing_exact_checkpoint(
    tmp_path, monkeypatch, dirty_after_checkpoint
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    original_save = devlegate._save_state
    crashed = False

    def crash_before_post(phase, **fields):
        nonlocal crashed
        if (
            phase == "agent_running"
            and fields.get("execution_stage") == "post-checkpoint"
        ):
            crashed = True
            raise RuntimeError("simulated state crash")
        original_save(phase, **fields)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(devlegate, "_save_state", crash_before_post)
    with pytest.raises(RuntimeError, match="simulated state crash"):
        run_test_iteration(devlegate)
    assert crashed
    execution = next((state / "worktrees").glob("*/work/T-1"))
    checkpoint_head = git(execution, "rev-parse", "HEAD").stdout.strip()
    checkpoint_count = git(
        execution, "log", "--all", "--format=%s"
    ).stdout.splitlines().count("T-1: Control ticket")
    assert checkpoint_count == 1

    if dirty_after_checkpoint:
        (execution / "late-change.txt").write_text("must remain\n")
        recovered = Devlegate(config)
        monkeypatch.setattr(
            recovered._workers,
            "run",
            lambda *_args: pytest.fail("dirty checkpoint recovery reran worker"),
        )
        with pytest.raises(DevlegateError, match="ambiguous checkpoint history"):
            run_test_iteration(recovered)
        assert (execution / "late-change.txt").read_text() == "must remain\n"
        assert not git(
            execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
        ).stdout.strip()
        return

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("checkpoint recovery reran worker"),
    )
    assert run_test_iteration(recovered) == 0
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == checkpoint_head
    assert git(
        execution, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout.split()[0] == checkpoint_head
    assert git(execution, "log", "--all", "--format=%s").stdout.splitlines().count(
        "T-1: Control ticket"
    ) == 1

def test_publishing_recovery_pushes_checkpoint_without_worker(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(
        devlegate,
        "_publish_execution_branch",
        lambda *_args: (_ for _ in ()).throw(
            DevlegateError("simulated publication crash")
        ),
    )
    with pytest.raises(DevlegateError, match="publication failed"):
        run_test_iteration(devlegate)
    assert devlegate._state["execution_stage"] == "publishing"

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("publication recovery reran worker"),
    )
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)
    trace_path = tmp_path / "recovery-trace.jsonl"
    monkeypatch.setenv("GIT_TRACE2_EVENT", str(trace_path))
    assert run_test_iteration(recovered) == 0
    events = [json.loads(line) for line in trace_path.read_text().splitlines()]
    starts = [
        e for e in events if e.get("event") == "start" and "/" not in e["sid"]
    ]
    assert [tuple(e["argv"][3:]) for e in starts] == trace
    counts = Counter(args[0] for args in trace)
    assert len(trace) >= 97
    assert {
        name: counts[name] for name in ("fetch", "ls-remote", "push", "add", "commit")
    } == {
            "fetch": 4, "ls-remote": 7, "push": 2, "add": 1, "commit": 1,

    }
    assert any(
        e.get("event") == "child_start"
        and "receive-pack" in " ".join(e.get("argv", []))
        for e in events
    )
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/review/T-1.md").is_file()
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (
        git(
            execution,
            "ls-remote",
            "origin",
            "refs/heads/devlegate/work/T-1",
        ).stdout.split()[0]
        == git(execution, "rev-parse", "HEAD").stdout.strip()
    )

@pytest.mark.parametrize("start", ["missing", "empty", "malformed", "contradictory"])
def test_pending_publication_refuses_invalid_start_before_effect(
    tmp_path, monkeypatch, start
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    binding, workspace = prepare_bound_publication(engine)
    (workspace.path / "change.txt").write_text("worker\n")
    git(workspace.path, "add", "change.txt")
    checkpoint = bind_checkpoint(engine, binding, workspace).after_head
    marker, pin = prepare_pending_publication(engine, binding, workspace, checkpoint)
    evidence = {
        path.relative_to(binding.directory).as_posix(): path.read_bytes()
        for path in binding.directory.rglob("*") if path.is_file()
    }
    if start == "missing":
        engine._state.pop("execution_start_head")
    else:
        engine._state["execution_start_head"] = {
            "empty": "", "malformed": "not-a-head",
            "contradictory": "1" * 40,
        }[start]
    trace = []
    original_git = runtime_module._git

    def traced(repo, *args, check=True):
        trace.append(tuple(args))
        return original_git(repo, *args, check=check)

    monkeypatch.setattr(runtime_module, "_git", traced)
    monkeypatch.setattr(
        engine._workers, "run", lambda *_a, **_k: pytest.fail("worker replayed")
    )
    with pytest.raises(DevlegateError, match="start HEAD|checkpoint receipt"):
        run_test_iteration(engine)

    assert not any(
        args[0] in {"fetch", "push", "update-ref", "add", "commit"} for args in trace
    )
    assert evidence == {
        path.relative_to(binding.directory).as_posix(): path.read_bytes()
        for path in binding.directory.rglob("*") if path.is_file()
    }
    assert resolve_commit(engine.repo, marker) == checkpoint
    assert pin.is_dir()
    assert not git(working, "ls-remote", "origin", marker).stdout.strip()
    control = next((state / "worktrees").glob("*/control"))
    assert not (control / "kanban/review/T-1.md").exists()
    assert not list((control / "executions").glob("T-1/*.json"))


def test_service_recovers_publication_failure_without_rerunning_worker(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    devlegate.poll_interval = "1"
    worker_calls = 0
    publication_calls = 0
    first_publication = threading.Event()
    second_publication = threading.Event()

    def worker(workspace, _prompt, **_kwargs):
        nonlocal worker_calls
        worker_calls += 1
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    original_publish = devlegate._publish_execution_branch

    def publish(*args):
        nonlocal publication_calls
        publication_calls += 1
        if publication_calls == 1:
            first_publication.set()
            raise DevlegateError("simulated publication outage")
        if publication_calls == 2:
            second_publication.set()
        return original_publish(*args)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(devlegate, "_publish_execution_branch", publish)
    stop_event = threading.Event()
    thread = threading.Thread(target=lambda: devlegate.serve(stop_event), daemon=True)
    thread.start()

    assert first_publication.wait(10)
    devlegate.wake()
    assert second_publication.wait(10)
    stop_event.set()
    devlegate.wake()
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert worker_calls == 1
    assert publication_calls == 2
    assert devlegate._state["phase"] == "idle"
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/review/T-1.md").is_file()

@pytest.mark.parametrize("interruption", [None, "process_loss", "operator_abort"])
def test_checkpoint_recovery_preserves_source_before_reconciliation(
    tmp_path, monkeypatch, interruption
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        if interruption:
            return WorkerRunResult(-2, None, None, None, interruption)
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    from devlegate.resource_binding import ResourceBinding

    original_begin = ResourceBinding.begin_operation

    def crash_before_intent(binding, operation, details):
        if operation == "checkpoint":
            raise ExecutionWorkspaceError("simulated checkpoint crash")
        return original_begin(binding, operation, details)

    monkeypatch.setattr(
        ResourceBinding, "begin_operation", crash_before_intent,
    )
    monkeypatch.setattr(devlegate._workers, "run", worker)
    with pytest.raises(DevlegateError, match="checkpoint failed"):
        run_test_iteration(devlegate)
    monkeypatch.setattr(ResourceBinding, "begin_operation", original_begin)
    interrupted = state_payload(state)
    assert interrupted["execution_stage"] == "checkpointing"
    assert interrupted.get("execution_interruption_kind") == interruption
    source_report = interrupted["pending_execution_report"]
    base = source_report["code_base_head"]

    publisher = tmp_path / "publisher"
    git(tmp_path, "clone", "-b", "main", tmp_path / "remote.git", publisher)
    git(publisher, "config", "user.email", "test@example.com")
    git(publisher, "config", "user.name", "Test User")
    (publisher / "product-change.txt").write_text("advanced\n")
    git(publisher, "add", "product-change.txt")
    git(publisher, "commit", "-m", "advance product")
    git(publisher, "push", "origin", "HEAD:main")
    target = git(publisher, "rev-parse", "HEAD").stdout.strip()

    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == base
    remote_refs = git(working, "ls-remote", "--refs", "origin").stdout
    recovered = Devlegate(config)
    saves = _capture_reconciliation_save(recovered, monkeypatch)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args, **_kwargs: pytest.fail("stale recovery launched worker"),
    )
    with pytest.raises(WorkflowBlockedError, match="reconciliation required"):
        run_test_iteration(recovered)
    pending = state_payload(state)["reconciliation"]
    assert saves == [pending]
    assert pending["interruption_kind"] == interruption
    assert pending["original_base"] == base
    assert pending["observed_product"] == target
    checkpoint = pending["worker_checkpoint"]
    assert pending["execution_report"] == dict(source_report, workspace_head=checkpoint)
    assert git(execution, "rev-list", "--parents", "-1", "HEAD").stdout.split() == [
        checkpoint, base,
    ]
    assert (
        git(execution, "diff", "--name-only", base, checkpoint).stdout
        == "partial.txt\n"
    )
    assert git(execution, "show", f"{checkpoint}:partial.txt").stdout == "preserve\n"
    assert not git(execution, "status", "--porcelain").stdout
    assert git(working, "rev-parse", "HEAD").stdout.strip() == base
    control = recovered.control_worktree
    assert git(control, "rev-parse", "HEAD").stdout.strip() == pending["control_head"]
    assert git(working, "ls-remote", "--refs", "origin").stdout == remote_refs
    assert not (control / "kanban/review/T-1.md").exists()
    assert not list((control / "executions/T-1").glob("*.json"))

    restarted = Devlegate(config)
    launches = []

    def revalidate(workspace, prompt, *, revisions, **_kwargs):
        launches.append(restarted._state["execution_id"])
        assert workspace.base_head == target
        assert revisions.namespace.resolve("HEAD").identity == checkpoint
        assert "Continue the existing implementation" in prompt
        assert (workspace.path / "partial.txt").read_text() == "preserve\n"
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "validated", (), ()), None,
        )

    monkeypatch.setattr(restarted._workers, "run", revalidate)
    if interruption == "operator_abort":
        for _ in range(2):
            with pytest.raises(DevlegateError, match="run devlegate retry T-1"):
                run_test_iteration(restarted)
        assert state_payload(state)["reconciliation"] == pending
        assert restarted._state.get("transfer_progress") is None
        assert launches == []
        assert git(working, "ls-remote", "--refs", "origin").stdout == remote_refs
        assert not (control / "kanban/review/T-1.md").exists()
        command = runtime.OperatorCommand("retry-id", "retry", "fingerprint", "T-1")
        with restarted._lock():
            restarted._admit_operator_command(command)
            assert restarted._dispatch_operator_command(command, None) == 0
        assert command.admission_result == {"accepted": True, "ticket_id": "T-1"}
        assert launches == []
        restarted = Devlegate(config)
        monkeypatch.setattr(restarted._workers, "run", revalidate)
    assert run_test_iteration(restarted) == 0
    resolved = state_payload(state)["reconciliation"]
    assert resolved["status"] == "resolved"
    assert resolved["execution_report"] == pending["execution_report"]
    fresh_id = resolved["resumed_execution_id"]
    assert fresh_id != pending["execution_id"]
    assert launches == []
    assert not (control / "kanban/review/T-1.md").exists()
    assert run_test_iteration(restarted) == 0
    assert launches == [fresh_id]
    assert (control / "kanban/review/T-1.md").is_file()
    reports = list((control / "executions/T-1").glob("*.json"))
    assert [json.loads(path.read_text())["execution_id"] for path in reports] == [
        fresh_id,
    ]
    assert (
        git(working, "rev-parse", pending["evidence_ref"]).stdout.strip() == checkpoint
    )

def test_post_publication_recovery_replays_lifecycle_without_worker(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "partial.txt").write_text("preserve\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    original_save = devlegate._save_state
    crashed = False

    def crash_after_publication(phase, **fields):
        nonlocal crashed
        if (
            phase == "agent_running"
            and fields.get("execution_stage") == "post-publication"
        ):
            crashed = True
            raise RuntimeError("simulated state crash")
        original_save(phase, **fields)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(devlegate, "_save_state", crash_after_publication)
    with pytest.raises(RuntimeError, match="simulated state crash"):
        run_test_iteration(devlegate)
    assert crashed
    assert devlegate._state["execution_stage"] == "publishing"

    recovered = Devlegate(config)
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda *_args: pytest.fail("post-publication recovery reran worker"),
    )
    assert run_test_iteration(recovered) == 0
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/review/T-1.md").is_file()

def test_failed_execution_is_suppressed_until_explicit_retry(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = 0

    def worker(workspace, _prompt, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            (workspace.path / "retry.txt").write_text("retried\n")
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "done", (), ()), None
            )
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    assert run_test_iteration(devlegate) == 0
    assert calls == 1
    assert devlegate.retry("T-1") == 0
    assert calls == 2

    control = next((state / "worktrees").glob("*/control"))
    reports = list((control / "executions/T-1").glob("*.json"))
    assert len(reports) == 2
    assert (control / "kanban/review/T-1.md").exists()
    assert not (control / "kanban/todo/T-1.md").exists()

def test_explorer_retry_observes_durable_disconnected_checkpoint(tmp_path, monkeypatch):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    owner = Devlegate(config)

    def disconnect(workspace, _prompt, *, revisions, **_kwargs):
        assert revisions.namespace.inventory()["checkpoint_count"] == 0
        assert revisions.explorer.changes("BASE", "HEAD")["records"] == []
        (workspace.path / "retained.txt").write_text("retained after disconnect\n")
        return WorkerRunResult(1, "disconnected", None, None)

    monkeypatch.setattr(owner._workers, "run", disconnect)
    assert run_test_iteration(owner) == 1
    restarted = Devlegate(config)

    def retry(workspace, _prompt, *, revisions, **_kwargs):
        assert revisions.namespace.inventory()["checkpoint_count"] == 1
        assert revisions.explorer.changes("HEAD", "WORKTREE")["records"] == []
        parent = revisions.explorer.diff("BASE", "HEAD", "retained.txt")
        assert "+retained after disconnect\n" in parent["lines"]
        assert (workspace.path / "retained.txt").is_file()
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(restarted._workers, "run", retry)
    assert restarted.retry("T-1") == 0


def test_post_worker_integrity_failure_is_persisted_without_checkpoint(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    control = next((state / "worktrees").glob("*/control"))

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "useful-change.txt").write_text("keep this\n")
        monkeypatch.setattr(
            ExecutionWorkspaceManager, "verify_submodules",
            lambda _manager, _workspace: (_ for _ in ()).throw(
                ExecutionWorkspaceError("submodule T is dirty")
            ),
        )
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)

    with pytest.raises(DevlegateError, match="post-worker execution integrity failed"):
        run_test_iteration(devlegate)

    assert devlegate._state["phase"] == "idle"
    failure = devlegate._collect_status_attempt(
        allow_workflow_blocked=True
    ).failed_executions[0]
    assert failure.ticket_id == "T-1"
    assert failure.retryable
    assert "post-worker dependency integrity failure" in failure.reason
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (execution / "useful-change.txt").read_text() == "keep this\n"
    assert not (control / "kanban/review/T-1.md").exists()
    assert list((control / "executions/T-1").glob("*.json")) == []
    assert git(execution, "log", "--oneline").stdout.count("Devlegate checkpoint") == 0

@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process identity")
def test_check_does_not_treat_orphan_worker_as_runtime_owner(
    tmp_path, monkeypatch, capsys
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_agent_running(devlegate, state)
    helper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    try:
        identity = _capture_worker_identity(helper, devlegate._state["execution_id"])
        devlegate._save_state(
            "agent_running",
            execution_stage="worker-running",
            worker_identity=identity.as_dict(),
        )
        assert devlegate.check() == 1
        output = capsys.readouterr().out
        assert "mutation-owner reconciliation is required" in output
        assert "\nReady." not in output
        assert workspace.path.is_dir()
    finally:
        helper.kill()
        helper.wait(timeout=10)

def _capture_reconciliation_save(engine, monkeypatch):
    saves = []
    save = engine._save_state

    def checked(phase, **values):
        reconciliation = values.get("reconciliation")
        if (
            not saves
            and isinstance(reconciliation, dict)
            and reconciliation.get("status") == "pending"
        ):
            report = reconciliation["execution_report"]
            assert (
                git(engine.repo, "rev-parse", reconciliation["evidence_ref"])
                .stdout.strip()
                == report["workspace_head"]
            )
            assert reconciliation == {
                "status": "pending",
                "reason": reconciliation["product_observation"],
                "resolution": None,
                "ticket_id": report["ticket_id"],
                "execution_id": report["execution_id"],
                "original_base": report["code_base_head"],
                "observed_product": (
                    reconciliation["product_local_head"]
                    if reconciliation["product_local_head"] != report["code_base_head"]
                    else reconciliation["product_remote_head"]
                ),
                "worker_checkpoint": report["workspace_head"],
                "execution_remote_head": engine._state["execution_remote_head"],
                "product_remote_head": reconciliation["product_remote_head"],
                "control_head": engine._state["execution_control_head"],
                "execution_branch": report["execution_branch"],
                "execution_path": report["execution_path"],
                "evidence_ref": engine._reconciliation_evidence_ref(
                    report["ticket_id"], report["execution_id"]
                ),
                "product_branch": "main",
                "product_local_head": reconciliation["product_local_head"],
                "product_dirty": reconciliation["product_dirty"],
                "product_observation": reconciliation["product_observation"],
                "product_target_eligible": reconciliation["product_target_eligible"],
                "execution_report": report,
                "interruption_kind": engine._state.get("execution_interruption_kind"),
            }
            assert phase == "idle"
            assert (
                values["handled_remote_head"] == reconciliation["product_remote_head"]
            )
            assert values["handled_control_head"] == engine._state["control_head"]
            saves.append(reconciliation)
        return save(phase, **values)

    monkeypatch.setattr(engine, "_save_state", checked)
    return saves


@pytest.mark.parametrize("failure", ["conflict", "unreadable"])
@pytest.mark.parametrize("recovery", [False, True])
def test_reconciliation_fails_closed_on_bad_evidence(
    tmp_path, monkeypatch, failure, recovery
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    original_git = runtime._git

    def worker(workspace, *_args, **_kwargs):
        (workspace.path / "worker-progress.txt").write_text("worker work\n")
        evidence = engine._reconciliation_evidence_ref(
            "T-1", engine._state["execution_id"]
        )
        if failure == "conflict":
            git(working, "update-ref", evidence, workspace.base_head)
        (working / "product-change.txt").write_text("product B\n")
        git(working, "add", "product-change.txt")
        git(working, "commit", "-m", "advance product")
        git(working, "push", "origin", "HEAD:main")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    def failing_git(cwd, *args, **kwargs):
        if (
            failure == "unreadable"
            and args[:3] == ("show-ref", "--verify", "--quiet")
            and args[3].startswith("refs/devlegate/reconciliation/")
        ):
            return subprocess.CompletedProcess(args, 128, "", "unreadable")
        return original_git(cwd, *args, **kwargs)

    monkeypatch.setattr(engine._workers, "run", worker)
    if recovery:
        monkeypatch.setattr(
            engine, "_observe_product_generation",
            lambda _base: {"classification": "unobservable"},
        )
        assert run_test_iteration(engine) == 1
        engine = Devlegate(config)
    monkeypatch.setattr(runtime, "_git", failing_git)
    with pytest.raises((DevlegateError, runtime.GitObservationError)):
        run_test_iteration(engine)
    assert state_payload(state).get("reconciliation") is None
    assert state_payload(state)["execution_stage"] == "post-checkpoint"


def test_engine_reconciliation_and_update_base_resumes(tmp_path, monkeypatch):
    from devlegate.inspection import inspect_object

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    saves = _capture_reconciliation_save(devlegate, monkeypatch)
    observed = []

    def worker(workspace, prompt, **_kwargs):
        observed.append((workspace.path, prompt, devlegate._state["execution_id"]))
        (workspace.path / "implementation.txt").write_text("worker work\n")
        (working / "product-change.txt").write_text("product B\n")
        git(working, "add", "product-change.txt")
        git(working, "commit", "-m", "advance product")
        git(working, "push", "origin", "HEAD:main")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    assert saves == [reconciliation]
    assert reconciliation["status"] == "pending"
    assert reconciliation["original_base"] != reconciliation["observed_product"]
    assert reconciliation["worker_checkpoint"]
    status = devlegate.status_view()
    assert status.reconciliation["original_base"] == reconciliation["original_base"]
    assert (
        status.reconciliation["worker_checkpoint"]
        == reconciliation["worker_checkpoint"]
    )
    assert not git(
        next((state / "worktrees").glob("*/work/T-1")),
        "ls-remote",
        "origin",
        "refs/heads/devlegate/work/T-1",
    ).stdout.strip()
    old_id = reconciliation["execution_id"]
    evidence = reconciliation["evidence_ref"]
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert (
        git(execution, "rev-parse", evidence).stdout.strip()
        == reconciliation["worker_checkpoint"]
    )

    assert run_test_iteration(devlegate) == 0
    assert devlegate._state["reconciliation"]["status"] == "resolved"
    assert devlegate._state["execution_id"] != old_id
    assert devlegate._state["reconciliation"]["execution_report"] == (
        reconciliation["execution_report"]
    )
    assert git(execution, "rev-parse", "HEAD^").returncode == 0

    resumed = Devlegate(config)
    resumed_ids = []
    prompts = []

    def resumed_worker(workspace, prompt, *, revisions, **_kwargs):
        resumed_ids.append(resumed._state["execution_id"])
        prompts.append(prompt)
        assert revisions.namespace.resolve("HEAD").identity == (
            reconciliation["worker_checkpoint"]
        )
        assert revisions.explorer.changes("HEAD", "WORKTREE")["records"] == []
        assert [entry["path"] for entry in revisions.explorer.changes(
            "BASE", "WORKTREE",
        )["records"]] == ["implementation.txt"]
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "validated", (), ()), None
        )

    monkeypatch.setattr(resumed._workers, "run", resumed_worker)
    assert run_test_iteration(resumed) == 0
    assert resumed_ids[0] != old_id
    assert "Continue the existing implementation" in prompts[0]
    observation = inspect_object(
        resumed, "execution", resumed_ids[0], include_prompt=True,
    )["observation"]
    assert observation["checkpoint"]["base_head"] == reconciliation["observed_product"]
    assert observation["worker_prompt"]["project_component"] == "pinned"
    assert observation["worker_prompt"]["directive"] == "resume"
    assert observation["worker_prompt"]["text"] == prompts[0]
    assert (execution / "implementation.txt").read_text() == "worker work\n"
    assert (
        next((state / "worktrees").glob("*/control")) / "kanban/review/T-1.md"
    ).is_file()

def test_zero_delta_retry_state_rejects_unknown_or_invalid_status():
    with pytest.raises(DevlegateError, match="automatic retry status"):
        runtime.ServiceEngine._validate_state_invariant(
            {"phase": "idle", "automatic_retry": {"status": "unknown"}}
        )

def test_zero_delta_checkpoint_recovery_observes_drift_after_restart(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    alternate = tmp_path / "checkpoint-remote"

    def crash_after_checkpoint(_admitted_head):
        git(working, "worktree", "add", "--detach", alternate, base)
        git(alternate, "config", "user.email", "test@example.com")
        git(alternate, "config", "user.name", "Test User")
        (alternate / "remote-change.txt").write_text("product B\n")
        git(alternate, "add", "remote-change.txt")
        git(alternate, "commit", "-m", "advance remote product")
        git(alternate, "push", "origin", "HEAD:main")
        git(working, "worktree", "remove", "--force", alternate)
        raise RuntimeError("simulated stop after checkpoint")

    monkeypatch.setattr(engine, "_observe_product_generation", crash_after_checkpoint)
    monkeypatch.setattr(
        engine._workers,
        "run",
        lambda *_args, **_kwargs: WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        ),
    )
    with pytest.raises(RuntimeError, match="after checkpoint"):
        run_test_iteration(engine)
    assert engine._state["execution_stage"] == "post-checkpoint"
    assert engine._state.get("automatic_retry") is None
    assert engine._state["pending_execution_report"]["workspace_head"] == base

    restarted = Devlegate(config)
    fresh_ids = []

    def fresh_worker(_workspace, _prompt, **_kwargs):
        fresh_ids.append(restarted._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "rechecked", (), ()), None
        )

    monkeypatch.setattr(restarted._workers, "run", fresh_worker)
    assert run_test_iteration(restarted) == 0
    assert restarted._state["automatic_retry"]["status"] == "pending_admission"
    assert fresh_ids == []
    assert run_test_iteration(restarted) == 0
    assert len(fresh_ids) == 1

@pytest.mark.parametrize("product_changed", [False, True])
def test_post_checkpoint_unobservable_remote_resumes_after_observation_returns(
    tmp_path, monkeypatch, product_changed
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    original_observer = engine._observe_product_generation

    def unavailable(_admitted_head):
        return {
            "classification": "unobservable",
            "stable": False,
            "branch": "main",
            "local_head": base,
            "remote_head": "",
            "dirty": False,
            "target_eligible": False,
            "reason": "product remote could not be observed",
        }

    def worker(workspace, *_args, **_kwargs):
        (workspace.path / "worker-progress.txt").write_text("worker progress\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "checkpointed work", (), ()), None
        )

    monkeypatch.setattr(engine, "_observe_product_generation", unavailable)
    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    retained = state_payload(state)
    checkpoint = retained["pending_execution_report"]["workspace_head"]
    execution_id = retained["execution_id"]
    assert checkpoint != base
    assert retained["execution_stage"] == "post-checkpoint"
    assert "reconciliation" not in retained

    changed_head = base
    if product_changed:
        alternate = tmp_path / "restored-product"
        git(working, "worktree", "add", "--detach", alternate, base)
        git(alternate, "config", "user.email", "test@example.com")
        git(alternate, "config", "user.name", "Test User")
        (alternate / "restored-product.txt").write_text("product B\n")
        git(alternate, "add", "restored-product.txt")
        git(alternate, "commit", "-m", "advance restored product")
        git(alternate, "push", "origin", "HEAD:main")
        changed_head = git(alternate, "rev-parse", "HEAD").stdout.strip()

    monkeypatch.setattr(engine, "_observe_product_generation", original_observer)
    if not product_changed:
        assert run_test_iteration(engine) == 0
        recovered = state_payload(state)
        assert recovered["execution_id"] == execution_id
        assert recovered.get("reconciliation") is None
        assert recovered["phase"] == "idle"
        control = next((state / "worktrees").glob("*/control"))
        assert not (control / "kanban/todo/T-1.md").exists()
    else:
        engine = Devlegate(config)
        saves = _capture_reconciliation_save(engine, monkeypatch)
        with pytest.raises(WorkflowBlockedError, match="reconciliation required"):
            run_test_iteration(engine)
        recovered = state_payload(state)
        reconciliation = recovered["reconciliation"]
        assert saves == [reconciliation]
        assert recovered["execution_id"] == execution_id
        assert reconciliation["worker_checkpoint"] == checkpoint
        assert reconciliation["execution_report"]["execution_id"] == execution_id
        assert reconciliation["product_remote_head"] == changed_head
        assert reconciliation["product_remote_head"]
        assert reconciliation["original_base"] == base
        assert (
            git(working, "rev-parse", reconciliation["evidence_ref"]).stdout.strip()
            == checkpoint
        )
        assert not git(
            working, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
        ).stdout.strip()
        restarted = Devlegate(config)
        assert restarted._state["reconciliation"] == reconciliation

def test_zero_delta_without_product_drift_does_not_retry(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    calls = []

    def worker(_workspace, _prompt, **_kwargs):
        calls.append(engine._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    assert len(calls) == 1
    assert engine._state.get("automatic_retry") is None
    assert engine._state.get("reconciliation") is None
    control = next((state / "worktrees").glob("*/control"))
    assert len(list((control / "executions/T-1").glob("*.json"))) == 1

def test_zero_delta_retry_replay_does_not_double_admit(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)

    def worker(_workspace, _prompt, **_kwargs):
        (working / "product-change.txt").write_text("product B\n")
        git(working, "add", "product-change.txt")
        git(working, "commit", "-m", "advance product")
        git(working, "push", "origin", "HEAD:main")
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    pending = engine._state["automatic_retry"]
    restarted = Devlegate(config)
    calls = []

    def fresh_worker(_workspace, _prompt, **_kwargs):
        calls.append(restarted._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "rechecked", (), ()), None
        )

    monkeypatch.setattr(restarted._workers, "run", fresh_worker)
    assert run_test_iteration(restarted) == 0
    assert calls == [pending["fresh_execution_id"]]

    replay = Devlegate(config)
    monkeypatch.setattr(
        replay._workers,
        "run",
        lambda *_args, **_kwargs: pytest.fail("replay admitted a duplicate"),
    )
    assert run_test_iteration(replay) == 0
    assert replay._state["last_automatic_retry"]["fresh_execution_id"] == calls[0]

def test_zero_delta_retry_replays_after_historical_report_persistence(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)

    def worker(_workspace, _prompt, **_kwargs):
        (working / "product-change.txt").write_text("product B\n")
        git(working, "add", "product-change.txt")
        git(working, "commit", "-m", "advance product")
        git(working, "push", "origin", "HEAD:main")
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    original_retire = engine._retire_zero_delta_execution

    def crash_before_retirement(report):
        monkeypatch.setattr(
            engine, "_retire_zero_delta_execution", original_retire
        )
        raise RuntimeError("simulated crash before retirement")

    monkeypatch.setattr(engine, "_retire_zero_delta_execution", crash_before_retirement)
    with pytest.raises(RuntimeError, match="before retirement"):
        run_test_iteration(engine)
    pending = engine._state["automatic_retry"]

    restarted = Devlegate(config)
    ids = []

    def fresh_worker(_workspace, _prompt, **_kwargs):
        ids.append(restarted._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "rechecked", (), ()), None
        )

    monkeypatch.setattr(restarted._workers, "run", fresh_worker)
    assert run_test_iteration(restarted) == 0
    assert ids == []
    assert run_test_iteration(restarted) == 0
    assert len(ids) == 1
    assert ids[0] != pending["stale_execution_id"]
    control = next((state / "worktrees").glob("*/control"))
    assert len(list((control / "executions/T-1").glob("*.json"))) == 2

def test_zero_delta_retry_reuses_admitted_id_after_worker_launch_crash(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)

    def stale_worker(_workspace, _prompt, **_kwargs):
        (working / "product-change.txt").write_text("product B\n")
        git(working, "add", "product-change.txt")
        git(working, "commit", "-m", "advance product")
        git(working, "push", "origin", "HEAD:main")
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", stale_worker)
    assert run_test_iteration(engine) == 0
    pending = engine._state["automatic_retry"]

    restarted = Devlegate(config)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_args, **_kwargs: (_ for _ in ()).throw(
            WorkerAdmissionClosed()
        )
    )
    assert run_test_iteration(restarted) == 0
    assert restarted._state["automatic_retry"]["status"] == "admitted"
    assert restarted._state["automatic_retry"]["fresh_execution_id"] == (
        pending["fresh_execution_id"]
    )

    replay = Devlegate(config)
    ids = []

    def resumed_worker(_workspace, _prompt, **_kwargs):
        ids.append(replay._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "rechecked", (), ()), None
        )

    monkeypatch.setattr(replay._workers, "run", resumed_worker)
    assert run_test_iteration(replay) == 0
    assert ids == [pending["fresh_execution_id"]]

def test_engine_reconciliation_resume_reuses_retained_report_without_worker(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = []

    def worker(workspace, _prompt, **_kwargs):
        calls.append(True)
        (workspace.path / "implementation.txt").write_text("worker\n")
        (working / "dirty-product.txt").write_text("operator\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    checkpoint = reconciliation["worker_checkpoint"]
    assert reconciliation["execution_report"]["workspace_head"] == checkpoint
    (working / "dirty-product.txt").unlink()
    assert run_test_iteration(devlegate) == 0
    assert calls == [True]
    assert devlegate._state["reconciliation"]["status"] == "resolved"
    assert devlegate._state["reconciliation"]["resolution"] == "resume"

@pytest.mark.parametrize(
    "mutation",
    [
        "divergent remote",
        "changed evidence",
        "dirty workspace",
        "changed workspace head",
        "changed control",
        "missing report",
        "missing generation",
        "wrong report generation",
        "missing predecessor",
        "unreceipted checkpoint during replay",
    ],
)
def test_owner_refuses_unproven_same_base_checkpoint(tmp_path, monkeypatch, mutation):
    devlegate, working, state = _pending_resume_fixture(tmp_path, monkeypatch)
    reconciliation = devlegate._state["reconciliation"]
    execution = next((state / "worktrees").glob("*/work/T-1"))
    expected_remote = ""
    if mutation == "divergent remote":
        git(
            execution,
            "push",
            "origin",
            f"{reconciliation['original_base']}:refs/heads/{reconciliation['execution_branch']}",
        )
        expected_remote = reconciliation["original_base"]
    elif mutation == "changed evidence":
        git(
            working,
            "update-ref",
            reconciliation["evidence_ref"],
            reconciliation["original_base"],
        )
    elif mutation == "dirty workspace":
        (execution / "unexpected.txt").write_text("dirty\n")
    elif mutation == "changed workspace head":
        git(execution, "reset", "--hard", reconciliation["original_base"])
    elif mutation == "changed control":
        control = next((state / "worktrees").glob("*/control"))
        (control / "changed.txt").write_text("changed\n")
        git(control, "add", "changed.txt")
        git(control, "commit", "-m", "foreign change")
    elif mutation in {"missing report", "missing predecessor"}:
        reconciliation = dict(reconciliation)
        reconciliation.pop({"missing report": "execution_report",
                            "missing predecessor": "execution_remote_head"}[mutation])
        devlegate._save_state("idle", reconciliation=reconciliation)
    elif mutation == "missing generation":
        devlegate._save_state("idle", execution_resource_binding=None)
    elif mutation == "wrong report generation":
        reconciliation = copy.deepcopy(reconciliation)
        reconciliation["execution_report"]["resource_generation"] = "0" * 64
        devlegate._save_state("idle", reconciliation=reconciliation)
    elif mutation == "unreceipted checkpoint during replay":
        expected_remote = reconciliation["worker_checkpoint"]
        git(execution, "push", "origin",
            f"{expected_remote}:refs/heads/{reconciliation['execution_branch']}")
        reconciliation = {
            **reconciliation, "status": "resolving", "resolution": "resume",
        }
        devlegate._save_state("idle", reconciliation=reconciliation)
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: pytest.fail("worker ran")
    )
    with pytest.raises(runtime.WorkspacePreparationBlockedError):
        run_test_iteration(devlegate)
    assert devlegate._state["reconciliation"] == reconciliation
    assert devlegate._state.get("resume_required") is None
    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/todo/T-1.md").exists()
    assert not list(control.glob("executions/T-1/*.json"))
    observed_remote = git(
        execution,
        "ls-remote",
        "origin",
        f"refs/heads/{reconciliation['execution_branch']}",
    ).stdout.split()
    assert (observed_remote[0] if observed_remote else "") == expected_remote

@pytest.mark.parametrize(
    "field",
    [
        "ticket_id",
        "execution_id",
        "code_base_head",
        "control_head",
        "execution_branch",
        "execution_path",
        "workspace_head",
    ],
)
def test_reconcile_resume_rejects_retained_report_binding_mismatch(
    tmp_path, monkeypatch, field
):
    devlegate, _working, _state = _pending_resume_fixture(tmp_path, monkeypatch)
    payload = copy.deepcopy(devlegate._state)
    report = payload["reconciliation"]["execution_report"]
    report[field] = "mismatch"
    with pytest.raises(DevlegateError, match="retained reconciliation report"):
        runtime.ServiceEngine._validate_state_invariant(payload)

def test_reconcile_resume_rejects_malformed_retained_report(tmp_path, monkeypatch):
    devlegate, _working, _state = _pending_resume_fixture(tmp_path, monkeypatch)
    payload = copy.deepcopy(devlegate._state)
    payload["reconciliation"]["execution_report"] = {"invalid": True}
    with pytest.raises(DevlegateError, match="retained reconciliation report"):
        runtime.ServiceEngine._validate_state_invariant(payload)

def _admit_product_authorization(engine, pending, target):
    command = runtime.OperatorCommand(
        "authorize-product", "reconcile-authorize-product", "fingerprint",
        pending["ticket_id"], onto=target, execution_id=pending["execution_id"],
    )
    with engine._lock():
        engine._admit_operator_command(command)


@pytest.mark.parametrize("disposition", ["resume", "reset"])
def test_engine_reconcile_update_base_conflict_preserves_original_checkpoint(
    tmp_path, monkeypatch, disposition,
):
    from devlegate.implementation_transfer import source_resolution_digest
    from devlegate.runtime import OperatorCommand
    from devlegate.ticket_reset import admit

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    (working / "product-seed.txt").write_text("seed\n")
    git(working, "add", "product-seed.txt")
    git(working, "commit", "-m", "seed product base")
    git(working, "push", "origin", "HEAD:main")
    publisher = tmp_path / "publisher"
    git(tmp_path, "clone", "-b", "main", tmp_path / "remote.git", publisher)
    git(publisher, "config", "user.email", "test@example.com")
    git(publisher, "config", "user.name", "Test User")
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "shared.txt").write_text("worker\n")
        parent = git(working, "rev-parse", "HEAD^").stdout.strip()
        git(publisher, "reset", "--hard", parent)
        (publisher / "shared.txt").write_text("product\n")
        git(publisher, "add", "shared.txt")
        git(publisher, "commit", "-m", "advance product")
        git(publisher, "push", "--force", "origin", "HEAD:main")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    execution = next((state / "worktrees").glob("*/work/T-1"))
    original_head = git(execution, "rev-parse", "HEAD").stdout.strip()
    original_parent = git(
        execution, "rev-parse", f"{reconciliation['original_base']}^"
    ).stdout.strip()
    target_parent = git(
        working, "rev-parse", f"{reconciliation['observed_product']}^"
    ).stdout.strip()
    assert target_parent == original_parent
    git(working, "reset", "--hard", reconciliation["observed_product"])

    _admit_product_authorization(
        devlegate, reconciliation, reconciliation["observed_product"],
    )
    with pytest.raises(DevlegateError, match="waiting for source resolution"):
        run_test_iteration(devlegate)
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == original_head
    assert not git(execution, "status", "--porcelain").stdout
    assert (
        git(execution, "rev-parse", reconciliation["evidence_ref"]).stdout.strip()
        == original_head
    )
    assert devlegate._state["reconciliation"]["status"] == "pending"

    candidate = Path(devlegate._state["transfer_progress"]["conflict"]["path"])
    (candidate / "shared.txt").write_text("explicit resolution\n")
    restarted = Devlegate(config)
    reports = ExecutionReportStore(restarted.control_worktree).list("T-1")
    if disposition == "reset":
        # A foreign upstream is not disposal authority even before installation.
        ref = f"refs/heads/{reconciliation['execution_branch']}"
        git(working, "push", "origin", f"{original_head}:{ref}")
        with restarted._lock(), pytest.raises(
            ExecutionWorkspaceError, match="upstream predecessor changed",
        ):
            admit(restarted, "T-1")
        assert not restarted._state.get("ticket_reset")
        assert git(execution, "rev-parse", "HEAD").stdout.strip() == original_head
        assert (candidate / "shared.txt").read_text() == "explicit resolution\n"
        git(working, "push", "origin", f":{ref}")

    with restarted._lock():
        restarted._admit_operator_command(OperatorCommand(
            request_id="resolution", fingerprint="resolution",
            method="reconcile-resolve",
            ticket_id="T-1", onto=str(candidate),
            plan_digest=source_resolution_digest(candidate),
        ))
        if disposition == "reset":
            assert admit(restarted, "T-1")["accepted"]
    if disposition == "reset":
        restarted = Devlegate(config)
        git(working, "push", "origin", f"{original_head}:{ref}")
        with pytest.raises(WorkflowBlockedError, match="source changed after reset"):
            run_test_iteration(restarted)
        assert git(execution, "rev-parse", "HEAD").stdout.strip() == original_head
        assert (candidate / "shared.txt").read_text() == "explicit resolution\n"
        git(working, "push", "origin", f":{ref}")
        restarted = Devlegate(config)
        assert run_test_iteration(restarted) == 0
        assert restarted._state["ticket_reset"]["status"] == "queued"
        assert restarted._state.get("reconciliation") is None
        assert restarted._state.get("transfer_progress") is None
        assert not execution.exists()
        pin = git(working, "rev-parse", reconciliation["evidence_ref"])
        assert pin.stdout.strip() == original_head
        assert not list(candidate.parent.glob("*.approval.json"))
        assert (candidate / "shared.txt").read_text() == "explicit resolution\n"
        assert ExecutionReportStore(restarted.control_worktree).list("T-1") == reports

        def fresh(workspace, prompt, **_kwargs):
            assert "FRESH" in prompt
            assert "Continue the existing implementation" not in prompt
            assert (workspace.path / "shared.txt").read_text() == "product\n"
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "done", (), ()), None,
            )

        monkeypatch.setattr(restarted._workers, "run", fresh)
        assert run_test_iteration(restarted) == 0
        assert restarted._state["execution_id"] != reconciliation["execution_id"]
        return

    assert run_test_iteration(restarted) == 0
    assert restarted._state["reconciliation"]["externally_resolved"] is True
    assert (execution / "shared.txt").read_text() == "explicit resolution\n"
    pinned = git(execution, "rev-parse", reconciliation["evidence_ref"]).stdout.strip()
    assert pinned == original_head

    def revalidate(workspace, prompt, **_kwargs):
        assert workspace.base_head == reconciliation["observed_product"]
        assert "Continue the existing implementation" in prompt
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(restarted._workers, "run", revalidate)
    assert run_test_iteration(restarted) == 0

@pytest.mark.parametrize("ancestry_available", [True, False])
def test_engine_reconcile_update_base_requires_observable_same_parent_replacement(
    tmp_path, monkeypatch, ancestry_available,
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    (working / "product-seed.txt").write_text("seed\n")
    git(working, "add", "product-seed.txt")
    git(working, "commit", "-m", "seed product base")
    git(working, "push", "origin", "HEAD:main")
    publisher = tmp_path / "publisher"
    git(tmp_path, "clone", "-b", "main", tmp_path / "remote.git", publisher)
    git(publisher, "config", "user.email", "test@example.com")
    git(publisher, "config", "user.name", "Test User")
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "worker.txt").write_text("worker\n")
        parent = git(working, "rev-parse", "HEAD^").stdout.strip()
        git(publisher, "reset", "--hard", parent)
        (publisher / "product.txt").write_text("replacement\n")
        git(publisher, "add", "product.txt")
        git(publisher, "commit", "-m", "replace product tip")
        git(publisher, "push", "--force", "origin", "HEAD:main")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    evidence = reconciliation["evidence_ref"]
    execution = next((state / "worktrees").glob("*/work/T-1"))
    original_checkpoint = reconciliation["worker_checkpoint"]
    target = reconciliation["observed_product"]
    assert git(
        execution, "rev-parse", f"{reconciliation['original_base']}^"
    ).stdout.strip() == git(working, "rev-parse", f"{target}^").stdout.strip()
    git(working, "reset", "--hard", target)

    if not ancestry_available:
        runner = devlegate._git_runtime

        def unavailable(path, *args, **kwargs):
            if args == ("merge-base", "--is-ancestor", original_base, target):
                return subprocess.CompletedProcess(args, 128, "", "commit unavailable")
            return runner(path, *args, **kwargs)

        original_base = reconciliation["original_base"]
        monkeypatch.setattr(devlegate, "_git_runtime", unavailable)
        with pytest.raises(DevlegateError, match="commit unavailable"):
            _admit_product_authorization(devlegate, reconciliation, target)
        assert devlegate._state.get("transfer_progress") is None
        assert devlegate._state["reconciliation"] == reconciliation
        assert git(execution, "rev-parse", "HEAD").stdout.strip() == original_checkpoint
        assert git(working, "rev-parse", evidence).stdout.strip() == original_checkpoint
        return

    _admit_product_authorization(devlegate, reconciliation, target)
    assert run_test_iteration(devlegate) == 0
    resolved = devlegate._state["reconciliation"]
    assert resolved["status"] == "resolved"
    assert resolved["resolution"] == "update-base"
    assert resolved["effective_base"] == target
    assert resolved["displaced_evidence_ref"] == evidence
    assert resolved["displaced_checkpoint"] == original_checkpoint
    assert git(execution, "rev-parse", "HEAD^").stdout.strip() == target
    assert git(working, "rev-parse", evidence).stdout.strip() == original_checkpoint
    assert resolved["evidence_ref"] != evidence
    assert git(execution, "rev-parse", resolved["evidence_ref"]).stdout.strip() == git(
        execution, "rev-parse", "HEAD"
    ).stdout.strip()

def test_dirty_product_after_worker_is_reconciliation_pending_without_mutation(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        (working / "uncommitted-product.txt").write_text("operator work\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    assert reconciliation["status"] == "pending"
    assert reconciliation["product_dirty"] is True
    assert reconciliation["product_target_eligible"] is False
    assert (working / "uncommitted-product.txt").read_text() == "operator work\n"
    assert not git(working, "status", "--porcelain").stdout == ""
    assert not git(
        next((state / "worktrees").glob("*/work/T-1")),
        "ls-remote",
        "origin",
        "refs/heads/devlegate/work/T-1",
    ).stdout.strip()

def test_wrong_product_branch_after_worker_preserves_checkpoint_and_branch(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        git(working, "switch", "--detach", base)
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    assert reconciliation["status"] == "pending"
    assert reconciliation["product_target_eligible"] is False
    assert git(working, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "HEAD"
    assert not git(
        next((state / "worktrees").glob("*/work/T-1")),
        "ls-remote",
        "origin",
        "refs/heads/devlegate/work/T-1",
    ).stdout.strip()

def test_stranded_agent_running_without_worker_identity_refuses_retry(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    _replace_raw_state(devlegate, phase="agent_running", worker_identity=None)
    calls = []
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(
        DevlegateError, match="worker ownership cannot be proven absent"
    ):
        devlegate.retry("T-1")
    assert calls == []

@pytest.mark.parametrize("stage", [None, "pre-checkpoint"])
def test_legacy_active_stage_refuses_retry_without_state_migration(
    tmp_path, monkeypatch, stage
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    _replace_raw_state(
        devlegate, phase="agent_running", execution_stage=stage, worker_identity=None
    )
    database = next(state.glob("*.sqlite3"))
    state_before = database.read_bytes()
    calls = []
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(DevlegateError, match="unsafe execution stage"):
        devlegate.retry("T-1")
    assert calls == []
    assert database.read_bytes() == state_before
    assert "execution_interruption_kind" not in devlegate._state

@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_startup_reconciles_absent_worker_as_process_loss(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_agent_running(
        devlegate, state, record_start=True, record_handoff=False,
    )
    devlegate._save_state("agent_running", execution_stage="worker-running")
    (workspace.path / "partial.txt").write_text("preserve\n")
    helper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    try:
        identity = _capture_worker_identity(helper, devlegate._state["execution_id"])
        devlegate._record_worker_identity(identity)
        os.killpg(os.getpgid(helper.pid), signal.SIGKILL)
        helper.wait(timeout=10)
    finally:
        if helper.poll() is None:
            os.killpg(os.getpgid(helper.pid), signal.SIGKILL)
            helper.wait(timeout=10)

    recovered = Devlegate(config)
    old_execution_id = recovered._state["execution_id"]
    prompts = []
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda workspace, prompt, **_kwargs: (
            prompts.append((workspace.path, prompt)),
            WorkerRunResult(1, None, None, None),
        )[1],
    )
    assert run_test_iteration(recovered) == 1
    assert recovered._state["phase"] == "idle"
    metadata = recovered._state["failed_executions"]["T-1"]
    assert metadata["execution_id"] != old_execution_id
    assert metadata["interrupted_execution_id"] == old_execution_id
    assert len(prompts) == 1
    assert "Continue the existing implementation" in prompts[0][1]
    assert (workspace.path / "partial.txt").read_text() == "preserve\n"

def test_startup_launch_window_remains_blocked_without_identity(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_agent_running(devlegate, state, record_start=True)
    devlegate._save_state(
        "agent_running", execution_stage="worker-launch", worker_identity=None
    )
    recovered = Devlegate(config)
    calls = []
    monkeypatch.setattr(
        recovered._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(DevlegateError, match="unsafe execution stage worker-launch"):
        run_test_iteration(recovered)
    assert recovered._state["phase"] == "agent_running"
    assert "execution_interruption_kind" not in recovered._state
    assert calls == []

def test_startup_post_worker_normalizes_without_worker_launch(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_agent_running(devlegate, state, record_start=True)
    (workspace.path / "partial.txt").write_text("preserve\n")
    devlegate._execution_generation_binding().record_worker_retirement()
    devlegate._save_state(
        "agent_running", execution_stage="post-worker", worker_identity=None
    )
    recovered = Devlegate(config)
    prompts = []
    monkeypatch.setattr(
        recovered._workers,
        "run",
        lambda workspace, prompt, **_kwargs: (
            prompts.append((workspace.path, prompt)),
            WorkerRunResult(1, None, None, None),
        )[1],
    )

    assert run_test_iteration(recovered) == 1
    assert recovered._state["phase"] == "idle"
    assert len(prompts) == 1
    assert "Continue the existing implementation" in prompts[0][1]
    assert (workspace.path / "partial.txt").read_text() == "preserve\n"

def test_matching_live_worker_identity_refuses_retry_without_signaling(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    helper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    try:
        identity = _capture_worker_identity(helper, devlegate._state["execution_id"])
        devlegate._save_state("agent_running", worker_identity=identity.as_dict())
        calls = []
        monkeypatch.setattr(
            devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
        )

        with pytest.raises(DevlegateError, match="execution worker is still alive"):
            devlegate.retry("T-1")
        assert calls == []
        assert helper.poll() is None
    finally:
        os.killpg(os.getpgid(helper.pid), signal.SIGKILL)
        helper.wait()

def test_worker_identity_observer_rejects_pid_reuse_without_signaling(monkeypatch):
    identity = WorkerProcessIdentity("execution-1", 123, 123, 123, "boot-1", 10)
    signals = []
    monkeypatch.setattr("devlegate.worker_supervisor._linux_boot_id", lambda: "boot-1")
    monkeypatch.setattr(
        "devlegate.worker_supervisor._linux_process_start_time", lambda _pid: 11
    )
    monkeypatch.setattr(
        "devlegate.worker_supervisor._worker_group_exists", lambda _pgid: False
    )
    monkeypatch.setattr(
        "devlegate.worker_supervisor.os.killpg", lambda *args: signals.append(args)
    )

    assert observe_worker_identity(identity) == "absent"
    assert signals == []

def test_worker_identity_observer_blocks_when_leader_is_gone_but_group_survives(
    monkeypatch,
):
    identity = WorkerProcessIdentity("execution-1", 123, 456, 456, "boot-1", 10)
    monkeypatch.setattr("devlegate.worker_supervisor._linux_boot_id", lambda: "boot-1")
    monkeypatch.setattr(
        "devlegate.worker_supervisor._linux_process_start_time",
        lambda _pid: (_ for _ in ()).throw(FileNotFoundError),
    )
    monkeypatch.setattr(
        "devlegate.worker_supervisor._worker_group_exists", lambda _pgid: True
    )

    assert observe_worker_identity(identity) == "indeterminate"

def test_worker_identity_observer_treats_boot_change_as_absent_without_group_probe(
    monkeypatch,
):
    identity = WorkerProcessIdentity("execution-1", 123, 123, 123, "old-boot", 10)
    probes = []
    monkeypatch.setattr(
        "devlegate.worker_supervisor._linux_boot_id", lambda: "new-boot"
    )
    monkeypatch.setattr(
        "devlegate.worker_supervisor._worker_group_exists",
        lambda pgid: probes.append(pgid) or True,
    )

    assert observe_worker_identity(identity) == "absent"
    assert probes == []

def test_interrupted_recovery_refreshes_stale_product_remote(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    before = dict(devlegate._state)
    calls = []
    publisher = control_publisher(tmp_path)
    git(publisher, "switch", "main")
    (publisher / "remote-advance.txt").write_text("advanced\n")
    git(publisher, "add", "remote-advance.txt")
    git(publisher, "commit", "-m", "advance product remote")
    git(publisher, "push", "origin", "HEAD:main")
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(DevlegateError, match="product generation changed"):
        devlegate.retry("T-1")

    assert devlegate._state == before
    assert devlegate._state["phase"] == "agent_running"
    assert calls == []

def test_explicit_retry_recovers_agent_running_with_fresh_identity(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_stranded_worker(devlegate, state)
    (workspace.path / "useful-change.txt").write_text("keep this\n")
    old_id = devlegate._state["execution_id"]
    seen = []

    def worker(current_workspace, _prompt, **_kwargs):
        seen.append(devlegate._state["execution_id"])
        assert (
            current_workspace.path / "useful-change.txt"
        ).read_text() == "keep this\n"
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert devlegate.retry("T-1") == 1

    assert seen and seen[0] != old_id
    assert devlegate._state["phase"] == "idle"
    assert (workspace.path / "useful-change.txt").is_file()
    assert devlegate._state["interrupted_execution_id"] == old_id
    assert (
        devlegate._state["failed_executions"]["T-1"]["interrupted_execution_id"]
        == old_id
    )
    assert any(
        failure.ticket_id == "T-1"
        for failure in devlegate.status_view().failed_executions
    )

def test_active_retry_projection_hides_superseded_failure(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    _workspace, control = persist_stranded_worker(devlegate, state)
    code_head = git(devlegate.repo, "rev-parse", "HEAD").stdout.strip()
    control_head = git(control, "rev-parse", "HEAD").stdout.strip()
    todo_fingerprint, _count = _todo_fingerprint(control, devlegate.todo_path)
    devlegate._save_state(
        "agent_running",
        failed_executions={
            "T-1": {
                "execution_id": "interrupted-old",
                "product_head": code_head,
                "remote_head": code_head,
                "control_head": control_head,
                "todo_fingerprint": todo_fingerprint,
                "reason": "previous attempt failed",
                "report_unavailable": True,
            },
            "T-99": {
                "execution_id": "unrelated-failure",
                "product_head": code_head,
                "remote_head": code_head,
                "control_head": control_head,
                "todo_fingerprint": todo_fingerprint,
                "reason": "unrelated attempt failed",
                "report_unavailable": True,
            },
        },
    )
    monkeypatch.setattr(
        "devlegate.worker_supervisor.observe_worker_identity", lambda _: "absent"
    )
    observed = []

    def stop_during_prepare(plan):
        snapshot = devlegate.status_view()
        observed.append(snapshot)
        raise ExecutionWorkspaceError("test stops the resumed attempt")

    monkeypatch.setattr(devlegate, "_prepare_execution_workspace", stop_during_prepare)

    with pytest.raises(DevlegateError, match="test stops"):
        devlegate.retry("T-1")

    assert observed
    assert [failure.ticket_id for failure in observed[0].failed_executions] == ["T-99"]
    assert devlegate._state["failed_executions"]["T-1"]["execution_id"] == (
        "interrupted-old"
    )

def test_interactive_retry_omits_stranded_agent_running_without_side_effects(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    state_before = (next(state.glob("*.sqlite3"))).read_bytes()
    worktrees_before = git(devlegate.repo, "worktree", "list", "--porcelain").stdout
    monkeypatch.setattr(os, "isatty", lambda _fd: True)
    monkeypatch.setattr(sys.stdin, "fileno", lambda: 0)
    monkeypatch.setattr(sys.stdout, "fileno", lambda: 1)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")

    assert devlegate._interactive_retry_candidates() == ()
    with pytest.raises(DevlegateError, match="no current executions are retryable"):
        devlegate.retry()
    assert (next(state.glob("*.sqlite3"))).read_bytes() == state_before
    assert git(devlegate.repo, "worktree", "list", "--porcelain").stdout == (
        worktrees_before
    )
    assert devlegate._state["phase"] == "agent_running"

def test_stranded_retry_selection_requires_explicit_ticket(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    seen = []
    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda *_args, **_kwargs: (
            seen.append(devlegate._state["execution_id"])
            or WorkerRunResult(1, None, None, None)
        ),
    )

    assert devlegate.retry("T-1") == 1
    assert seen
    assert devlegate._state["phase"] == "idle"

def test_explicit_retry_recovers_bound_published_worktree_at_remote_head(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_stranded_worker(
        devlegate, state, checkpointed=True, publish=True
    )
    binding = devlegate._execution_generation_binding()
    binding.record_worker_retirement()
    start = binding.operation_receipt("worker")["start"]
    devlegate._save_state(
        "agent_running",
        execution_stage="post-worker",
        execution_start_head=start,
        worker_identity=None,
    )
    assert devlegate._state["execution_start_head"] == start
    assert devlegate._state["execution_remote_head"] == workspace.head
    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda *_args, **_kwargs: WorkerRunResult(1, None, None, None),
    )

    assert devlegate.retry("T-1") == 1
    assert devlegate._state["phase"] == "idle"

def test_explicit_retry_rejects_legacy_worktree_when_remote_advanced(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_stranded_worker(
        devlegate, state, checkpointed=True, publish=True
    )
    recorded_remote_head = workspace.head
    before = dict(devlegate._state)
    (workspace.path / "remote-advance.txt").write_text("remote advance\n")
    git(workspace.path, "add", "remote-advance.txt")
    git(workspace.path, "commit", "-m", "remote advance")
    git(workspace.path, "push", "origin", f"HEAD:refs/heads/{workspace.branch}")
    git(workspace.path, "reset", "--hard", recorded_remote_head)
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: pytest.fail("worker")
    )

    with pytest.raises(
        DevlegateError, match="bound execution remote generation changed"
    ):
        devlegate.retry("T-1")

    assert devlegate._state == before

def test_explicit_retry_rejects_foreign_remote_when_generation_expected_absence(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_stranded_worker(
        devlegate, state, checkpointed=True, publish=False
    )
    assert devlegate._state["execution_remote_head"] is None
    before = dict(devlegate._state)
    recorded_head = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
    (workspace.path / "foreign.txt").write_text("foreign\n")
    git(workspace.path, "add", "foreign.txt")
    git(workspace.path, "commit", "-m", "foreign remote")
    git(workspace.path, "push", "origin", f"HEAD:refs/heads/{workspace.branch}")
    git(workspace.path, "reset", "--hard", recorded_head)
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: pytest.fail("worker")
    )

    with pytest.raises(
        DevlegateError, match="bound execution remote generation changed"
    ):
        devlegate.retry("T-1")

    assert devlegate._state == before

def test_explicit_retry_rejects_worktree_advanced_after_execution_start(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_stranded_worker(
        devlegate, state, checkpointed=True, record_start=True
    )
    before = dict(devlegate._state)
    (workspace.path / "advanced.txt").write_text("advanced\n")
    git(workspace.path, "add", "advanced.txt")
    git(workspace.path, "commit", "-m", "advanced after start")
    calls = []
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(
        DevlegateError,
        match="local execution ref differs from independent generation receipt",
    ):
        devlegate.retry("T-1")

    assert devlegate._state == before
    assert calls == []

def test_publication_failure_remains_ambiguous_not_retryable(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "change.txt").write_text("checkpointed\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(
        devlegate,
        "_publish_execution_branch",
        lambda *_args: (_ for _ in ()).throw(
            DevlegateError("publication outcome is unknown")
        ),
    )

    with pytest.raises(DevlegateError, match="execution branch publication failed"):
        run_test_iteration(devlegate)

    assert devlegate._state["phase"] == "agent_running"
    assert devlegate._state["execution_stage"] == "publishing"
    assert devlegate._state.get("failed_executions", {}) == {}
    with pytest.raises(DevlegateError, match="publication outcome is unknown"):
        run_test_iteration(devlegate)
    assert devlegate._state["execution_stage"] == "publishing"
    with pytest.raises(DevlegateError, match="unsafe execution stage publishing"):
        devlegate.retry("T-1")

def test_explicit_retry_rejects_mismatched_agent_running_ticket(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_stranded_worker(devlegate, state)
    before = dict(devlegate._state)
    calls = []
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(DevlegateError, match="does not match"):
        devlegate.retry("T-2")

    assert devlegate._state == before
    assert calls == []

def test_explicit_retry_rejects_unsafe_agent_running_workspace(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    workspace, _control = persist_stranded_worker(devlegate, state)
    before = dict(devlegate._state)
    calls = []
    (workspace.path / "unsafe.txt").write_text("uncommitted dependency change\n")
    monkeypatch.setattr(
        ExecutionWorkspaceManager,
        "verify_submodules",
        lambda _manager, _workspace: (_ for _ in ()).throw(
            ExecutionWorkspaceError("submodule T is dirty")
        ),
    )
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with pytest.raises(DevlegateError, match="submodule T is dirty"):
        devlegate.retry("T-1")

    assert devlegate._state == before
    assert calls == []
    assert (
        workspace.path / "unsafe.txt"
    ).read_text() == "uncommitted dependency change\n"

def test_worker_ownership_scopes_published_failure_visibility(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    monkeypatch.setattr(
        engine._workers, "run",
        lambda *_args, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    metadata = dict(engine._state["failed_executions"]["T-1"])
    control = engine.control_worktree
    source = control / "kanban/todo/T-1.md"
    (control / "kanban/todo/T-2.md").write_bytes(source.read_bytes())
    git(control, "add", "-A")
    git(control, "commit", "-m", "queue new ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    engine._save_state("idle", execution_stage=None)
    persist_agent_running(engine, state, execution_id="new-worker", ticket_id="T-2")
    engine._save_state("agent_running", execution_stage="worker-running")
    source.rename(control / "kanban/backlog/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "defer old ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    report_store = ExecutionReportStore(control)
    report = report_store.read("T-1", metadata["execution_id"])

    for observed in (engine, Devlegate(config)):
        snapshot = observed.status_view()
        assert not snapshot.failed_executions
        assert snapshot.bound_ticket_id == "T-2"
        assert snapshot.execution_stage == "worker-running"
        assert snapshot.plan.action != "run-worker" or snapshot.plan.bound
        assert observed._retry_candidates() == ()
        assert observed._state["failed_executions"]["T-1"] == metadata
        assert report_store.read("T-1", metadata["execution_id"]) == report
    human = invoke(working, "status", config=config)
    structured = invoke(working, "status", "--json", config=config)
    # The prior-boot worker is uncertain to a standalone CLI observer.
    assert human.returncode == structured.returncode == 1
    assert "Failed executions" not in human.stdout
    assert "T-2" in human.stdout
    assert not json.loads(structured.stdout)["failed_executions"]

    # Matching unresolved intent must keep the warning current.
    engine._save_state(
        "agent_running", manual_retry_required={
            "ticket_id": "T-1", "execution_id": metadata["execution_id"],
            "generation": "old", "request_id": "pending",
        }
    )
    assert engine.status_view().failed_executions


def test_stale_failed_execution_remains_visible_but_not_retryable(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(devlegate) == 1

    current = devlegate._collect_status_attempt(allow_workflow_blocked=True)
    assert current.failed_executions[0].retryable

    control = next((state / "worktrees").glob("*/control"))
    (control / "kanban/todo/T-1.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Changed"\n---\nwork\n'
    )
    stale = devlegate._collect_status_attempt(allow_workflow_blocked=True)
    assert len(stale.failed_executions) == 1
    assert not stale.failed_executions[0].retryable
    assert "todo workflow changed" in (
        stale.failed_executions[0].nonretryable_reason or ""
    )
    text = devlegate._render_status_text(stale)
    assert "Retryable" in text
    assert "no" in text
    assert "todo workflow changed since the failure" in text
    assert stale.as_dict()["failed_executions"][0]["retryable"] is False
    assert devlegate._retry_candidates() == ()


@pytest.mark.parametrize("destination", ["todo", "backlog"])
def test_published_ticket_transition_supersedes_only_current_failure(
    tmp_path, monkeypatch, destination
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    monkeypatch.setattr(
        engine._workers, "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    metadata = dict(engine._state["failed_executions"]["T-1"])
    control = next((state / "worktrees").glob("*/control"))
    report_store = ExecutionReportStore(control)
    report = report_store.read("T-1", metadata["execution_id"])
    assert engine.status_view().failed_executions

    source = control / "kanban/todo/T-1.md"
    target_state = "backlog" if destination == "todo" else destination
    target = control / f"kanban/{target_state}/T-1.md"
    source.rename(target)
    git(control, "add", "-A")
    git(control, "commit", "-m", "transition ticket")
    if destination == "todo":
        target.rename(source)
        git(control, "add", "-A")
        git(control, "commit", "-m", "return ticket to todo")

    # An unpublished transition is not authoritative.
    assert engine.status_view().failed_executions
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    restarted = Devlegate(config)
    snapshot = restarted.status_view()
    assert not snapshot.failed_executions
    assert not snapshot.as_dict()["failed_executions"]
    assert "Failed executions" not in restarted._render_status_text(snapshot)
    assert restarted._state["failed_executions"]["T-1"] == metadata
    assert report_store.read("T-1", metadata["execution_id"]) == report
    if destination == "todo":
        monkeypatch.setattr(
            restarted._workers, "run",
            lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
        )
        assert run_test_iteration(restarted) == 1
        later = restarted.status_view()
        assert [failure.ticket_id for failure in later.failed_executions] == ["T-1"]
        assert restarted._state["failed_executions"]["T-1"]["execution_id"] != (
            metadata["execution_id"]
        )
        assert report_store.read("T-1", metadata["execution_id"]) == report
        human = invoke(working, "status", config=config)
        structured = invoke(working, "status", "--json", config=config)
        assert human.returncode == structured.returncode == 0
        assert "Failed executions" in human.stdout and "T-1" in human.stdout
        assert [f["id"] for f in json.loads(structured.stdout)[
            "failed_executions"
        ]] == ["T-1"]


def test_invalid_external_todo_deletion_keeps_failure_visible(tmp_path, monkeypatch):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    calls = []

    def worker(*_args, **_kwargs):
        calls.append(1)
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    metadata = dict(engine._state["failed_executions"]["T-1"])
    control = engine.control_worktree
    report_store = ExecutionReportStore(control)
    report = report_store.read("T-1", metadata["execution_id"])

    # Raw deletion is an invalid external edit, not a supported lifecycle move.
    (control / "kanban/todo/T-1.md").unlink()
    git(control, "add", "-A")
    git(control, "commit", "-m", "externally delete failed todo ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    for observed in (engine, Devlegate(config)):
        monkeypatch.setattr(observed._workers, "run", worker)
        snapshot = observed.status_view()
        assert [failure.ticket_id for failure in snapshot.failed_executions] == ["T-1"]
        assert not snapshot.failed_executions[0].retryable
        assert snapshot.plan.action != "run-worker"
        assert observed._retry_candidates() == ()
        with pytest.raises(DevlegateError, match="not currently retryable"):
            observed.retry("T-1")
        run_test_iteration(observed)
        assert observed._state["failed_executions"]["T-1"] == metadata
        assert report_store.read("T-1", metadata["execution_id"]) == report
    assert len(calls) == 1

    human = invoke(working, "status", config=config)
    structured = invoke(working, "status", "--json", config=config)
    assert human.returncode == structured.returncode == 0
    assert "Failed executions" in human.stdout and "T-1" in human.stdout
    failures = json.loads(structured.stdout)["failed_executions"]
    assert [failure["id"] for failure in failures] == ["T-1"]
    assert failures[0]["retryable"] is False


def test_uncertain_control_observation_keeps_deferred_failure_visible(
    tmp_path, monkeypatch
):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    monkeypatch.setattr(
        engine._workers, "run",
        lambda *_args, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    control = engine.control_worktree
    (control / "kanban/todo/T-1.md").rename(control / "kanban/backlog/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "defer ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    assert not engine.status_view().failed_executions

    dirty = control / "unpublished.txt"
    dirty.write_text("unpublished control work\n")
    assert engine.status_view().failed_executions
    dirty.unlink()
    remote_ref = "refs/remotes/origin/devlegate/control"
    published = git(control, "rev-parse", remote_ref).stdout.strip()
    git(control, "update-ref", remote_ref, f"{published}^")
    assert engine.status_view().failed_executions
    git(control, "update-ref", remote_ref, published)
    original_git = engine._git_runtime

    def unreadable_history(repo, *args, **kwargs):
        if args[0] == "rev-list":
            return subprocess.CompletedProcess(args, 1, "", "unreadable history")
        return original_git(repo, *args, **kwargs)

    monkeypatch.setattr(engine, "_git_runtime", unreadable_history)
    assert engine.status_view().failed_executions
    assert engine._retry_candidates() == ()


@pytest.mark.parametrize(
    "scenario", ["successor", "product-only", "rewrite", "divergent"]
)
def test_failed_generation_product_lineage_and_ticket_transition(
    tmp_path, monkeypatch, scenario
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    calls = []

    def worker(*_args, **_kwargs):
        calls.append(1)
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    metadata = dict(engine._state["failed_executions"]["T-1"])
    control = next((state / "worktrees").glob("*/control"))
    report_store = ExecutionReportStore(control)
    report = report_store.read("T-1", metadata["execution_id"])
    source = control / "kanban/todo/T-1.md"
    deferred = control / "kanban/backlog/T-1.md"
    original = source.read_bytes()
    if scenario != "product-only":
        source.rename(deferred)
        git(control, "add", "-A")
        git(control, "commit", "-m", "defer ticket")
        git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    (working / "integrated.txt").write_text("another ticket integrated\n")
    git(working, "add", "integrated.txt")
    git(working, "commit", "-m", "integrate another ticket")
    if scenario == "rewrite":
        tree = git(working, "rev-parse", "HEAD^{tree}").stdout.strip()
        unrelated = git(
            working, "commit-tree", tree, "-m", "rewritten product"
        ).stdout.strip()
        git(working, "reset", "--hard", unrelated)
        git(working, "push", "--force", "origin", "HEAD")
    elif scenario != "divergent":
        git(working, "push", "origin", "HEAD")

    if scenario != "product-only":
        deferred.rename(source)
        assert source.read_bytes() == original
        git(control, "add", "-A")
        git(control, "commit", "-m", "requeue ticket")
        git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    restarted = Devlegate(config)
    monkeypatch.setattr(restarted._workers, "run", worker)
    snapshot = restarted.status_view()
    assert restarted._retry_candidates() == ()
    assert report_store.read("T-1", metadata["execution_id"]) == report
    assert restarted._state["failed_executions"]["T-1"] == metadata
    if scenario == "successor":
        assert not snapshot.failed_executions
        assert snapshot.plan.action == "run-worker"
        # The old execution branch is retained at the old base. Admission must
        # create a distinct generation without resetting that historical ref.
        with pytest.raises(DevlegateError, match="execution branch .* unrelated"):
            run_test_iteration(restarted)
        assert len(calls) == 1
        assert restarted._state["execution_id"] != metadata["execution_id"]
        assert restarted._state["execution_base_head"] == git(
            working, "rev-parse", "HEAD"
        ).stdout.strip()
        assert report_store.read("T-1", metadata["execution_id"]) == report
        assert restarted._state["failed_executions"]["T-1"] == metadata
    else:
        if scenario == "product-only":
            assert snapshot.failed_executions
            assert not snapshot.failed_executions[0].retryable
        else:
            assert not snapshot.failed_executions
        assert snapshot.plan.action != "run-worker"
        run_test_iteration(restarted)
        assert len(calls) == 1
        assert restarted._state["failed_executions"]["T-1"] == metadata


def test_side_branch_deletion_and_divergent_remote_do_not_supersede_failure(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    monkeypatch.setattr(
        engine._workers, "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    control = next((state / "worktrees").glob("*/control"))
    base = git(control, "rev-parse", "HEAD").stdout.strip()
    # The side branch deletes the ticket, but the merge retains the mainline copy.
    git(control, "checkout", "-b", "side-delete")
    (control / "kanban/todo/T-1.md").unlink()
    git(control, "add", "-A")
    git(control, "commit", "-m", "side deletion")
    git(control, "checkout", "devlegate/control")
    (control / "mainline.txt").write_text("mainline\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "mainline change")
    git(control, "merge", "--no-commit", "--no-ff", "side-delete")
    git(control, "restore", "--source=HEAD", "--staged", "--worktree",
        "kanban/todo/T-1.md")
    git(control, "commit", "-m", "merge retaining ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    assert engine.status_view().failed_executions

    # Publish a different descendant of the original base and fetch it without
    # reconciling the local checkout. Neither side proves an authoritative view.
    publisher = tmp_path / "publisher-divergent"
    remote = git(working, "remote", "get-url", "origin").stdout.strip()
    git(tmp_path, "clone", remote, str(publisher))
    git(publisher, "checkout", "-b", "divergent", base)
    (publisher / "kanban/todo/T-1.md").unlink()
    git(publisher, "add", "-A")
    git(publisher, "commit", "-m", "divergent deletion")
    git(publisher, "push", "--force", "origin", "HEAD:refs/heads/devlegate/control")
    git(control, "fetch", "origin", "devlegate/control")
    assert engine.status_view().failed_executions
    human = invoke(working, "status", config=config)
    structured = invoke(working, "status", "--json", config=config)
    assert human.returncode == structured.returncode == 0
    assert "Failed executions" in human.stdout and "T-1" in human.stdout
    assert json.loads(structured.stdout)["failed_executions"][0]["id"] == "T-1"


@pytest.mark.parametrize("change", ["unrelated", "edited", "recreated"])
def test_changed_control_without_immutable_transition_stays_blocked(
    tmp_path, monkeypatch, change
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    calls = []

    def worker(*_args, **_kwargs):
        calls.append(1)
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    metadata = dict(engine._state["failed_executions"]["T-1"])
    control = next((state / "worktrees").glob("*/control"))
    source = control / "kanban/todo/T-1.md"
    if change == "edited":
        target = control / "kanban/backlog/T-1.md"
        source.rename(target)
        git(control, "add", "-A")
        git(control, "commit", "-m", "defer ticket")
        target.rename(source)
        source.write_text(source.read_text() + "edited\n")
    elif change == "recreated":
        # An external deletion/recreation does not prove continuous identity.
        original = source.read_bytes()
        source.unlink()
        git(control, "add", "-A")
        git(control, "commit", "-m", "remove ticket")
        source.write_bytes(original)
    else:
        (control / "unrelated.txt").write_text("unrelated\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "update control")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    for _ in range(2):
        restarted = Devlegate(config)
        monkeypatch.setattr(restarted._workers, "run", worker)
        snapshot = restarted.status_view()
        assert snapshot.plan.action == "none"
        assert "failed execution" in snapshot.plan.reason
        if change == "edited":
            assert not snapshot.failed_executions
        else:
            assert snapshot.failed_executions[0].nonretryable_reason
        assert restarted._retry_candidates() == ()
        run_test_iteration(restarted)
        assert restarted._state["failed_executions"]["T-1"] == metadata
    assert len(calls) == 1

def test_clean_local_product_advance_invalidates_retry(tmp_path, monkeypatch):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = 0

    def worker(_workspace, _prompt, **_kwargs):
        nonlocal calls
        calls += 1
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    (working / "local.txt").write_text("local advance\n")
    git(working, "add", "local.txt")
    git(working, "commit", "-m", "local advance")

    snapshot = devlegate._collect_status_attempt(allow_workflow_blocked=True)
    failure = snapshot.failed_executions[0]
    assert not failure.retryable
    assert "product HEAD changed" in (failure.nonretryable_reason or "")
    assert devlegate._retry_candidates() == ()
    with pytest.raises(DevlegateError, match="not currently retryable"):
        devlegate.retry("T-1")
    assert calls == 1

def test_dirty_product_blocks_current_retryability(tmp_path, monkeypatch):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(devlegate) == 1
    (working / "dirty.txt").write_text("uncommitted\n")

    snapshot = devlegate._collect_status_attempt(allow_workflow_blocked=True)
    failure = snapshot.failed_executions[0]
    assert not failure.retryable
    assert failure.nonretryable_reason == "code or control working tree is dirty"
    assert devlegate._retry_candidates() == ()

@pytest.mark.parametrize(
    ("barrier_state", "expected_action"),
    (("review", "none"), ("accepted", "integrate")),
)
def test_retry_cannot_bypass_serial_barrier(
    tmp_path, monkeypatch, barrier_state, expected_action
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = 0

    def worker(_workspace, _prompt, **_kwargs):
        nonlocal calls
        calls += 1
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    control = next((state / "worktrees").glob("*/control"))
    (control / f"kanban/{barrier_state}/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Barrier"\n---\nbarrier\n'
    )
    git(control, "add", ".")
    git(control, "commit", "-m", f"add {barrier_state} barrier")
    metadata = dict(devlegate._state["failed_executions"]["T-1"])
    metadata["control_head"] = git(control, "rev-parse", "HEAD").stdout.strip()
    devlegate._save_state(
        "idle",
        failed_executions={"T-1": metadata},
    )

    snapshot = devlegate._collect_status_attempt(allow_workflow_blocked=True)
    assert snapshot.plan.action == expected_action
    assert not snapshot.failed_executions[0].retryable
    assert devlegate._retry_candidates() == ()
    product_head = git(working, "rev-parse", "HEAD").stdout.strip()
    with pytest.raises(DevlegateError, match="not currently retryable"):
        devlegate.retry("T-1")
    assert calls == 1
    assert git(working, "rev-parse", "HEAD").stdout.strip() == product_head
    assert (control / f"kanban/{barrier_state}/T-2.md").exists()

def test_retry_cannot_replace_persisted_bound_execution(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = 0

    def worker(_workspace, _prompt, **_kwargs):
        nonlocal calls
        calls += 1
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    persisted = dict(devlegate._state)
    devlegate._save_state(
        "agent_pending",
        local_head=persisted["local_head"],
        remote_head=persisted["remote_head"],
        changed_paths=persisted["changed_paths"],
        control_head=persisted["control_head"],
        selected_ticket_id="T-1",
        selected_ticket_body="work\n",
        execution_ticket_id="T-1",
        execution_base_head=persisted["execution_base_head"],
        execution_control_head=persisted["execution_control_head"],
        execution_branch=persisted["execution_branch"],
        execution_path=persisted["execution_path"],
        execution_id=persisted["execution_id"],
        execution_remote_head=persisted["execution_remote_head"],
    )

    with pytest.raises(DevlegateError, match="not currently retryable"):
        devlegate.retry("T-1")
    assert calls == 1
    assert devlegate._state["phase"] == "agent_pending"

@pytest.mark.parametrize(
    ("outcome", "remaining", "questions"),
    [
        ("completed", (), ()),
        ("incomplete", ("finish",), ()),
        ("blocked", (), ("Which API?",)),
    ],
)
def test_every_valid_worker_claim_enters_review_with_claim_fields(
    tmp_path, monkeypatch, outcome, remaining, questions
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(_workspace, _prompt, **_kwargs):
        return WorkerRunResult(
            0,
            None,
            WorkerClaim(outcome, "semantic result", remaining, questions),
            None,
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0

    control = next((state / "worktrees").glob("*/control"))
    assert (control / "kanban/review/T-1.md").is_file()
    payload = json.loads(next((control / "executions/T-1").glob("*.json")).read_text())
    assert payload["conclusion"] == outcome
    assert payload["remaining"] == list(remaining)
    assert payload["questions"] == list(questions)

def test_branch_exists_worktree_missing_resumes_from_branch(tmp_path):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    assert invoke(working, "--once", config=config).returncode == 1
    execution = next((state / "worktrees").glob("*/work/T-1"))
    checkpoint = git(execution, "rev-parse", "HEAD").stdout.strip()
    shutil.rmtree(execution)
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )

    resumed = manager.prepare(checkpoint)

    assert resumed.path == execution
    assert resumed.head == checkpoint

def test_operator_recovery_requires_exact_observed_head_and_preserves_identity(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    _persist_pending_execution(
        devlegate, state, workspace, base, "current", start_head="f" * 40
    )
    old_head = workspace.head

    with pytest.raises(DevlegateError, match="authorized HEAD"):
        devlegate._validate_recover_admission("T-1", "current", "0" * 40)
    assert git(working, "rev-parse", "devlegate/work/T-1").stdout.strip() == old_head

    devlegate._recover_unsafe_bound_execution_workspace("T-1", "current", old_head)
    assert git(working, "rev-parse", "devlegate/work/T-1").stdout.strip() == base
    assert (
        git(
            working,
            "rev-parse",
            "refs/devlegate/recovery/operator/T-1/current",
        ).stdout.strip()
        == old_head
    )

def test_legacy_operator_recovery_does_not_invent_generation_for_worker_launch(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    old_base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(old_base)
    git(workspace.path, "config", "user.email", "test@example.com")
    git(workspace.path, "config", "user.name", "Test User")
    (workspace.path / "old.txt").write_text("old\n")
    git(workspace.path, "add", "old.txt")
    git(workspace.path, "commit", "-m", "old generation")
    old_head = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
    git(workspace.path, "push", "origin", f"{old_head}:refs/heads/{workspace.branch}")

    control = next((state / "worktrees").glob("*/control"))
    _write_prior_execution_receipt(
        control,
        execution_id="old-generation",
        base=old_base,
        path=workspace.path,
        head=old_head,
    )
    git(control, "add", "executions/T-1")
    git(control, "commit", "-m", "retain prior execution receipt")
    git(control, "push", "origin", "devlegate/control")
    (working / "new.txt").write_text("new\n")
    git(working, "add", "new.txt")
    git(working, "commit", "-m", "new admitted base")
    new_base = git(working, "rev-parse", "HEAD").stdout.strip()
    git(working, "push", "origin", "HEAD:main")

    devlegate = Devlegate(config)
    _persist_pending_execution(
        devlegate, state, workspace, new_base, "current", start_head=old_head
    )
    devlegate._save_state("agent_pending", execution_remote_head=old_head)
    assert devlegate.status_view().plan.action == "blocked"

    devlegate._recover_unsafe_bound_execution_workspace("T-1", "current", old_head)

    assert devlegate._state["execution_id"] == "current"
    assert devlegate._state["execution_remote_head"] == new_base
    assert "execution_stage" not in devlegate._state
    assert "execution_start_head" not in devlegate._state
    assert devlegate.status_view().plan.action == "run-worker"

    worker_ids = []

    def worker(recovered_workspace, _prompt, **_kwargs):
        worker_ids.append(devlegate._state["execution_id"])
        (recovered_workspace.path / "new.txt").write_text("worker\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(
        devlegate,
        "_sync_control",
        lambda: (git(control, "rev-parse", "HEAD").stdout.strip(),) * 2,
    )

    with pytest.raises(DevlegateError, match="no current generation authority"):
        run_test_iteration(devlegate)
    assert worker_ids == []
    execution_remote = git(
        working, "ls-remote", "origin", f"refs/heads/{manager.branch}"
    ).stdout.split()[0]
    assert execution_remote == new_base
    assert git(manager.path, "rev-parse", "HEAD").stdout.strip() == new_base
    assert devlegate._state.get("execution_resource_binding") is None


def test_pending_rework_transfer_missing_binding_refuses_before_effects(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    (workspace.path / "old.txt").write_text("old\n")
    git(workspace.path, "add", "old.txt")
    git(workspace.path, "commit", "-m", "old generation")
    checkpoint = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
    _persist_pending_execution(devlegate, state, workspace, base, "current")
    control_head = devlegate._state["execution_control_head"]
    devlegate._save_state(
        "agent_pending",
        execution_resource_binding=None,
        rework_provenance={
            "previous_execution_id": "old-generation",
            "previous_report_checkpoint": checkpoint,
            "previous_control_head": control_head,
            "previous_base_head": base,
            "admitted_base_head": base,
            "admitted_control_head": control_head,
            "review": {
                "content": "rework\n",
                "path": "reviews/T-1/old-generation.md",
                "publication": control_head,
                "transition": [control_head],
                "sha256": hashlib.sha256(b"rework\n").hexdigest(),
            },
        },
        transfer_progress={
            "conflict": {
                "path": str(workspace.path),
                "step": 0,
                "source_commit": checkpoint,
                "source_subject": "old generation",
                "source_files": ["old.txt"],
                "unmerged": ["100644 " + "a" * 40 + " 1\told.txt"],
                "identity": {
                    "owner": "current",
                    "ticket": "T-1",
                    "source_generation": "a" * 64,
                    "target_generation": "b" * 64,
                    "original_base": base,
                    "checkpoint": checkpoint,
                    "target": base,
                    "attempt": 1,
                },
            }
        },
    )
    before = state_payload(state)

    def forbidden_fetch(*_args, **_kwargs):
        raise AssertionError("fetch reached")

    def forbidden_save(*_args, **_kwargs):
        raise AssertionError("state written")

    monkeypatch.setattr(runtime_module, "fetch_ref", forbidden_fetch)
    monkeypatch.setattr(runtime_module.ServiceEngine, "_save_state", forbidden_save)
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: pytest.fail("worker")
    )

    with pytest.raises(DevlegateError, match="no current generation authority"):
        run_test_iteration(devlegate)
    assert state_payload(state) == before

@pytest.mark.parametrize("diverged", [False, True])
def test_operator_recovery_replays_local_pin_before_remote_evidence(
    tmp_path, monkeypatch, diverged
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    (workspace.path / "old.txt").write_text("old\n")
    git(workspace.path, "add", "old.txt")
    git(workspace.path, "commit", "-m", "old generation")
    observed = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
    git(workspace.path, "push", "origin", f"{observed}:refs/heads/{workspace.branch}")
    engine = Devlegate(config)
    _persist_pending_execution(
        engine, state, workspace, base, "current", start_head=observed
    )
    engine._save_state(
        "agent_pending",
        operator_recovery={
            "ticket_id": "T-1", "execution_id": "current", "observed_head": observed
        },
    )
    evidence = "refs/devlegate/recovery/operator/T-1/current"

    def crash(_branch):
        raise RuntimeError("after local pin")

    monkeypatch.setattr(engine, "_execution_remote_head", crash)
    with pytest.raises(RuntimeError, match="after local pin"):
        engine._recover_unsafe_bound_execution_workspace("T-1", "current", observed)
    assert git(working, "rev-parse", evidence).stdout.strip() == observed
    assert not git(working, "ls-remote", "origin", evidence).stdout.strip()
    if diverged:
        git(working, "push", "origin", f"{base}:{evidence}")

    restarted = Devlegate(config)
    if diverged:
        with pytest.raises(
            DevlegateError, match="remote recovery evidence has conflicting"
        ):
            restarted._recover_unsafe_bound_execution_workspace(
                "T-1", "current", observed
            )
        assert git(working, "ls-remote", "origin", evidence).stdout.split()[0] == base
        remote_branch = git(
            working, "ls-remote", "origin", f"refs/heads/{workspace.branch}"
        ).stdout.split()[0]
        assert remote_branch == observed
    else:
        restarted._recover_unsafe_bound_execution_workspace("T-1", "current", observed)
        remote_evidence = git(
            working, "ls-remote", "origin", evidence
        ).stdout.split()[0]
        assert remote_evidence == observed
        assert restarted._state["execution_id"] == "current"
        assert "operator_recovery" not in restarted._state
        assert restarted.status_view().plan.action == "run-worker"


def test_operator_recovery_replays_after_local_reconstruction_boundary(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    _persist_pending_execution(
        devlegate, state, workspace, base, "current", start_head="f" * 40
    )
    observed = workspace.head
    devlegate._save_state(
        "agent_pending",
        operator_recovery={
            "ticket_id": "T-1",
            "execution_id": "current",
            "observed_head": observed,
        },
    )
    original_prepare = ExecutionWorkspaceManager.prepare

    def crash_after_reconstruction(self, planned_base):
        original_prepare(self, planned_base)
        raise RuntimeError("simulated recovery crash")

    monkeypatch.setattr(
        ExecutionWorkspaceManager, "prepare", crash_after_reconstruction
    )
    with pytest.raises(RuntimeError, match="simulated recovery crash"):
        devlegate.run_iteration()

    assert git(working, "rev-parse", workspace.branch).stdout.strip() == base
    assert devlegate._state["operator_recovery"]["observed_head"] == observed

    restarted = Devlegate(config)
    assert restarted._state["execution_id"] == "current"
    monkeypatch.setattr(ExecutionWorkspaceManager, "prepare", original_prepare)
    assert run_test_iteration(restarted) == 0
    assert restarted._state["phase"] == "agent_pending"
    assert "operator_recovery" not in restarted._state
    assert restarted.status_view().plan.action == "run-worker"

@pytest.mark.parametrize(
    ("ticket_id", "execution_id", "observed_head", "expected_error"),
    [
        ("wrong-ticket", "current", "old", "requested ticket"),
        ("T-1", "wrong-execution", "old", "requested execution"),
        ("T-1", "current", "0" * 40, "authorized HEAD"),
    ],
)
def test_public_recover_owner_admission_is_identity_bound(
    tmp_path,
    monkeypatch,
    ticket_id,
    execution_id,
    observed_head,
    expected_error,
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    _persist_pending_execution(
        devlegate, state, workspace, base, "current", start_head="f" * 40
    )
    errors = []

    def submit():
        try:
            devlegate.submit_recover(
                ticket_id, execution_id, observed_head, request_id="recover-boundary"
            )
        except DevlegateError as error:
            errors.append(error)

    thread = threading.Thread(target=submit)
    thread.start()
    deadline = time.monotonic() + 2
    while (
        not devlegate._operator_command_pending()
        and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    command = devlegate._take_operator_command()
    assert command is not None
    with pytest.raises(DevlegateError, match=expected_error):
        devlegate._admit_operator_command(command)
    thread.join(timeout=2)
    assert len(errors) == 1

def test_automatic_repair_cannot_transfer_unbound_historical_resources(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    old_base = git(working, "rev-parse", "HEAD").stdout.strip()
    root = state / "worktrees" / next(state.glob("worktrees/*")).name
    manager = ExecutionWorkspaceManager(working, root, "T-1")
    workspace = manager.prepare(old_base)
    git(workspace.path, "config", "user.email", "test@example.com")
    git(workspace.path, "config", "user.name", "Test User")
    (workspace.path / "old.txt").write_text("old\n")
    git(workspace.path, "add", "old.txt")
    git(workspace.path, "commit", "-m", "old generation")
    old_head = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
    control = next((state / "worktrees").glob("*/control"))
    _write_prior_execution_receipt(
        control,
        execution_id="old-generation",
        base=old_base,
        path=workspace.path,
        head=old_head,
    )
    git(control, "add", "executions/T-1")
    git(control, "commit", "-m", "retain prior execution receipt")
    git(control, "push", "origin", "devlegate/control")
    (working / "new.txt").write_text("new\n")
    git(working, "add", "new.txt")
    git(working, "commit", "-m", "new admitted base")
    new_base = git(working, "rev-parse", "HEAD").stdout.strip()
    git(working, "push", "origin", "HEAD:main")
    devlegate = Devlegate(config)
    _persist_pending_execution(
        devlegate, state, workspace, new_base, "current", start_head=new_base
    )
    calls = []

    def worker(_workspace, _prompt, **_kwargs):
        calls.append(devlegate._state["execution_id"])
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    monkeypatch.setattr(
        devlegate,
        "_sync_control",
        lambda: (git(control, "rev-parse", "HEAD").stdout.strip(),) * 2,
    )

    before_reports = {
        path.name: path.read_bytes() for path in (control / "executions/T-1").glob("*")
    }
    with pytest.raises(DevlegateError, match="no current generation authority"):
        run_test_iteration(devlegate)
    assert calls == []
    assert devlegate._state["execution_id"] == "current"
    assert git(workspace.path, "rev-parse", "HEAD").stdout.strip() == old_head
    assert (workspace.path / "old.txt").read_text() == "old\n"
    assert {
        path.name: path.read_bytes() for path in (control / "executions/T-1").glob("*")
    } == before_reports

@pytest.mark.parametrize("boundary", ["evidence", "remote", "normalization"])
def test_operator_recovery_replays_each_durable_prefix(
    tmp_path, monkeypatch, boundary
):
    (
        working,
        config,
        state,
        devlegate,
        manager,
        old_head,
        base,
    ) = _operator_recovery_fixture(tmp_path, monkeypatch, remote=boundary == "remote")
    real_git = runtime._git
    crashed = False

    def crash_after_effect(repo, *args, **kwargs):
        nonlocal crashed
        result = real_git(repo, *args, **kwargs)
        if not crashed and (
            (boundary == "evidence" and args[:2] == (
                "update-ref",
                "refs/devlegate/recovery/operator/T-1/current",
            ))
            or (
                boundary == "remote"
                and any(
                    str(argument).startswith("--force-with-lease") for argument in args
                )
            )
        ):
            crashed = True
            raise RuntimeError("simulated recovery crash")
        return result

    monkeypatch.setattr(runtime, "_git", crash_after_effect)
    if boundary == "normalization":
        original_save = devlegate._save_state

        def crash_after_normalization(phase, **kwargs):
            result = original_save(phase, **kwargs)
            if kwargs.get("clear_pre_worker_generation"):
                raise RuntimeError("simulated recovery crash")
            return result

        monkeypatch.setattr(devlegate, "_save_state", crash_after_normalization)

    with pytest.raises(RuntimeError, match="simulated recovery crash"):
        devlegate.run_iteration()
    assert crashed or boundary in {"remote", "normalization"}

    restarted = Devlegate(config)
    assert restarted._state["execution_id"] == "current"
    monkeypatch.setattr(runtime, "_git", real_git)
    if boundary != "normalization":
        run_test_iteration(restarted)

    assert git(working, "rev-parse", manager.branch).stdout.strip() == base
    assert (
        git(
            working,
            "rev-parse",
            "refs/devlegate/recovery/operator/T-1/current",
        ).stdout.strip()
        == old_head
    )
    assert restarted._state["execution_id"] == "current"
    assert "operator_recovery" not in restarted._state
    assert (
        restarted._inspect_bound_execution_workspace(restarted._state).classification
        == "REUSABLE"
    )

def test_operator_recovery_rejects_remote_drift_after_observation(
    tmp_path, monkeypatch
):
    (
        working,
        _config,
        _state,
        devlegate,
        manager,
        old_head,
        base,
    ) = _operator_recovery_fixture(tmp_path, monkeypatch, remote=True)
    drift_path = tmp_path / "drift-worktree"
    git(working, "worktree", "add", "--detach", drift_path, base)
    git(drift_path, "config", "user.email", "test@example.com")
    git(drift_path, "config", "user.name", "Test User")
    (drift_path / "drift.txt").write_text("drift\n")
    git(drift_path, "add", "drift.txt")
    git(drift_path, "commit", "-m", "unexpected remote generation")
    drift_head = git(drift_path, "rev-parse", "HEAD").stdout.strip()
    git(working, "worktree", "remove", "--force", drift_path)
    observed = 0
    real_observe = devlegate._execution_remote_head

    def drift_after_observe(branch):
        nonlocal observed
        value = real_observe(branch)
        if branch == manager.branch:
            observed += 1
        if branch == manager.branch and observed == 2:
            git(
                working,
                "push",
                "--force",
                "origin",
                f"{drift_head}:refs/heads/{branch}",
            )
        return value

    monkeypatch.setattr(devlegate, "_execution_remote_head", drift_after_observe)
    with pytest.raises(DevlegateError, match="changed before recovery CAS"):
        devlegate.run_iteration()

    remote = git(
        working, "ls-remote", "origin", f"refs/heads/{manager.branch}"
    ).stdout.split()[0]
    assert remote == drift_head
    assert (
        git(
            working,
            "rev-parse",
            "refs/devlegate/recovery/operator/T-1/current",
        ).stdout.strip()
        == old_head
    )
    assert devlegate._state["execution_id"] == "current"
    assert devlegate._state["execution_base_head"] == base
    assert devlegate._state.get("execution_remote_head") != drift_head

    monkeypatch.setattr(devlegate, "_execution_remote_head", real_observe)
    with pytest.raises(DevlegateError, match="conflicting identity"):
        devlegate._recover_unsafe_bound_execution_workspace(
            "T-1", "current", old_head
        )
    assert devlegate._state.get("execution_remote_head") != drift_head

def _wait_for_published_recovery(service):
    """Recovery admission and durable normalization precede view publication."""
    latest = {}

    def resumed():
        result = service.cli("status", "--json")
        latest["status"] = {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        try:
            status = json.loads(latest["status"]["stdout"])
            plan = status["plan"]
        except (ValueError, TypeError, KeyError):
            return False
        return (
            latest["status"]["returncode"] in {0, 1}
            and plan.get("action") == "run-worker"
            and plan.get("bound") is True
            and (plan.get("ticket") or {}).get("id") == "T-1"
            and status.get("execution", {}).get("phase") == "agent_pending"
            and status["execution"].get("execution_id") == "current"
            and status["execution"].get("bound_ticket") == "T-1"
            and status["execution"].get("state") == "preparing"
            and status.get("service", {}).get("state") == "running"
        )

    try:
        service.wait_for(resumed)
    except AssertionError as error:
        raise AssertionError(
            f"recovery did not publish a coherent resumed plan/status; "
            f"last CLI views (including action/reason): {latest!r}\n{error}"
        ) from error


@pytest.mark.parametrize("outcome", ["settled", "blocked", "unavailable", "incoherent"])
def test_published_recovery_wait_requires_coherent_admission(outcome):
    blocked = {"action": "blocked", "reason": "workspace identity cannot be proven"}
    runnable = {
        "action": "run-worker",
        "reason": "resume bound pending execution",
        "bound": True,
        "ticket": {"id": "T-1"},
    }

    class PublishedViews:
        attempts = 0

        def cli(self, command, _json):
            plan = runnable if self.attempts > 1 else blocked
            if outcome == "blocked":
                plan = blocked
            if outcome == "unavailable":
                return subprocess.CompletedProcess(
                    [], 1, "", "service plan view is not ready"
                )
            value = {
                "plan": blocked if outcome == "incoherent" else plan,
                "execution": {
                    "phase": "agent_pending",
                    "execution_id": "current",
                    "bound_ticket": "T-1",
                    "state": "recovery-required" if plan == blocked else "preparing",
                },
                "service": {"state": "running"},
            }
            return subprocess.CompletedProcess([], 0, json.dumps(value), "")

        def wait_for(self, predicate):
            # Deterministic bounded sampling: first stale, then settled (or
            # persistently refused/unavailable/incoherent). No elapsed-time race.
            for self.attempts in range(1, 4):
                if predicate():
                    return
            raise AssertionError("bounded wait expired")

    service = PublishedViews()
    if outcome == "settled":
        _wait_for_published_recovery(service)
        assert service.attempts == 2
    else:
        with pytest.raises(AssertionError) as caught:
            _wait_for_published_recovery(service)
        diagnostic = str(caught.value)
        assert "last CLI views" in diagnostic
        assert "bounded wait expired" in diagnostic
        if outcome == "unavailable":
            assert "service plan view is not ready" in diagnostic
        else:
            assert "blocked" in diagnostic
            assert "workspace identity cannot be proven" in diagnostic


def test_live_service_keeps_unsafe_recovery_authority_reachable(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    _persist_pending_execution(
        devlegate, state, workspace, base, "current", start_head="f" * 40
    )
    observed = workspace.head

    with LiveService(working, config) as service:
        service.wait_ready()
        service.wait_for(
            lambda: json.loads(service.cli("status", "--json").stdout)["execution"][
                "state"
            ] == "recovery-required"
        )
        assert service.process is not None and service.process.poll() is None
        status = service.cli("status", "--json")
        assert status.returncode in {0, 1}
        status_payload = json.loads(status.stdout)
        assert status_payload["execution"]["phase"] == "agent_pending"
        assert status_payload["service"]["state"] == "running"
        assert status_payload["execution"]["state"] == "recovery-required"
        assert status_payload["plan"]["action"] == "blocked", status.stdout
        recovered = None

        def admit_recovery():
            nonlocal recovered
            recovered = service.cli(
                "recover", "T-1", "current", "--observed-head", observed
            )
            # The initial published blocked view can precede the first
            # scheduler iteration. Only an explicit non-admission is safe to
            # resubmit; never retry an admitted or refused recovery effect.
            if (
                recovered.returncode == 1
                and recovered.stderr.strip() == "devlegate: service error: "
                "service busy; mutable request was not admitted"
            ):
                return False
            assert recovered.returncode == 0, recovered
            assert "recovery accepted: T-1" in recovered.stdout, recovered
            return True

        try:
            service.wait_for(admit_recovery)
        except AssertionError as error:
            raise AssertionError(
                f"recovery admission failed; last CLI result: {recovered!r}\n{error}"
            ) from error
        # SQLite normalization is not a publication barrier: the owner may
        # still be recovering, or released but collecting its next snapshot.
        _wait_for_published_recovery(service)
        payload = state_payload(state)
        assert "operator_recovery" not in payload
        assert payload["execution_id"] == "current"
        assert payload["phase"] == "agent_pending"
        assert payload.get("worker_identity") is None
        assert service.process is not None and service.process.poll() is None


@pytest.mark.parametrize("refused", [False, True])
def test_recovery_owner_publishes_after_admission_and_release(
    tmp_path, monkeypatch, refused
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    workspace = manager.prepare(base)
    _persist_pending_execution(
        devlegate, state, workspace, base, "current", start_head="f" * 40
    )
    old_plan = devlegate.status_view().plan
    assert old_plan.action == "blocked", old_plan
    command = runtime.OperatorCommand(
        request_id="publication-boundary",
        method="recover",
        fingerprint=runtime._recover_request_fingerprint("T-1", "current", base),
        ticket_id="T-1",
        execution_id="current",
        onto=base,
    )
    devlegate._operator_command = command
    boundaries = []
    real_dispatch = devlegate._dispatch_operator_command
    real_release = devlegate._release_operator_command
    real_save = devlegate._save_state

    def assert_old_view(boundary):
        before = state_payload(state)
        assert devlegate.published_status_payload()["plan"] == old_plan.as_dict()
        assert state_payload(state) == before  # Published reads never repair.
        boundaries.append(boundary)

    def dispatch(admitted, stop):
        assert admitted.admission_event.is_set()
        assert admitted.admission_error is None
        assert_old_view("admitted")
        if refused:
            # Drift after successful admission must still refuse the reset.
            (workspace.path / "unowned.txt").write_text("must survive\n")
        return real_dispatch(admitted, stop)

    def save(phase, **kwargs):
        result = real_save(phase, **kwargs)
        if kwargs.get("clear_operator_recovery"):
            assert devlegate._operator_active
            assert "operator_recovery" not in state_payload(state)
            assert_old_view("normalized-but-active")
        return result

    def release():
        real_release()
        assert not devlegate._operator_active
        assert_old_view("released-before-publication")

    monkeypatch.setattr(devlegate, "_dispatch_operator_command", dispatch)
    monkeypatch.setattr(devlegate, "_save_state", save)
    monkeypatch.setattr(devlegate, "_release_operator_command", release)
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_a, **_kw: pytest.fail("premature worker")
    )
    assert devlegate._run_polling(once=True) == (1 if refused else 0)
    plan = devlegate.published_status_payload()["plan"]
    assert boundaries == (
        ["admitted", "released-before-publication"] if refused else
        ["admitted", "normalized-but-active", "released-before-publication"]
    )
    if refused:
        assert plan["action"] == "blocked", plan
        assert "not clean" in devlegate._iteration_diagnostic
        assert (workspace.path / "unowned.txt").read_text() == "must survive\n"
        assert devlegate._state.get("operator_recovery") is not None
        assert devlegate._state["execution_start_head"] == "f" * 40
    else:
        assert plan["action"] == "run-worker", plan
        assert "operator_recovery" not in devlegate._state
    assert devlegate._state["execution_id"] == "current"
    assert devlegate._state["phase"] == "agent_pending"
    assert devlegate._state.get("worker_identity") is None
    assert git(workspace.path, "rev-parse", "HEAD").stdout.strip() == base
