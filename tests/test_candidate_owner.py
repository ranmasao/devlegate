# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Candidate publication through actual owner admission, checkpoint and SQLite CAS."""

import json
import os
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import patch

import pytest
from _control_support import Devlegate, control_fixture, git, invoke
from recovery_witness import RecoveryWitness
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


def admit_source_consumer(owner, origin, *, failed=False, ticket="T-2",
                          execution="independent-source", share=True):
    """Admit an independent exact source at the real owner/SQL boundary."""
    from _control_support import admit_unprepared_execution
    from native_worker_support import run_native_worker

    from devlegate.checkpoint_formation import form
    from devlegate.execution_result import build_execution_report
    with owner._lock():
        admit_unprepared_execution(
            owner, ticket, execution, origin.code_base_head,
        )
        git(owner.control_worktree, "push", "origin", owner.control_branch)
        binding = owner._execution_generation_binding()
        workspace = binding.prepare()
        run_native_worker(binding, workspace.head,
                          provider=owner._workers.containment_provider)
        owner._state = owner._runtime_store.load()
        git(workspace.path, "read-tree", "--reset", "-u", origin.workspace_head)
        # Reproduce the independently authorized exact source with ordinary Git,
        # not legacy checkpoint JSON or inferred ancestry. Equal object identity
        # does not replace either execution's admission/publication authority.
        dates = git(owner.repo, "show", "-s", "--format=%aI%n%cI",
                    origin.workspace_head).stdout.splitlines()
        with patch.dict(os.environ, GIT_AUTHOR_DATE=dates[0],
                        GIT_COMMITTER_DATE=dates[1]):
            checkpoint = form(
                binding, workspace,
                git(owner.repo, "show", "-s", "--format=%B",
                    origin.workspace_head).stdout.rstrip("\n"),
                retain=False, record=owner._record_formation,
            )
        assert checkpoint.after_head == origin.workspace_head
        report = replace(build_execution_report(
            execution_id=execution, ticket_id=ticket,
            code_base_head=origin.code_base_head,
            control_head=binding.intent["control"],
            execution_branch=binding.manager.branch,
            execution_path=str(binding.manager.path),
            workspace_head=origin.workspace_head,
            run=WorkerRunResult(
                1 if failed else 0, None,
                WorkerClaim("incomplete" if failed else "completed",
                            "independent source consumer", (), ()),
                None,
            ),
        ), resource_generation=binding.intent["generation"])
        owner._save_state(
            "agent_running", execution_stage="publishing", worker_identity=None,
            execution_start_head=workspace.head,
            pending_execution_report=report.as_dict(),
        )
        if share:
            owner._checkpoint_candidates().reuse(
                report.execution_id, origin.execution_id, origin.workspace_head,
                origin.code_base_head, validation_execution=origin.execution_id,
                require_checkpoint=lambda: owner._require_checkpoint_authority(report),
                require_validation=lambda: owner._require_report_source(
                    origin, available=True,
                ),
            )
        else:
            report = owner._publish_checkpoint_report(report)
            owner._save_state(
                "agent_running", pending_execution_report=report.as_dict(),
            )
    return report, binding


