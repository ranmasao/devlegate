# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Candidate relation/effect boundaries, not yet ServiceEngine integration proof."""

import sqlite3
from hashlib import sha256
from subprocess import CompletedProcess

import pytest
from git_support import git

from devlegate.candidate_identity import CandidateUpdate, ExecutionSource
from devlegate.checkpoint_candidate import CandidateError, CheckpointCandidate
from devlegate.git import GitObservationError, remote_ref, resolve_ref_commit, run_git
from devlegate.runtime_store import (
    AdmissionRequest,
    ReportPublication,
    ResourceAuthorization,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)


@pytest.fixture
def subject(tmp_path):
    bare, repo = tmp_path / "remote.git", tmp_path / "repo"
    git(tmp_path, "init", "--bare", bare)
    git(tmp_path, "init", "-b", "main", repo)
    (repo / "file").write_text("base\n")
    git(repo, "add", "file")
    git(repo, "commit", "-m", "base")
    git(repo, "remote", "add", "origin", bare)
    git(repo, "push", "origin", "main")
    base = git(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / "file").write_text("checkpoint\n")
    git(repo, "commit", "-am", "checkpoint")
    head = git(repo, "rev-parse", "HEAD").stdout.strip()
    store = SQLiteRuntimeStore(tmp_path / "state", "owner")
    commands = []

    def runner(cwd, *args, **kwargs):
        commands.append(args)
        return run_git(cwd, *args, **kwargs)

    def commit(update, source):
        state, revision = store.observe()
        store.advance_candidate(
            state, update, source=source, expected_revision=revision,
        )

    def admit(execution="first", *, cycle=None):
        generation = sha256(execution.encode()).hexdigest()
        predecessor = (store.resource_for_execution(cycle).authorization.generation
                       if cycle else None)
        resource = ResourceAuthorization(
            generation, execution, "T-1", base, str(repo / ".git"), str(repo / "work"),
            "refs/heads/devlegate/work/T-1", "origin", str(bare),
            "refs/heads/devlegate/work/T-1", None, None, False,
            predecessor_generation=predecessor,
        )
        store.admit(
            {"phase": "agent_pending", "execution_id": execution,
             "execution_resource_generation": generation},
            AdmissionRequest(execution, "T-1", "a" * 40, "b" * 40, base, cycle),
            expected_revision=store.observe()[1], resource=resource,
        )
        store.settle_custody(
            generation, base, predecessor=predecessor,
            expected_revision=store.observe()[1],
        )

    def owner():
        pass  # Tests exercise Git/SQL effects, not the independent owner lock.

    candidate = CheckpointCandidate(
        repo, store, runner=runner, require_owner=owner, commit=commit,
    )
    admit()
    return candidate, store, repo, bare, base, head, commands, admit


def publish(subject, execution="first", **kwargs):
    candidate, _store, repo, _bare, base, head, _commands, _admit = subject

    def local_source():
        if resolve_ref_commit(repo, "refs/heads/main") != head:
            raise CandidateError("local checkpoint root unavailable")

    return candidate.publish(
        execution, head, base, require_checkpoint=lambda: None,
        require_local_source=local_source, **kwargs,
    )


def pushes(subject):
    return [command for command in subject[6] if command[0] == "push"]


def close(subject, execution="first"):
    store = subject[1]
    store.settle({"phase": "idle"}, (execution,), expected_revision=store.observe()[1])


def retire(subject):
    return subject[0].retire(
        "first", kind="reset", control="d" * 40,
        require_consumers_finished=lambda: None,
    )


def test_absent_create_is_visible_without_ack_or_workspace_effect(subject):
    candidate, store, repo, _bare, base, head, _commands, _admit = subject
    before = git(repo, "status", "--porcelain=v1").stdout
    created = publish(subject)
    assert created.confirmed and not created.absent
    assert created.ref == "refs/heads/devlegate/candidate/T-1/first"
    assert remote_ref(repo, "origin", created.ref) == head
    assert store.execution_source("first") == ExecutionSource(
        "first", head, base, "first",
    )
    assert git(repo, "status", "--porcelain=v1").stdout == before
    assert git(repo, "rev-parse", "HEAD").stdout.strip() == head
    refs = git(repo, "ls-remote", "origin").stdout
    assert "refs/heads/devlegate/work/" not in refs
    assert "refs/devlegate/publication/" not in refs
    assert pushes(subject) == [(
        "push", f"--force-with-lease={created.ref}:", "origin", f"{head}:{created.ref}",
    )]
    assert candidate.require_available("first") == created
    assert publish(subject) == created
    assert len(pushes(subject)) == 1


