# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Candidate publication through actual owner admission, checkpoint and SQLite CAS."""

import json

import pytest
from _control_support import Devlegate, control_fixture, git, invoke
from runtime_helpers import run_test_iteration
from test_exact_product_delivery import accepted_execution
from test_rework_handoff import advance_product, publish_rework

import devlegate.checkpoint_candidate as candidate_git
from devlegate.execution_result import ExecutionReportStore
from devlegate.worker_egress import WorkerClaim, WorkerRunResult


class OwnerLoss(BaseException):
    pass


def owner_fixture(tmp_path, monkeypatch, *, zero=False):
    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        if not zero:
            (workspace.path / "implementation.txt").write_text("exact H\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "candidate implementation", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    return owner, config


def read_report(owner):
    return ExecutionReportStore(owner.control_worktree).read(
        "T-1", owner._state["execution_id"],
    )


@pytest.mark.parametrize("zero", [False, True])
def test_owner_commits_exact_reviewable_source(tmp_path, monkeypatch, zero):
    owner, _config = owner_fixture(tmp_path, monkeypatch, zero=zero)
    assert run_test_iteration(owner) == 0
    report = read_report(owner)
    source = owner._runtime_store.execution_source(report.execution_id)
    assert (source.checkpoint, source.effective_base) == (
        report.workspace_head, report.code_base_head,
    )
    assert report.publication_remote == git(
        owner.repo, "remote", "get-url", "origin",
    ).stdout.strip()
    ref = ("refs/heads/main" if zero else
           f"refs/heads/devlegate/candidate/T-1/{report.execution_id}")
    assert report.publication_ref == ref
    assert git(owner.repo, "ls-remote", "origin", ref).stdout.split()[0] == (
        report.workspace_head
    )
    # An independent reader needs only the actual committed report and endpoint.
    committed = json.loads(git(
        owner.control_worktree, "show",
        f"HEAD:executions/T-1/{report.execution_id}.json",
    ).stdout)
    assert committed["publication_ref"] == ref
    assert committed["publication_remote"] == report.publication_remote
    assert committed["workspace_head"] == report.workspace_head
    assert git(owner.repo, "ls-remote", "origin", "refs/heads/devlegate/work/*",
               "refs/devlegate/publication/*").stdout == ""
    binding = owner._execution_generation_binding()
    assert [name for _, name, _ in binding._attempts()] == ["worker", "checkpoint"]
    assert (binding.manager.path / "implementation.txt").exists() is not zero


@pytest.mark.parametrize("cut", ["intent", "remote", "confirmed"])
def test_owner_restart_observes_candidate_without_repeating_creation(
    tmp_path, monkeypatch, cut,
):
    owner, config = owner_fixture(tmp_path, monkeypatch)
    pushes = []
    push = candidate_git.push_refs
    commit = owner._retain_candidate_progress

    def create(*args, **kwargs):
        pushes.append(args[2])
        result = push(*args, **kwargs)
        if cut == "remote":
            raise OwnerLoss("lost actual create result")
        return result

    def settle(update, source):
        commit(update, source)
        if update is not None and update.boundary == (
            "create" if cut == "intent" else "confirm"
        ):
            raise OwnerLoss("lost local acknowledgement")

    monkeypatch.setattr(candidate_git, "push_refs", create)
    monkeypatch.setattr(owner, "_retain_candidate_progress", settle)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    candidate = owner._runtime_store.candidate(execution)
    assert candidate is not None
    checkpoint = candidate.checkpoint
    # Lost remote/local acknowledgement can settle without the disposable checkout.
    if cut != "intent":
        git(owner.repo, "worktree", "remove", owner._state["execution_path"])
    monkeypatch.setattr(candidate_git, "push_refs", push)
    restarted = Devlegate(config)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("restarted worker"),
    )
    assert run_test_iteration(restarted) == 0
    report = read_report(restarted)
    assert report.workspace_head == checkpoint
    assert report.execution_id == execution
    assert restarted._runtime_store.candidate(execution).confirmed
    # Only the pre-effect cut needs a push during recovery.
    assert len(pushes) == (0 if cut == "intent" else 1)
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout.split()[0] == (
        checkpoint
    )