@pytest.mark.parametrize("cut", [None, "settle-absence"])
def test_owner_reset_retains_shared_source_until_independent_done(
    tmp_path, monkeypatch, cut,
):
    """Real RESET/DONE effects share H across two native owner admissions.

    The independent consumer is admitted at the owner transaction boundary; the
    ordinary scheduler intentionally does not select past the first review.
    This tests the supported association/effect contract, not parallel workers.
    """
    from devlegate.ticket_reset import admit, advance

    owner, config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    origin = read_report(owner)
    candidate = owner._runtime_store.candidate(origin.execution_id)
    report, _binding = admit_source_consumer(owner, origin)
    with owner._lock():
        admit(owner, "T-1")
        advance(owner)
    assert owner._runtime_store.open_cycle("T-1") is None
    assert owner._runtime_store.open_cycle("T-2") is not None
    assert owner._runtime_store.custody(origin.resource_generation)[0] == "released"
    assert owner._runtime_store.candidate(origin.execution_id) == candidate
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout
    assert owner._runtime_store.pending_discard_candidates() == ()
    # RESET has now removed the old review barrier. Publishing the independent
    # report earlier is correctly refused by the existing serial policy.
    assert run_test_iteration(owner) == 0
    published = ExecutionReportStore(owner.control_worktree).read(
        "T-2", report.execution_id,
    )
    assert published.publication_ref == origin.publication_ref
    assert published.execution_id != origin.execution_id
    control = owner.control_worktree
    git(control, "mv", "kanban/review/T-2.md", "kanban/accepted/T-2.md")
    git(control, "commit", "-m", "accept independent exact consumer")
    git(control, "push", "origin", owner.control_branch)
    owner = Devlegate(config)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("worker"))
    if cut is not None:
        commit = owner._retain_candidate_progress

        def lose(update, source):
            commit(update, source)
            if update is not None and update.boundary == cut:
                raise OwnerLoss("shared candidate absent before local cleanup")

        monkeypatch.setattr(owner, "_retain_candidate_progress", lose)
        with pytest.raises(OwnerLoss):
            run_test_iteration(owner)
        done = git(control, "rev-parse", "HEAD").stdout.strip()
        owner = Devlegate(config)
        with owner._lock():
            owner._retire_integrated_workspace("T-2", published, done)
    else:
        assert run_test_iteration(owner) == 0
    assert (control / "kanban/done/T-2.md").is_file()
    assert owner._runtime_store.candidate(origin.execution_id).absent
    assert owner._runtime_store.custody(report.resource_generation)[0] == "released"
    assert not git(owner.repo, "ls-remote", "origin", candidate.ref).stdout


def test_owner_abandonment_refreshes_retained_cleanup_after_shared_consumer_reset(
    tmp_path_factory, monkeypatch,
):
    from test_abandonment import request
    from test_abandonment_publication import review

    from devlegate.evidence_worker import REPORT_SECTIONS

    owner, config = owner_fixture(tmp_path_factory.mktemp("mixed-ab"), monkeypatch)
    assert run_test_iteration(owner) == 0
    origin = read_report(owner)
    independent, _binding = admit_source_consumer(owner, origin, failed=True)
    assert run_test_iteration(owner) == 1
    failed_report = ExecutionReportStore(owner.control_worktree).read(
        "T-2", independent.execution_id,
    )
    assert failed_report.publication_ref == origin.publication_ref
    request(owner.control_worktree, target="T-1", start_head=origin.code_base_head)
    git(owner.control_worktree, "add", "kanban")
    git(owner.control_worktree, "commit", "-m", "request source abandonment")
    git(owner.control_worktree, "push", "origin", owner.control_branch)

    def analyst(_workspace, _prompt, **kwargs):
        manifest = kwargs["evidence"].bundle.manifest()
        text = "\n".join(f"## {name}\nObservations about {name}."
                         for name in REPORT_SECTIONS)
        text += "\n" + manifest["manifest_id"]
        for execution in manifest["executions"]:
            text += "\n" + execution.get("execution_id", "")
            text += "\n" + (execution.get("checkpoint") or "")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "exact source analysis", (), (), text),
            None,
        )

    monkeypatch.setattr(owner._workers, "run", analyst)
    assert run_test_iteration(owner) == 0
    review(owner)
    assert run_test_iteration(owner) == 0
    assert ExecutionReportStore(owner.control_worktree).read(
        "T-2", independent.execution_id,
    ) == failed_report
    assert owner._runtime_store.custody(origin.resource_generation)[0] == "released"
    assert owner._state["abandonment_cleanup"]["status"] == "retained"
    assert owner._state["abandonment_cleanup"]["candidates"] == "retained"
    assert not owner._runtime_store.candidate(origin.execution_id).absent
    # The failure's control observation became stale during abandonment. Use
    # supported RESET rather than bypassing retry applicability or reconstituting
    # an uncommitted report in idle state.
    from devlegate.ticket_reset import admit, advance

    owner = Devlegate(config)
    with owner._lock():
        admit(owner, "T-2")
        advance(owner)
    assert owner._runtime_store.candidate(origin.execution_id).absent
    assert owner._runtime_store.pending_discard_candidates() == ()
    assert owner._state["abandonment_cleanup"]["status"] == "retained"
    # RESET settled absence; restart has no candidate callback to wake cleanup.
    owner = Devlegate(config)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("worker"))
    assert run_test_iteration(owner) == 0
    assert owner._state["abandonment_cleanup"]["status"] == "retired"
    assert owner._state["abandonment_cleanup"]["candidates"] == "absent"