@pytest.mark.parametrize("cut", ["after-intent", "after-push", "after-confirm"])
def test_real_create_recovery_cuts(subject, cut):
    candidate, store, repo, _bare, _base, head, _commands, _admit = subject
    commit, runner = candidate.commit, candidate.runner

    def interrupt_commit(update, source):
        commit(update, source)
        if update and update.boundary == (
            "create" if cut == "after-intent" else "confirm"
        ):
            raise OSError("lost local acknowledgement")

    def interrupt_push(cwd, *args, **kwargs):
        result = runner(cwd, *args, **kwargs)
        if args[0] == "push":
            raise OSError("lost remote response")
        return result

    if cut == "after-push":
        candidate.runner = interrupt_push
    else:
        candidate.commit = interrupt_commit
    with pytest.raises(OSError, match="lost"):
        publish(subject)
    retained = store.candidate("first")
    assert retained is not None
    assert retained.confirmed == (cut == "after-confirm")
    assert store.execution_source("first").checkpoint == head
    candidate.commit, candidate.runner = commit, runner
    # A lost remote result can settle without the original local work root.
    if cut != "after-intent":
        git(repo, "update-ref", "-d", "refs/heads/main", head)
    recovered = publish(subject)
    assert recovered.confirmed
    assert len(pushes(subject)) == 1


@pytest.mark.parametrize("same_head", [False, True])
def test_preintent_occupancy_is_never_adopted(subject, same_head):
    _candidate, store, repo, _bare, base, head, _commands, _admit = subject
    ref = "refs/heads/devlegate/candidate/T-1/first"
    git(repo, "push", "origin", f"{head if same_head else base}:{ref}")
    with pytest.raises(CandidateError, match="pre-intent"):
        publish(subject)
    assert store.candidate("first") is None
    assert store.execution_source("first") is None
    assert pushes(subject) == []


def test_unknown_does_not_record_absence_or_lose_pending_intent(subject):
    candidate, store, _repo, _bare, _base, _head, _commands, _admit = subject
    runner, commit = candidate.runner, candidate.commit

    def unknown(cwd, *args, **kwargs):
        if args[0] == "ls-remote":
            return CompletedProcess(args, 128, "", "remote unavailable")
        return runner(cwd, *args, **kwargs)

    candidate.runner = unknown
    with pytest.raises(GitObservationError, match="remote unavailable"):
        publish(subject)
    assert store.candidate("first") is None
    candidate.runner = runner

    def cut(update, source):
        commit(update, source)
        raise OSError("after intent")

    candidate.commit = cut
    with pytest.raises(OSError, match="after intent"):
        publish(subject)
    pending = store.candidate("first")
    candidate.commit, candidate.runner = commit, unknown
    with pytest.raises(GitObservationError):
        publish(subject)
    assert store.candidate("first") == pending
    assert pushes(subject) == []


def test_concurrent_create_is_rejected_by_real_absence_lease(subject):
    candidate, store, repo, _bare, base, _head, _commands, _admit = subject
    runner = candidate.runner
    rejected = []

    def concurrent(cwd, *args, **kwargs):
        if args[0] == "push":
            ref = args[-1].split(":", 1)[1]
            git(repo, "push", "origin", f"{base}:{ref}")
            result = runner(cwd, *args, **kwargs)
            rejected.append(result.returncode)
            return result
        return runner(cwd, *args, **kwargs)

    candidate.runner = concurrent
    with pytest.raises(CandidateError):
        publish(subject)
    assert rejected and rejected[0] != 0
    assert store.candidate("first").confirmed == 0
    assert remote_ref(repo, "origin", store.candidate("first").ref) == base


@pytest.mark.parametrize("replacement", [False, True])
def test_confirmed_disappearance_or_replacement_never_republishes(subject, replacement):
    created = publish(subject)
    _candidate, _store, repo, _bare, base, _head, _commands, _admit = subject
    git(repo, "push", "--force", "origin",
        f"{base if replacement else ''}:{created.ref}")
    with pytest.raises(CandidateError, match="disappeared or was replaced"):
        publish(subject)
    assert len(pushes(subject)) == 1