def test_owner_done_retires_exact_cycle_candidates(tmp_path, monkeypatch):
    owner, repo, _state, path, original, report, _ = accepted_execution(
        tmp_path, monkeypatch, multiple=True,
    )
    candidates = owner._runtime_store.cycle_candidates(report["execution_id"])
    assert len(candidates) == 2
    assert all(not owner._runtime_store.candidate(c).absent for c in candidates)
    assert run_test_iteration(owner) == 0
    assert path.read_bytes() == original
    assert owner._state["workspace_cleanup_event"]["status"] == "retired"
    for creator in candidates:
        candidate = owner._runtime_store.candidate(creator)
        assert candidate.retirement_kind == "done" and candidate.absent
        assert git(repo, "ls-remote", "origin", candidate.ref).stdout == ""
    assert git(repo, "ls-remote", "origin", "refs/heads/devlegate/work/*",
               "refs/devlegate/publication/*").stdout == ""


@pytest.mark.parametrize("canonical", [False, True])
def test_owner_missing_candidate_holds_new_effect_but_not_product_noop(
    tmp_path, monkeypatch, canonical,
):
    owner, repo, _state, path, original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    candidate = owner._runtime_store.candidate(report["execution_id"])
    if canonical:
        git(repo, "push", "origin", f"{candidate.checkpoint}:refs/heads/main")
    git(repo, "push", "origin", f":{candidate.ref}")
    if canonical:
        assert run_test_iteration(owner) == 0
        assert owner._runtime_store.open_cycle("T-1") is None
        # Contradiction cannot recreate the candidate, nor undo exact delivery.
        assert owner._state["workspace_cleanup_event"]["status"] == "blocked"
    else:
        from devlegate.runtime import DevlegateError

        with pytest.raises(DevlegateError, match="disappeared or was replaced"):
            run_test_iteration(owner)
        assert owner._state["delivery"]["execution_id"] == report["execution_id"]
        assert owner._runtime_store.open_cycle("T-1") is not None
    assert path.read_bytes() == original
    assert git(repo, "ls-remote", "origin", candidate.ref).stdout == ""


def test_owner_lost_candidate_delete_keeps_done_and_settles_without_repeat(
    tmp_path, monkeypatch,
):
    owner, repo, _state, _path, _original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    push = candidate_git.push_refs
    deletions = []

    def lose_delete(*args, **kwargs):
        result = push(*args, **kwargs)
        if args[2].startswith(":"):
            deletions.append(args[2])
            raise OwnerLoss("lost actual candidate deletion")
        return result

    monkeypatch.setattr(candidate_git, "push_refs", lose_delete)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    candidate = owner._runtime_store.candidate(report["execution_id"])
    assert candidate.retirement_kind == "done" and not candidate.absent
    assert owner._runtime_store.open_cycle("T-1") is None
    assert git(repo, "ls-remote", "origin", candidate.ref).stdout == ""
    monkeypatch.setattr(candidate_git, "push_refs", lambda *_a, **_k: pytest.fail(
        "repeated candidate deletion",
    ))
    # Re-enter the actual disposition/cleanup proof, not just the Git helper.
    from devlegate.execution_result import ExecutionReport

    exact_report = ExecutionReport.from_dict(report)
    done = git(owner.control_worktree, "rev-parse", "HEAD").stdout.strip()
    with owner._lock():
        owner._retire_integrated_workspace("T-1", exact_report, done)
    assert owner._runtime_store.candidate(report["execution_id"]).absent
    assert len(deletions) == 1


def test_owner_same_sha_rework_retains_distinct_report_and_source_attribution(
    tmp_path, monkeypatch,
):
    owner, _config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    first = read_report(owner)
    publish_rework(owner, first)
    monkeypatch.setattr(candidate_git, "push_refs", lambda *_a, **_k: pytest.fail(
        "same checkpoint pushed a redundant candidate",
    ))
    assert run_test_iteration(owner) == 0
    second = read_report(owner)
    assert second.execution_id != first.execution_id
    assert second.workspace_head == first.workspace_head
    assert second.publication_ref == first.publication_ref
    source = owner._runtime_store.execution_source(second.execution_id)
    assert source.candidate_execution == first.execution_id
    assert source.validation_execution == first.execution_id
    assert owner._runtime_store.publication(second.execution_id) is not None
    assert owner._runtime_store.candidate(second.execution_id) is None
    assert len(ExecutionReportStore(owner.control_worktree).list("T-1")) == 2