def test_owner_drop_retains_shared_review_source_and_independent_inspection_pin(
    tmp_path, monkeypatch,
):
    from devlegate.runtime import DevlegateError

    owner, config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    origin = read_report(owner)
    independent, _binding = admit_source_consumer(owner, origin)
    with pytest.raises(DevlegateError, match="serial boundary"):
        run_test_iteration(owner)
    assert owner._state["execution_stage"] == "lifecycle"
    candidate = owner._runtime_store.candidate(origin.execution_id)
    with owner._lock():
        owner._drop_owned("T-2", independent.execution_id)
    assert owner._runtime_store.open_cycle("T-2") is None
    assert owner._runtime_store.open_cycle("T-1") is not None
    assert owner._runtime_store.custody(independent.resource_generation)[0] == (
        "released"
    )
    assert owner._runtime_store.candidate(origin.execution_id) == candidate
    assert owner._runtime_store.pending_discard_candidates() == ()
    inspection_pin = owner._drop_evidence_ref("T-2", independent.execution_id)
    assert git(owner.repo, "show", f"{inspection_pin}:implementation.txt").stdout == (
        "exact H\n"
    )
    control = owner.control_worktree
    git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
    git(control, "commit", "-m", "accept creator after independent DROP")
    git(control, "push", "origin", owner.control_branch)
    owner = Devlegate(config)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("worker"))
    assert run_test_iteration(owner) == 0
    assert (control / "kanban/done/T-1.md").is_file()
    assert owner._runtime_store.candidate(origin.execution_id).absent
    assert not git(owner.repo, "ls-remote", "origin", candidate.ref).stdout
    # DROP's independently receipted pin remains useful after candidate release;
    # immutable candidate availability never replaced this inspection consumer.
    assert git(owner.repo, "show", f"{inspection_pin}:implementation.txt").stdout == (
        "exact H\n"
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
    assert binding.worker_attempt().attempt == 1
    formation = owner._runtime_store.formation(report.execution_id)
    assert formation.stage == "completed" and formation.after == report.workspace_head
    assert (binding.manager.path / "implementation.txt").exists() is not zero


@pytest.mark.parametrize("cut", ["intent", "remote", "confirmed"])
@pytest.mark.parametrize("defect", [None, "skip-recovery", "redundant-push"])
def test_owner_restart_observes_candidate_without_repeating_creation(
    tmp_path, monkeypatch, cut, defect,
):
    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    witness = RecoveryWitness(
        tmp_path, git(repo, "remote", "get-url", "origin").stdout.strip(),
        monkeypatch,
    )
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("exact H\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "candidate implementation", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    push = candidate_git.push_refs
    commit = owner._retain_candidate_progress

    def create(*args, **kwargs):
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
    witness.owner("second")
    restarted = Devlegate(config)
    assert restarted is not owner
    assert restarted._runtime_store is not owner._runtime_store
    assert restarted._state["execution_id"] == execution
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("restarted worker"),
    )
    if defect == "skip-recovery":
        # Admit the reopened owner but suppress its recovery work, as a false
        # successful iteration would. First-owner evidence must not satisfy this.
        monkeypatch.setattr(restarted, "run_iteration", lambda: 0)
    assert run_test_iteration(restarted) == 0
    if defect == "redundant-push":
        # A real successful no-op request: post-receive alone cannot see it.
        git(restarted.repo, "push", "origin", f"{checkpoint}:{candidate.ref}")
        second = witness.pushes("second", candidate.ref)
        assert len(second) == (2 if cut == "intent" else 1)
        assert second[-1][1] == 0
        assert witness.changes("second", candidate.ref) == (
            [["0" * 40, checkpoint]] if cut == "intent" else []
        )

    expected_failure = {
        "skip-recovery": "second owner did not publish review",
        "redundant-push": "second-owner candidate requests",
    }
    with (pytest.raises(AssertionError, match=expected_failure[defect])
          if defect else nullcontext()):
        assert (restarted.control_worktree / "kanban/review/T-1.md").is_file(), (
            "second owner did not publish review"
        )
        report = ExecutionReportStore(restarted.control_worktree).read("T-1", execution)
        assert report.workspace_head == checkpoint
        assert report.execution_id == execution
        assert restarted._runtime_store.candidate(execution).confirmed
        first = witness.pushes("first", candidate.ref)
        second = witness.pushes("second", candidate.ref)
        assert len(first) == (0 if cut == "intent" else 1)
        assert len(second) == (1 if cut == "intent" else 0), (
            "second-owner candidate requests"
        )
        assert all(code == 0 for _argv, code in first + second)
        for role in ("first", "second"):
            assert witness.changes(role, candidate.ref) == (
                [["0" * 40, checkpoint]]
                if role == ("second" if cut == "intent" else "first") else []
            )
        assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout.split() == [
            checkpoint, candidate.ref,
        ]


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


def test_done_retention_is_not_absence_or_failed_local_cleanup(tmp_path, monkeypatch):
    from devlegate.execution_result import ExecutionReport

    owner, repo, _state, path, original, report, _ = accepted_execution(
        tmp_path, monkeypatch, multiple=True,
    )
    creators = owner._runtime_store.cycle_candidates(report["execution_id"])
    # This gate tests the owner projection, not the separate mixed-cycle SQL
    # eligibility proof. All admissions, reports, delivery and Git effects are real.
    monkeypatch.setattr(owner._runtime_store, "candidate_consumers_settled",
                        lambda _creator: False)
    logs = []
    monkeypatch.setattr("devlegate.runtime._log", logs.append)
    assert run_test_iteration(owner) == 0
    event = owner._state["workspace_cleanup_event"]
    assert event["status"] == event["candidates"] == "retained"
    assert event["resources"] == {"worktree": "absent", "local_ref": "absent"}
    assert any("retained=1 blocked_skipped=0 remaining=0" in line for line in logs)
    assert owner._runtime_store.open_cycle("T-1") is None
    assert path.read_bytes() == original
    for creator in creators:
        candidate = owner._runtime_store.candidate(creator)
        assert not candidate.absent and candidate.retirement_kind is None
        assert git(repo, "ls-remote", "origin", candidate.ref).stdout
    restarted = Devlegate(owner.env_file)
    done = git(restarted.control_worktree, "rev-parse", "HEAD").stdout.strip()
    with restarted._lock():
        assert not restarted._retire_done_candidates(
            ExecutionReport.from_dict(report), done,
        )
    assert all(restarted._runtime_store.candidate(c).absent for c in creators)
    assert path.read_bytes() == original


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


@pytest.mark.parametrize("replay", ["immediate", "cohort"])
def test_owner_lost_candidate_delete_keeps_done_and_settles_without_repeat(
    tmp_path, monkeypatch, replay,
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
    if replay == "immediate":
        with owner._lock():
            owner._retire_integrated_workspace("T-1", exact_report, done)
    else:
        restarted = Devlegate(owner.env_file)
        with restarted._lock():
            result = restarted.cleanup_workspaces(apply=True, completed_only=True)
        assert result["decisions"][0]["status"] == "retired"
    assert owner._runtime_store.candidate(report["execution_id"]).absent
    assert len(deletions) == 1


def test_cohort_finishes_local_release_without_reprobing_settled_candidate(
    tmp_path, monkeypatch,
):
    owner, repo, _state, _path, _original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    commit = owner._retain_candidate_progress

    def lose_settlement(update, source):
        commit(update, source)
        if update is not None and update.boundary == "settle-absence":
            raise OwnerLoss("lost ACK after candidate absence settlement")

    monkeypatch.setattr(owner, "_retain_candidate_progress", lose_settlement)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    assert owner._runtime_store.candidate(report["execution_id"]).absent
    assert git(repo, "show-ref", "--verify", f"refs/heads/{report['execution_branch']}")
    restarted = Devlegate(owner.env_file)
    monkeypatch.setattr(
        candidate_git.CheckpointCandidate, "_observe",
        lambda *_a: pytest.fail("settled candidate is not a pending remote effect"),
    )
    with restarted._lock():
        result = restarted.cleanup_workspaces(apply=True, completed_only=True)
    assert result["decisions"][0]["status"] == "retired"
    assert restarted._runtime_store.custody(
        report["resource_generation"],
    )[0] == "released"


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


def test_product_noop_rework_can_supply_mandatory_validation_ref_without_new_commit(
    tmp_path, monkeypatch,
):
    owner, _config = owner_fixture(tmp_path, monkeypatch, zero=True)
    assert run_test_iteration(owner) == 0
    first = read_report(owner)
    assert first.publication_ref == "refs/heads/main"
    publish_rework(owner, first)
    assert run_test_iteration(owner) == 0
    second = read_report(owner)
    assert second.execution_id != first.execution_id
    assert second.workspace_head == first.workspace_head == first.code_base_head
    candidate = owner._runtime_store.candidate(second.execution_id)
    assert candidate.confirmed
    assert second.publication_ref == candidate.ref
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout.split()[0] == (
        first.workspace_head
    )
    assert owner._runtime_store.publication(second.execution_id).publication_kind == (
        "review"
    )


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
    assert "execution_remote_head" not in reconciliation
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


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("zero", [False, True])
@pytest.mark.parametrize("defect", ["missing-locator", "mismatched-locator"])
def test_review_publication_refuses_invalid_locator_before_control_effect(
    tmp_path, monkeypatch, restart, zero, defect,
):
    from devlegate.runtime import DevlegateError

    owner, config = owner_fixture(tmp_path, monkeypatch, zero=zero)
    apply = owner._apply_execution_lifecycle
    control_ref = f"refs/heads/{owner.control_branch}"
    before = git(owner.repo, "ls-remote", "origin", control_ref).stdout

    if restart:
        def interrupt(_report, **_kwargs):
            raise OwnerLoss("before review publication")

        monkeypatch.setattr(owner, "_apply_execution_lifecycle", interrupt)
        with pytest.raises(OwnerLoss):
            run_test_iteration(owner)
        owner = Devlegate(config)
        apply = owner._apply_execution_lifecycle

    def corrupt(report, **kwargs):
        report = replace(
            report,
            publication_ref=(None if defect == "missing-locator"
                             else "refs/heads/another-subject"),
            publication_remote=None if defect == "missing-locator" else (
                report.publication_remote
            ),
        )
        return apply(report, **kwargs)

    monkeypatch.setattr(owner, "_apply_execution_lifecycle", corrupt)
    with pytest.raises(DevlegateError, match="publication locator"):
        run_test_iteration(owner)
    assert git(owner.repo, "ls-remote", "origin", control_ref).stdout == (
        before
    )
    assert not list((owner.control_worktree / "executions").glob("**/*.json"))


def test_review_publication_requires_native_source_before_control_effect(
    tmp_path, monkeypatch,
):
    from devlegate.runtime import DevlegateError

    owner, _config = owner_fixture(tmp_path, monkeypatch)
    endpoint = git(owner.repo, "remote", "get-url", "origin").stdout.strip()
    monkeypatch.setattr(owner, "_publish_checkpoint_report", lambda report: replace(
        report, publication_remote=endpoint,
        publication_ref=f"refs/heads/devlegate/candidate/T-1/{report.execution_id}",
    ))
    with pytest.raises(DevlegateError, match="retained publication source"):
        run_test_iteration(owner)
    assert not list((owner.control_worktree / "executions").glob("**/*.json"))


@pytest.mark.parametrize("defect", ["fetch-endpoint", "push-endpoint", "product-ref"])
def test_product_source_rechecks_admitted_configuration_before_review_push(
    tmp_path, monkeypatch, defect,
):
    from devlegate.runtime import DevlegateError

    owner, _config = owner_fixture(tmp_path, monkeypatch, zero=True)
    endpoint = git(owner.repo, "remote", "get-url", "origin").stdout.strip()
    control_ref = f"refs/heads/{owner.control_branch}"
    before = git(owner.repo, "ls-remote", endpoint, control_ref).stdout
    publish = owner._apply_lifecycle_once

    def change(*args, **kwargs):
        result = publish(*args, **kwargs)
        if defect == "product-ref":
            owner.remote_branch = "other-product"
        else:
            git(owner.repo, "remote", "set-url",
                *(["--push"] if defect == "push-endpoint" else []),
                "origin", str(tmp_path / "different-endpoint"))
        return result

    monkeypatch.setattr(owner, "_apply_lifecycle_once", change)
    with pytest.raises(DevlegateError, match="endpoint|configured product ref"):
        run_test_iteration(owner)
    report = owner._state["pending_execution_report"]
    assert owner._runtime_store.publication(report["execution_id"]) is None
    assert git(owner.repo, "ls-remote", endpoint, control_ref).stdout == before


@pytest.mark.parametrize("observation", ["contradictory", "unknown-ancestry"])
def test_product_source_rechecks_actual_history_before_review_push(
    tmp_path, monkeypatch, observation,
):
    from devlegate.runtime import DevlegateError

    owner, _config = owner_fixture(tmp_path, monkeypatch, zero=True)
    endpoint = git(owner.repo, "remote", "get-url", "origin").stdout.strip()
    control_ref = f"refs/heads/{owner.control_branch}"
    before = git(owner.repo, "ls-remote", endpoint, control_ref).stdout
    publish = owner._apply_lifecycle_once

    def change(*args, **kwargs):
        result = publish(*args, **kwargs)
        if observation == "contradictory":
            tree = git(owner.repo, "rev-parse", "HEAD^{tree}").stdout.strip()
            foreign = git(owner.repo, "commit-tree", tree, "-m", "foreign product")
            git(owner.repo, "push", "--force", "origin",
                f"{foreign.stdout.strip()}:refs/heads/main")
        else:
            # The actual remote contains H but the owner's object database lacks
            # the newly published tip. Ancestry must stay UNKNOWN, not become a
            # negative result, a tracking-ref shortcut, or an implicit fetch.
            independent = tmp_path / "independent-product"
            git(tmp_path, "clone", "--branch", "main", endpoint, independent)
            git(independent, "config", "user.name", "Independent publisher")
            git(independent, "config", "user.email", "publisher@example.com")
            (independent / "forward.txt").write_text("forward product\n")
            git(independent, "add", "forward.txt")
            git(independent, "commit", "-m", "forward product")
            git(independent, "push", "origin", "main")
        return result

    monkeypatch.setattr(owner, "_apply_lifecycle_once", change)
    with pytest.raises(DevlegateError, match="does not contain|ancestry is UNKNOWN"):
        run_test_iteration(owner)
    assert git(owner.repo, "ls-remote", endpoint, control_ref).stdout == before
    report = owner._state["pending_execution_report"]
    assert owner._runtime_store.publication(report["execution_id"]) is None


@pytest.mark.parametrize("cut", ["intent", "remote", "confirmed"])
def test_reset_cancels_or_retires_candidate_with_restart_settlement(
    tmp_path, monkeypatch, cut,
):
    from devlegate.ticket_reset import admit, advance

    owner, config = owner_fixture(tmp_path, monkeypatch)
    commit = owner._retain_candidate_progress
    push = candidate_git.push_refs

    def stop(update, source):
        commit(update, source)
        if update is not None and update.boundary == (
            "create" if cut == "intent" else "confirm"
        ):
            raise OwnerLoss("candidate publication cut")

    def lose(*args, **kwargs):
        result = push(*args, **kwargs)
        if cut == "remote":
            raise OwnerLoss("lost candidate create")
        return result

    monkeypatch.setattr(owner, "_retain_candidate_progress", stop)
    monkeypatch.setattr(candidate_git, "push_refs", lose)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    owner = Devlegate(config)
    monkeypatch.setattr(candidate_git, "push_refs", push)
    with owner._lock():
        admit(owner, "T-1")
        advance(owner)
    candidate = owner._runtime_store.candidate(execution)
    assert candidate.retirement_kind == "reset" and candidate.absent
    assert bool(candidate.confirmed) is (cut != "intent")
    assert owner._runtime_store.open_cycle("T-1") is None
    assert owner._state["ticket_reset"]["status"] == "queued"
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout == ""


@pytest.mark.parametrize("cut", ["authorize-retirement", "remote", "settle-absence"])
def test_reset_replays_candidate_retirement_without_repeated_delete(
    tmp_path, monkeypatch, cut,
):
    from devlegate.ticket_reset import admit, advance

    owner, config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    execution = owner._state["execution_id"]
    commit, push = owner._retain_candidate_progress, candidate_git.push_refs
    deleted = []

    def interrupt(update, source):
        commit(update, source)
        if update is not None and update.boundary == cut:
            raise OwnerLoss("lost retirement acknowledgement")

    def delete(*args, **kwargs):
        result = push(*args, **kwargs)
        if args[2].startswith(":"):
            deleted.append(args[2])
            if cut == "remote":
                raise OwnerLoss("lost deletion response")
        return result

    monkeypatch.setattr(owner, "_retain_candidate_progress", interrupt)
    monkeypatch.setattr(candidate_git, "push_refs", delete)
    with owner._lock():
        admit(owner, "T-1")
        with pytest.raises(OwnerLoss):
            advance(owner)
    assert owner._state["ticket_reset"]["status"] == "releasing-candidates"
    assert owner._runtime_store.open_cycle("T-1") is None
    owner = Devlegate(config)
    monkeypatch.setattr(candidate_git, "push_refs", push if cut == (
        "authorize-retirement"
    ) else lambda *_a, **_k: pytest.fail("repeated candidate delete"))
    with owner._lock():
        advance(owner)
    assert owner._state["ticket_reset"]["status"] == "queued"
    candidate = owner._runtime_store.candidate(execution)
    assert candidate.absent and candidate.retirement_kind == "reset"
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout == ""
    assert len(deleted) == (0 if cut == "authorize-retirement" else 1)


@pytest.mark.parametrize("observation", ["foreign", "UNKNOWN"])
def test_reset_candidate_contradiction_preserves_workspace_wip(
    tmp_path, monkeypatch, observation,
):
    from devlegate.git import GitObservationError
    from devlegate.runtime import DevlegateError
    from devlegate.ticket_reset import admit, advance

    owner, _config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    report = read_report(owner)
    candidate = owner._runtime_store.candidate(report.execution_id)
    path = owner.recovery_workspace_manager("T-1").path
    (path / "staged.txt").write_text("staged WIP\n")
    git(path, "add", "staged.txt")
    (path / "staged.txt").write_text("unstaged WIP\n")
    (path / "untracked.txt").write_text("untracked WIP\n")
    (path / ".gitignore").write_text("ignored.txt\n")
    (path / "ignored.txt").write_text("ignored WIP\n")
    status = git(path, "status", "--porcelain=v1", "--ignored").stdout
    if observation == "foreign":
        git(owner.repo, "push", "--force", "origin",
            f"{report.code_base_head}:{candidate.ref}")
    else:
        def unknown(*_args, **_kwargs):
            raise GitObservationError("candidate observation UNKNOWN")

        monkeypatch.setattr(candidate_git, "remote_ref", unknown)
    with owner._lock():
        admit(owner, "T-1")
        with pytest.raises(
            (DevlegateError, GitObservationError), match="changed|UNKNOWN",
        ):
            advance(owner)
    assert git(path, "status", "--porcelain=v1", "--ignored").stdout == status
    assert (path / "ignored.txt").read_text() == "ignored WIP\n"
    assert (path / "untracked.txt").read_text() == "untracked WIP\n"
    assert (path / "staged.txt").read_text() == "unstaged WIP\n"
    assert owner._runtime_store.candidate(report.execution_id) == candidate
    assert owner._runtime_store.open_cycle("T-1") is not None


@pytest.mark.parametrize("deferred", [
    False, True, "absence-cut", "manual", "invalid-policy",
])
def test_abandonment_retires_actual_review_candidate_after_terminal_publication(
    tmp_path_factory, monkeypatch, deferred,
):
    from test_abandonment import request
    from test_abandonment_publication import review

    from devlegate.evidence_worker import REPORT_SECTIONS

    owner, config = owner_fixture(tmp_path_factory.mktemp("ca"), monkeypatch)
    assert run_test_iteration(owner) == 0
    report = read_report(owner)
    candidate = owner._runtime_store.candidate(report.execution_id)
    request(owner.control_worktree, target="T-1", start_head=report.code_base_head)
    git(owner.control_worktree, "add", "kanban")
    git(owner.control_worktree, "commit", "-m", "request exact target abandonment")
    git(owner.control_worktree, "push", "origin", owner.control_branch)

    def analyst(_workspace, _prompt, **kwargs):
        manifest = kwargs["evidence"].bundle.manifest()
        text = "\n".join(f"## {name}\nObservations about {name}."
                         for name in REPORT_SECTIONS)
        text += "\n" + manifest["manifest_id"]
        for execution in manifest["executions"]:
            text += "\n" + execution.get("execution_id", "")
            text += "\n" + (execution.get("checkpoint") or "")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "exact source analysis", (), (), text),
            None,
        )

    monkeypatch.setattr(owner._workers, "run", analyst)
    assert run_test_iteration(owner) == 0
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout
    review(owner)
    manual = deferred in {"manual", "invalid-policy"}
    if manual:
        git(owner.repo, "config", "devlegate.abandonmentRemoteAuthority", deferred)
    elif deferred:
        # Exercise the owner projection when native eligibility withholds the
        # effect. Mixed consumer eligibility itself is proved at the SQL boundary;
        # this callback does not claim another execution was admitted here.
        monkeypatch.setattr(owner._runtime_store, "candidate_consumers_settled",
                            lambda _creator: False)
    assert run_test_iteration(owner) == 0
    assert owner._runtime_store.open_cycle("T-1") is None
    if manual:
        cleanup = owner._state["abandonment_cleanup"]
        assert cleanup["status"] == "blocked"
        assert cleanup["candidates"] == "blocked"
        assert "manual authority" in cleanup["reason"]
        assert owner._runtime_store.candidate(report.execution_id) == candidate
        observed = git(owner.repo, "ls-remote", "origin", candidate.ref).stdout.split()
        assert observed[0] == candidate.checkpoint
        owner = Devlegate(config)
        monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail(
            "manual-authority replay launched a worker",
        ))
        assert run_test_iteration(owner) == 0
        assert owner._runtime_store.candidate(report.execution_id) == candidate
        # An explicit policy correction allows the same retained exact subject,
        # not a newly created candidate or a fabricated successful deletion.
        git(owner.repo, "config", "devlegate.abandonmentRemoteAuthority", "leased")
        assert run_test_iteration(owner) == 0
    elif deferred:
        cleanup = owner._state["abandonment_cleanup"]
        assert cleanup["status"] == "retained"
        assert cleanup["candidates"] == "retained"
        assert cleanup["local_ref"] == cleanup["worktree"] == "absent"
        assert owner._runtime_store.candidate(report.execution_id) == candidate
        assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout
        owner = Devlegate(config)
        assert owner._state["abandonment_cleanup"]["candidates"] == "retained"
        if deferred == "absence-cut":
            commit = owner._retain_candidate_progress

            def lost_refresh(update, source):
                commit(update, source)
                if update is not None and update.boundary == "settle-absence":
                    raise OwnerLoss("absence settled before cleanup refresh")

            monkeypatch.setattr(owner, "_retain_candidate_progress", lost_refresh)
            with pytest.raises(OwnerLoss):
                run_test_iteration(owner)
            assert owner._runtime_store.candidate(report.execution_id).absent
            owner = Devlegate(config)
            assert owner._state["abandonment_cleanup"]["status"] == "retained"
            assert owner._runtime_store.pending_discard_candidates() == ()
        # The real native consumer eligibility now permits idle restart replay.
        # It also refreshes the retained abandonment observation after settlement.
        monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail(
            "deferred release launched a worker",
        ))
        assert run_test_iteration(owner) == 0
    assert owner._state["abandonment_cleanup"]["status"] == "retired"
    assert owner._state["abandonment_cleanup"]["candidates"] == "absent"
    retired = owner._runtime_store.candidate(report.execution_id)
    assert retired.absent and retired.retirement_kind == "abandonment"
    assert git(owner.repo, "ls-remote", "origin", candidate.ref).stdout == ""
    assert ExecutionReportStore(owner.control_worktree).read(
        "T-1", report.execution_id,
    ) == report