def test_same_sha_distinct_executions_without_reuse(subject):
    first = publish(subject)
    subject[7]("second", cycle="first")
    second = publish(subject, "second")
    assert first.checkpoint == second.checkpoint and first.ref != second.ref
    assert subject[1].execution_source("first").candidate_execution == "first"
    assert subject[1].execution_source("second").candidate_execution == "second"
    assert len(pushes(subject)) == 2


def publish_validation(subject):
    store, base, head = subject[1], subject[4], subject[5]
    publication = ReportPublication(
        "first", "e" * 40, "f" * 40, None, None, "review", "b" * 40,
        head, base, "a" * 40, "completed",
    )
    store.replace(store.load(), publications=(publication,))


def test_reuse_requires_exact_published_validation_attribution(subject):
    publish(subject)
    candidate, store, _repo, _bare, base, head, _commands, admit = subject
    admit("second", cycle="first")
    kwargs = dict(validation_execution="first", require_validation=lambda: None,
                  require_checkpoint=lambda: None)
    with pytest.raises(RuntimeStoreError, match="attribution differs"):
        candidate.reuse("second", "first", head, base, **kwargs)
    assert store.execution_source("second") is None
    publish_validation(subject)
    source = candidate.reuse("second", "first", head, base, **kwargs)
    assert source.execution_id == "second" and source.validation_execution == "first"
    assert candidate.reuse("second", "first", head, base, **kwargs) == source
    assert len(pushes(subject)) == 1
    assert store.publication("second") is None  # It still needs its own report/review.


@pytest.mark.parametrize("position", ["base", "head", "forward"])
def test_product_reachable_source_records_actual_tip_without_push(subject, position):
    candidate, store, repo, _bare, base, head, _commands, _admit = subject
    if position == "base":
        head = base
    else:
        tip = head
        if position == "forward":
            tip = git(repo, "commit-tree", f"{head}^{{tree}}", "-p", head,
                      "-m", "forward").stdout.strip()
        git(repo, "push", "origin", f"{tip}:refs/heads/main")
    source = candidate.product_source(
        "first", head, base, "refs/heads/main",
        require_validation=lambda: None, require_checkpoint=lambda: None,
    )
    assert source.product_tip == remote_ref(repo, "origin", "refs/heads/main")
    assert source.candidate_execution is None and source.checkpoint == head
    assert store.candidate("first") is None and pushes(subject) == []


def test_retirement_requires_closed_consumers_and_preserves_product(subject):
    created = publish(subject)
    with pytest.raises(RuntimeStoreError, match="open-cycle consumer"):
        retire(subject)
    assert subject[1].candidate("first") == created
    close(subject)
    removed = retire(subject)
    assert removed.absent and removed.retirement_kind == "reset"
    assert remote_ref(subject[2], "origin", created.ref) is None
    assert remote_ref(subject[2], "origin", "refs/heads/main") == subject[4]
    assert len(pushes(subject)) == 2
    assert retire(subject) == removed
    assert len(pushes(subject)) == 2
    with pytest.raises(CandidateError, match="retired candidate"):
        publish(subject)


@pytest.mark.parametrize("cut", ["before-delete", "after-delete", "after-absence"])
def test_conditional_retirement_restart_cuts(subject, cut):
    created = publish(subject)
    close(subject)
    candidate = subject[0]
    commit, runner = candidate.commit, candidate.runner

    def interrupt_commit(update, source):
        commit(update, source)
        if update.boundary == (
            "authorize-retirement" if cut == "before-delete" else "settle-absence"
        ):
            raise OSError("lost retirement acknowledgement")

    def interrupt_delete(cwd, *args, **kwargs):
        result = runner(cwd, *args, **kwargs)
        if args[0] == "push":
            raise OSError("lost delete response")
        return result

    if cut == "after-delete":
        candidate.runner = interrupt_delete
    else:
        candidate.commit = interrupt_commit
    with pytest.raises(OSError, match="lost"):
        retire(subject)
    candidate.commit, candidate.runner = commit, runner
    assert retire(subject).absent
    assert remote_ref(subject[2], "origin", created.ref) is None
    assert len(pushes(subject)) == 2