def test_owner_active_transfer_keeps_independent_reportless_source_pin(
    tmp_path, monkeypatch,
):
    owner, _config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    reviewed = read_report(owner)
    publish_rework(owner, reviewed)

    def drift(workspace, _prompt, **_kwargs):
        (workspace.path / "next.txt").write_text("retained active source\n")
        advance_product(owner.repo)
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "active source", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", drift)
    assert run_test_iteration(owner) == 1
    source = owner._state["reconciliation"]
    assert owner._runtime_store.candidate(source["execution_id"]) is None
    pin = source["evidence_ref"]
    assert git(owner.repo, "rev-parse", pin).stdout.strip() == (
        source["worker_checkpoint"]
    )
    launches = []

    def resume(workspace, _prompt, **_kwargs):
        launches.append(workspace.head)
        assert (workspace.path / "implementation.txt").read_text() == "exact H\n"
        assert (workspace.path / "next.txt").read_text() == "retained active source\n"
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "resumed source", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", resume)
    assert run_test_iteration(owner) == 0
    assert not launches
    assert run_test_iteration(owner) == 0
    assert len(launches) == 1
    report = read_report(owner)
    assert report.execution_id != source["execution_id"]
    assert report.publication_ref.startswith("refs/heads/devlegate/candidate/T-1/")
    assert git(owner.repo, "ls-remote", "origin", pin).stdout.split()[0] == (
        source["worker_checkpoint"]
    )
    assert git(owner.repo, "ls-remote", "origin", "refs/heads/devlegate/work/*",
               "refs/devlegate/publication/*").stdout == ""


@pytest.mark.parametrize("occupancy", ["same-H", "foreign", "UNKNOWN"])
def test_owner_refuses_unattributable_candidate_before_intent(
    tmp_path, monkeypatch, occupancy,
):
    from devlegate.git import GitObservationError
    from devlegate.runtime import DevlegateError

    owner, _config = owner_fixture(tmp_path, monkeypatch)
    publish = owner._publish_checkpoint_report
    occupied = []

    def occupy(report):
        ref = f"refs/heads/devlegate/candidate/T-1/{report.execution_id}"
        if occupancy == "UNKNOWN":
            def unavailable(*_args, **_kwargs):
                raise GitObservationError("candidate observation UNKNOWN")

            monkeypatch.setattr(candidate_git, "remote_ref", unavailable)
        else:
            head = (report.workspace_head if occupancy == "same-H"
                    else report.code_base_head)
            git(owner.repo, "push", "origin", f"{head}:{ref}")
            occupied.append((ref, head))
        return publish(report)

    monkeypatch.setattr(owner, "_publish_checkpoint_report", occupy)
    with pytest.raises(DevlegateError, match="pre-intent|UNKNOWN"):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    assert owner._runtime_store.candidate(execution) is None
    assert owner._runtime_store.execution_source(execution) is None
    assert owner._state["execution_stage"] == "publishing"
    assert not list((owner.control_worktree / "executions").glob("**/*.json"))
    workspace = owner.recovery_workspace_manager("T-1").path
    assert (workspace / "implementation.txt").is_file()
    for ref, head in occupied:
        assert git(owner.repo, "ls-remote", "origin", ref).stdout.split()[0] == head


def test_owner_settles_lost_create_before_product_drift_reconciliation(
    tmp_path, monkeypatch,
):
    owner, config = owner_fixture(tmp_path, monkeypatch)
    push = candidate_git.push_refs

    def lose_create(*args, **kwargs):
        push(*args, **kwargs)
        raise OwnerLoss("lost create before product drift")

    monkeypatch.setattr(candidate_git, "push_refs", lose_create)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    assert not owner._runtime_store.candidate(execution).confirmed
    advance_product(owner.repo)
    monkeypatch.setattr(candidate_git, "push_refs", lambda *_a, **_k: pytest.fail(
        "lost create repeated while product changed",
    ))
    restarted = Devlegate(config)
    from devlegate.runtime import DevlegateError

    with pytest.raises(DevlegateError, match="reconciliation required"):
        run_test_iteration(restarted)
    candidate = restarted._runtime_store.candidate(execution)
    assert candidate.confirmed
    reconciliation = restarted._state["reconciliation"]
    assert reconciliation["execution_id"] == execution
    assert reconciliation["execution_report"]["publication_ref"] == candidate.ref
    assert reconciliation["execution_remote_head"] is None
    launches = []

    def resume(workspace, _prompt, **_kwargs):
        launches.append(workspace.head)
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "resume retained source", (), ()), None,
        )

    monkeypatch.setattr(candidate_git, "push_refs", push)
    monkeypatch.setattr(restarted._workers, "run", resume)
    assert run_test_iteration(restarted) == 0
    assert not launches
    assert run_test_iteration(restarted) == 0
    assert len(launches) == 1
    assert read_report(restarted).execution_id != execution
    assert restarted._runtime_store.candidate(execution).confirmed