def test_released_ref_later_occupant_is_never_deleted(subject):
    created = publish(subject)
    close(subject)
    retire(subject)
    git(subject[2], "push", "origin", f"{subject[4]}:{created.ref}")
    with pytest.raises(CandidateError, match="later occupant"):
        retire(subject)
    assert len(pushes(subject)) == 2
    assert remote_ref(subject[2], "origin", created.ref) == subject[4]


def test_candidate_sql_identity_cas_and_conflict_replacement(subject):
    candidate, store, _repo, _bare, base, head, _commands, _admit = subject
    state, stale = store.observe()
    store.replace(state)
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.advance_candidate(
            state, CandidateUpdate("first", "create", head,
                                   "refs/heads/devlegate/candidate/T-1/first"),
            source=ExecutionSource("first", head, base, "first"),
            expected_revision=stale,
        )
    assert store.candidate("first") is None
    created = publish(subject)
    connection = store._connect(read_only=False)
    try:
        for sql in (
            "UPDATE candidate SET checkpoint = '" + base + "'",
            "UPDATE candidate SET confirmed = 0",
            "DELETE FROM candidate",
            "INSERT OR REPLACE INTO candidate "
            "(creating_execution, checkpoint, ref, absent_before_create) "
            "SELECT creating_execution, checkpoint, ref, 1 FROM candidate",
            "INSERT OR REPLACE INTO execution_source SELECT * FROM execution_source",
            "UPDATE execution_source SET checkpoint = '" + base + "'",
            "DELETE FROM execution_source",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(sql)
            connection.rollback()
    finally:
        connection.close()
    assert candidate.require_available("first") == created
    close(subject)
    removed = retire(subject)
    state, revision = store.observe()
    with pytest.raises(RuntimeStoreError):
        store.advance_candidate(
            state, CandidateUpdate("first", "confirm"), expected_revision=revision,
        )
    assert store.candidate("first") == removed


def test_remote_endpoint_change_refuses_before_intent(subject):
    git(subject[2], "config", "remote.origin.pushurl", "foreign.git")
    with pytest.raises(CandidateError, match="endpoint differs"):
        publish(subject)
    assert subject[1].candidate("first") is None and pushes(subject) == []


def test_source_and_intent_roll_back_together_on_failed_sql_commit(
    subject, monkeypatch,
):
    store = subject[1]
    before = store.observe()

    def fail(_connection):
        raise OSError("candidate transaction failed")

    monkeypatch.setattr(store, "_commit", fail)
    with pytest.raises(RuntimeStoreError, match="candidate transaction failed"):
        publish(subject)
    assert store.observe() == before
    assert store.candidate("first") is None
    assert store.execution_source("first") is None and pushes(subject) == []


def test_reused_candidate_is_held_for_later_cycle(subject):
    created = publish(subject)
    publish_validation(subject)
    close(subject)
    store = subject[1]
    generation = store.resource_for_execution("first").authorization.generation
    store.retire_custody(
        generation, settled=True, expected_revision=store.observe()[1],
    )
    subject[7]("second")
    subject[0].reuse(
        "second", "first", subject[5], subject[4], validation_execution="first",
        require_validation=lambda: None, require_checkpoint=lambda: None,
    )
    with pytest.raises(RuntimeStoreError, match="open-cycle consumer"):
        retire(subject)
    assert subject[1].candidate("first") == created
    close(subject, "second")
    assert retire(subject).absent


@pytest.mark.parametrize("mode", ["reuse", "product"])
def test_unavailable_validation_policy_does_not_infer_success_from_sha(subject, mode):
    candidate, store, _repo, _bare, base, head, _commands, admit = subject

    def unavailable():
        raise CandidateError("validation applicability is unavailable")

    if mode == "reuse":
        publish(subject)
        publish_validation(subject)
        admit("second", cycle="first")
        with pytest.raises(CandidateError, match="validation applicability"):
            candidate.reuse(
                "second", "first", head, base, validation_execution="first",
                require_validation=unavailable, require_checkpoint=lambda: None,
            )
        assert store.execution_source("second") is None
        assert len(pushes(subject)) == 1
    else:
        with pytest.raises(CandidateError, match="validation applicability"):
            candidate.product_source(
                "first", base, base, "refs/heads/main",
                require_validation=unavailable, require_checkpoint=lambda: None,
            )
        assert store.execution_source("first") is None and pushes(subject) == []


def test_product_rewind_is_not_hidden_by_tracking_ref(subject):
    candidate, store, repo, _bare, base, head, _commands, _admit = subject
    git(repo, "push", "origin", f"{head}:refs/heads/main")
    assert resolve_ref_commit(repo, "refs/remotes/origin/main") == head
    git(subject[3], "update-ref", "refs/heads/main", base, head)
    with pytest.raises(CandidateError, match="does not contain exact"):
        candidate.product_source(
            "first", head, base, "refs/heads/main",
            require_validation=lambda: None, require_checkpoint=lambda: None,
        )
    assert store.execution_source("first") is None


def test_foreign_or_unknown_after_retirement_intent_holds_without_delete(subject):
    created = publish(subject)
    close(subject)
    candidate, store, repo, _bare, base, head, _commands, _admit = subject
    commit, runner = candidate.commit, candidate.runner

    def cut(update, source):
        commit(update, source)
        raise OSError("authorized, not deleted")

    candidate.commit = cut
    with pytest.raises(OSError, match="authorized, not deleted"):
        retire(subject)
    authorized = store.candidate("first")
    candidate.commit = commit
    git(repo, "push", "--force", "origin", f"{base}:{created.ref}")
    with pytest.raises(CandidateError, match="foreign"):
        retire(subject)
    assert store.candidate("first") == authorized
    assert len(pushes(subject)) == 1

    def unknown(cwd, *args, **kwargs):
        if args[0] == "ls-remote":
            return CompletedProcess(args, 128, "", "remote unknown")
        return runner(cwd, *args, **kwargs)

    candidate.runner = unknown
    with pytest.raises(GitObservationError, match="remote unknown"):
        retire(subject)
    assert store.candidate("first") == authorized and len(pushes(subject)) == 1
    candidate.runner = runner
    # Even returning to H does not change the retained authorization. Its exact
    # lease is the only permission for a later deletion under exclusive ownership.
    git(repo, "push", "--force", "origin", f"{head}:{created.ref}")
    assert retire(subject).absent


def test_independent_source_consumer_refuses_retirement_before_authorization(subject):
    created = publish(subject)
    close(subject)

    def source_still_needed():
        raise CandidateError("successor transfer still needs this source")

    with pytest.raises(CandidateError, match="successor transfer"):
        subject[0].retire(
            "first", kind="reset", control="d" * 40,
            require_consumers_finished=source_still_needed,
        )
    assert subject[1].candidate("first") == created and len(pushes(subject)) == 1


def test_no_candidate_reassignment_after_closure_or_release(subject):
    created = publish(subject)
    close(subject)
    retire(subject)
    connection = subject[1]._connect(read_only=False)
    try:
        for sql in (
            "INSERT OR REPLACE INTO candidate "
            "(creating_execution, checkpoint, ref, absent_before_create) "
            "SELECT creating_execution, checkpoint, ref, 1 FROM candidate",
            "UPDATE candidate SET absent = 0",
            "UPDATE candidate SET retirement_control = '" + "e" * 40 + "'",
            "UPDATE candidate SET ref = 'refs/heads/devlegate/candidate/T-1/new'",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(sql)
            connection.rollback()
    finally:
        connection.close()
    assert subject[1].candidate("first").ref == created.ref


def test_invalid_git_identity_refuses_before_create_intent(subject):
    subject[7]("invalid..execution", cycle="first")
    with pytest.raises(CandidateError, match="invalid candidate/source Git ref"):
        publish(subject, "invalid..execution")
    assert subject[1].candidate("invalid..execution") is None
    assert pushes(subject) == []


def test_closed_execution_cannot_replay_an_unexecuted_create(subject):
    candidate, store = subject[:2]
    commit = candidate.commit

    def cut(update, source):
        commit(update, source)
        raise OSError("after create intent")

    candidate.commit = cut
    with pytest.raises(OSError, match="after create intent"):
        publish(subject)
    pending = store.candidate("first")
    close(subject)
    candidate.commit = commit
    with pytest.raises(CandidateError, match="current open execution"):
        publish(subject)
    assert store.candidate("first") == pending and pushes(subject) == []
