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
    DeliveryUpdate,
    ReportPublication,
    ResourceAuthorization,
    ReviewDisposition,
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

    def admit(execution="first", *, cycle=None, ticket="T-1"):
        generation = sha256((cycle or execution).encode()).hexdigest()
        resource = ResourceAuthorization(
            generation, execution, ticket, base, str(repo / ".git"),
            str(repo / "work" / ticket / generation),
            f"refs/heads/devlegate/work/{ticket}/{generation}", "origin", str(bare),
            None, False,
        )
        store.admit(
            {"phase": "agent_pending", "execution_id": execution,
             "execution_resource_generation": generation},
            AdmissionRequest(execution, ticket, "a" * 40, "b" * 40, base, cycle),
            expected_revision=store.observe()[1],
            resource=resource if cycle is None else None,
        )
        store.settle_custody(
            generation, base,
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


@pytest.mark.parametrize("endpoint", [
    "https://token@example.com/project.git",
    "https://user:secret@example.com/project.git",
    "ssh://git:secret@example.com/project.git",
    "https://example.com/project.git?token=secret",
    "https://example.com/project.git#secret",
])
def test_publication_locator_refuses_credentials_without_exposing_them(endpoint):
    from devlegate.checkpoint_candidate import publication_address

    with pytest.raises(CandidateError, match="credential-free locator") as failure:
        publication_address(endpoint)
    assert endpoint not in str(failure.value)
    assert "secret" not in str(failure.value)


@pytest.mark.parametrize("endpoint", [
    "https://example.com/project.git", "ssh://git@example.com/project.git",
    "git@example.com:project.git", "/tmp/disposable-project.git",
])
def test_publication_locator_preserves_ordinary_review_address(endpoint):
    from devlegate.checkpoint_candidate import publication_address

    assert publication_address(endpoint) == endpoint


def close(subject, execution="first", *, discard=True, kind="reset"):
    store = subject[1]
    store.settle(
        {"phase": "idle"}, (execution,), expected_revision=store.observe()[1],
        cycle_discard=(execution, kind, "d" * 40) if discard else None,
    )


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
    with pytest.raises(
        RuntimeStoreError, match="cycle disposition|open-cycle consumer",
    ):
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
        generation, execution_id="first", settled=True,
        expected_revision=store.observe()[1],
    )
    subject[7]("second")
    subject[0].reuse(
        "second", "first", subject[5], subject[4], validation_execution="first",
        require_validation=lambda: None, require_checkpoint=lambda: None,
    )
    assert not store.candidate_consumers_settled("first")
    # This is retained evidence, not an outstanding deletion to probe on idle.
    assert store.pending_discard_candidates() == ()
    with pytest.raises(RuntimeStoreError, match="open-cycle consumer"):
        retire(subject)
    assert subject[1].candidate("first") == created
    close(subject, "second")
    assert store.candidate_consumers_settled("first")
    assert store.pending_discard_candidates() == (
        ("first", "reset", "d" * 40), ("second", "reset", "d" * 40),
    )
    assert store.pending_discard_candidates(held_tickets=("T-1",)) == ()
    assert retire(subject).absent
    assert store.pending_discard_candidates() == ()


def test_retained_history_cannot_starve_bounded_discard_replay(subject):
    publish(subject)
    publish_validation(subject)
    candidate, store, _repo, _bare, base, head, commands, admit = subject
    execution = "first"
    # More retained dispositions than the replay bound, all sharing a source
    # still required by the last open cycle. Each association is admitted through
    # the real SQL CAS/identity gates; no trigger or relation is bypassed.
    for index in range(101):
        close(subject, execution)
        generation = store.resource_for_execution(execution).authorization.generation
        store.retire_custody(
            generation, execution_id=execution, settled=True,
            expected_revision=store.observe()[1],
        )
        execution = f"old-{index:03d}"
        admit(execution)
        candidate.reuse(
            execution, "first", head, base, validation_execution="first",
            require_validation=lambda: None, require_checkpoint=lambda: None,
        )
    admit("zz-eligible", ticket="T-2")
    publish(subject, "zz-eligible")
    close(subject, "zz-eligible")
    commands.clear()
    assert store.pending_discard_candidates() == (
        ("zz-eligible", "reset", "d" * 40),
    )
    # SQL-only selection: ordinary retained history causes no remote proof IO.
    assert commands == []
    assert not store.candidate_consumers_settled("first")
    assert store.candidate_consumers_settled("zz-eligible")


@pytest.mark.parametrize("first_done", [False, True])
def test_candidate_release_with_mixed_delivered_and_discarded_consumer_cycles(
    subject, first_done,
):
    created = publish(subject)
    store, head = subject[1], subject[5]
    if first_done:
        complete_delivery(subject, "first", head)
    else:
        publish_validation(subject)
        close(subject, kind="drop")
    generation = store.resource_for_execution("first").authorization.generation
    store.retire_custody(
        generation, execution_id="first", settled=True,
        expected_revision=store.observe()[1],
    )
    subject[7]("second")
    subject[0].reuse(
        "second", "first", head, subject[4], validation_execution="first",
        require_validation=lambda: None, require_checkpoint=lambda: None,
    )
    with pytest.raises(RuntimeStoreError, match="open-cycle consumer"):
        subject[0].retire(
            "first", kind="done" if first_done else "drop", control="d" * 40,
            require_consumers_finished=lambda: None,
        )
    assert store.candidate("first") == created
    assert not store.candidate_consumers_settled("first")
    assert store.pending_discard_candidates() == ()
    if first_done:
        close(subject, "second", kind="reset")
    else:
        complete_delivery(subject, "second", head)
    assert store.candidate_consumers_settled("first")
    assert store.pending_discard_candidates() == (
        (("second", "reset", "d" * 40),) if first_done
        else (("first", "drop", "d" * 40),)
    )
    retired = subject[0].retire(
        "first", kind="reset" if first_done else "done", control="d" * 40,
        require_consumers_finished=lambda: None,
    )
    assert retired.absent
    assert store.pending_discard_candidates() == ()
    assert remote_ref(subject[2], "origin", created.ref) is None
    connection = store._connect(read_only=True)
    try:
        assert connection.execute(
            "SELECT execution_id, completed FROM delivery",
        ).fetchall() == [("first" if first_done else "second", 1)]
        assert connection.execute(
            "SELECT execution_id, kind FROM cycle_discard",
        ).fetchall() == [("second", "reset") if first_done else ("first", "drop")]
    finally:
        connection.close()


def test_native_discard_is_exact_immutable_and_conflict_replacement_safe(subject):
    publish(subject)
    store = subject[1]
    close(subject, kind="drop")
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="conflicting cycle discard replay"):
        store.settle(
            {"phase": "idle"}, ("first",), expected_revision=before[1],
            cycle_discard=("first", "reset", "d" * 40),
        )
    assert store.observe() == before
    connection = store._connect(read_only=False)
    try:
        for statement in (
            "UPDATE cycle_discard SET kind = 'reset'",
            "UPDATE cycle_discard SET authority = '" + "e" * 40 + "'",
            "DELETE FROM cycle_discard",
            "INSERT OR REPLACE INTO cycle_discard SELECT * FROM cycle_discard",
            "REPLACE INTO cycle_discard SELECT * FROM cycle_discard",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(statement)
            connection.rollback()
        assert connection.execute(
            "SELECT execution_id, kind, authority FROM cycle_discard",
        ).fetchall() == [("first", "drop", "d" * 40)]
    finally:
        connection.close()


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


@pytest.mark.parametrize("mode", ["INSERT", "INSERT OR IGNORE", "INSERT OR REPLACE"])
@pytest.mark.parametrize("prior", ["product", "reused"])
def test_native_creator_cannot_already_have_another_source(subject, mode, prior):
    candidate, store, _repo, _bare, base, head, _commands, admit = subject
    execution = "first"
    if prior == "product":
        candidate.product_source(
            execution, base, base, "refs/heads/main",
            require_validation=lambda: None, require_checkpoint=lambda: None,
        )
    else:
        publish(subject)
        publish_validation(subject)
        execution = "second"
        admit(execution, cycle="first")
        candidate.reuse(
            execution, "first", head, base, validation_execution="first",
            require_validation=lambda: None, require_checkpoint=lambda: None,
        )
    source = store.execution_source(execution)
    connection = store._connect(read_only=False)
    try:
        with pytest.raises(
            sqlite3.IntegrityError, match="unique current create intent",
        ):
            connection.execute(
                f"{mode} INTO candidate "
                "(creating_execution, checkpoint, ref, absent_before_create) "
                "VALUES (?, ?, ?, 1)",
                (execution, head, f"refs/heads/devlegate/candidate/T-1/{execution}"),
            )
        connection.rollback()
    finally:
        connection.close()
    assert store.candidate(execution) is None
    assert store.execution_source(execution) == source


@pytest.mark.parametrize("association", ["missing", "wrong-head", "product"])
def test_native_creator_requires_exact_deferred_own_source(subject, association):
    store, base, head = subject[1], subject[4], subject[5]
    connection = store._connect(read_only=False)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO candidate "
                "(creating_execution, checkpoint, ref, absent_before_create) "
                "VALUES ('first', ?, 'refs/heads/devlegate/candidate/T-1/first', 1)",
                (head,),
            )
            if association != "missing":
                connection.execute(
                    "INSERT INTO execution_source VALUES (?, ?, ?, ?, ?, ?, NULL)",
                    ("first", base, base,
                     "first" if association == "wrong-head" else None,
                     None if association == "wrong-head" else "refs/heads/main",
                     None if association == "wrong-head" else base),
                )
            connection.commit()
        connection.rollback()
    finally:
        connection.close()
    assert store.candidate("first") is None
    assert store.execution_source("first") is None


def complete_delivery(subject, execution, head):
    """Settle a real native final subject; Git delivery is proved elsewhere."""
    store, base = subject[1], subject[4]
    publication = ReportPublication(
        execution, "e" * 40, "f" * 40, None, None, "review", "b" * 40,
        head, base, "a" * 40, "completed",
    )
    disposition = ReviewDisposition(
        execution, "accept", "c" * 40, "b" * 40, "b" * 40,
        None, None, (), "applicable", "c" * 40,
    )
    store.replace(
        store.load(), publications=(publication,), dispositions=(disposition,),
    )
    for fields in (
        {"accepted_control": "c" * 40},
        {"product_settled_tip": head},
        {"control_parent": "c" * 40},
        {"done_commit": "d" * 40},
        {"completed": True},
    ):
        state, revision = store.observe()
        state["phase"] = "idle"
        store.advance_delivery(
            state, DeliveryUpdate(execution, **fields), expected_revision=revision,
        )


@pytest.mark.parametrize("final_source", ["changed-candidate", "product"])
def test_done_releases_intermediate_candidate_after_exact_cycle_completion(
    subject, final_source,
):
    created = publish(subject)
    candidate, store, repo, _bare, base, _head, _commands, admit = subject
    admit("second", cycle="first")
    final_head = base
    if final_source == "changed-candidate":
        (repo / "file").write_text("reworked checkpoint\n")
        git(repo, "commit", "-am", "rework")
        final_head = git(repo, "rev-parse", "HEAD").stdout.strip()
        candidate.publish(
            "second", final_head, base, require_checkpoint=lambda: None,
            require_local_source=lambda: None,
        )
    else:
        candidate.product_source(
            "second", base, base, "refs/heads/main",
            require_validation=lambda: None, require_checkpoint=lambda: None,
        )

    def done_retire(require=lambda: None):
        return candidate.retire(
            "first", kind="done", control="d" * 40,
            require_consumers_finished=require,
        )

    with pytest.raises(
        RuntimeStoreError, match="cycle disposition|open-cycle consumer",
    ):
        done_retire()
    assert store.candidate("first") == created
    complete_delivery(subject, "second", final_head)

    def inspection_needs_source():
        raise CandidateError("independent inspection needs intermediate H")

    with pytest.raises(CandidateError, match="independent inspection"):
        done_retire(inspection_needs_source)
    assert store.candidate("first") == created
    assert done_retire().absent
    assert remote_ref(repo, "origin", created.ref) is None
    assert store.execution_source("first").checkpoint == created.checkpoint
    if final_source == "changed-candidate":
        final = store.candidate("second")
        assert remote_ref(repo, "origin", final.ref) == final_head


def test_done_retirement_does_not_invent_delivery_for_a_closed_cycle(subject):
    publish(subject)
    close(subject, discard=False)
    with pytest.raises(RuntimeStoreError, match="cycle disposition|settled consumer"):
        subject[0].retire(
            "first", kind="done", control="d" * 40,
            require_consumers_finished=lambda: None,
        )
    assert subject[1].candidate("first").retirement_kind is None


@pytest.mark.parametrize("remote_effect", [False, True])
@pytest.mark.parametrize("kind", ["reset", "abandonment"])
@pytest.mark.parametrize("cut", ["authorize-retirement", "settle-absence"])
def test_pending_creation_retirement_observes_without_creating(
    subject, remote_effect, kind, cut,
):
    candidate, store, repo, _bare, _base, head, _commands, _admit = subject
    commit, runner = candidate.commit, candidate.runner

    def cut_intent(update, source):
        commit(update, source)
        raise OSError("after create intent")

    def cut_push(cwd, *args, **kwargs):
        result = runner(cwd, *args, **kwargs)
        if args[0] == "push":
            raise OSError("after remote create")
        return result

    if remote_effect:
        candidate.runner = cut_push
    else:
        candidate.commit = cut_intent
    with pytest.raises(OSError):
        publish(subject)
    assert not store.candidate("first").confirmed
    close(subject, kind=kind)
    candidate.runner = runner

    def interrupt(update, source):
        commit(update, source)
        if update.boundary == cut:
            raise OSError("retirement acknowledgement lost")

    candidate.commit = interrupt

    def retire_pending():
        return candidate.retire(
            "first", kind=kind, control="d" * 40,
            require_consumers_finished=lambda: None,
        )

    with pytest.raises(OSError, match="acknowledgement lost"):
        retire_pending()
    candidate.commit = commit
    retired = retire_pending()
    assert retired.absent and retired.confirmed == remote_effect
    assert remote_ref(repo, "origin", retired.ref) is None
    assert len(pushes(subject)) == (2 if remote_effect else 0)
    assert retire_pending() == retired
    with pytest.raises(CandidateError, match="retired candidate"):
        publish(subject)
    assert len(pushes(subject)) == (2 if remote_effect else 0)
    assert store.execution_source("first").checkpoint == head


@pytest.mark.parametrize("observation", ["foreign", "unknown"])
def test_pending_creation_retirement_preserves_unresolved_intent(subject, observation):
    candidate, store, repo, _bare, base, _head, _commands, _admit = subject
    commit, runner = candidate.commit, candidate.runner

    def interrupt(update, source):
        commit(update, source)
        raise OSError("after create intent")

    candidate.commit = interrupt
    with pytest.raises(OSError):
        publish(subject)
    candidate.commit = commit
    pending = store.candidate("first")
    source = store.execution_source("first")
    close(subject)
    if observation == "foreign":
        git(repo, "push", "origin", f"{base}:{pending.ref}")
    else:
        def unknown(cwd, *args, **kwargs):
            if args[0] == "ls-remote":
                return CompletedProcess(args, 128, "", "remote unknown")
            return runner(cwd, *args, **kwargs)

        candidate.runner = unknown
    with pytest.raises((CandidateError, GitObservationError)):
        retire(subject)
    assert store.candidate("first") == pending
    assert store.execution_source("first") == source
    assert pushes(subject) == []


def test_cancelled_unexecuted_intent_never_deletes_a_later_occupant(subject):
    candidate, store, repo, _bare, _base, head, _commands, _admit = subject
    commit = candidate.commit

    def cut_create(update, source):
        commit(update, source)
        raise OSError("after create intent")

    candidate.commit = cut_create
    with pytest.raises(OSError):
        publish(subject)
    close(subject)

    def cut_authorization(update, source):
        commit(update, source)
        raise OSError("after authorization")

    candidate.commit = cut_authorization
    with pytest.raises(OSError):
        retire(subject)
    authorized = store.candidate("first")
    assert authorized.retirement_kind == "reset" and not authorized.confirmed
    git(repo, "push", "origin", f"{head}:{authorized.ref}")
    candidate.commit = commit
    with pytest.raises(CandidateError, match="became occupied"):
        retire(subject)
    assert store.candidate("first") == authorized
    assert remote_ref(repo, "origin", authorized.ref) == head
    assert pushes(subject) == []
    with pytest.raises(RuntimeStoreError, match="no exact eligible subject"):
        store.advance_candidate(
            store.load(), CandidateUpdate("first", "confirm"),
            expected_revision=store.observe()[1],
        )


def test_retirement_reobserves_absence_after_authorizing_unexecuted_intent(subject):
    candidate, store, repo, _bare, base, _head, _commands, _admit = subject
    commit = candidate.commit

    def cut_create(update, source):
        commit(update, source)
        raise OSError("after create intent")

    candidate.commit = cut_create
    with pytest.raises(OSError):
        publish(subject)
    close(subject)
    ref = store.candidate("first").ref

    def replace_after_authorization(update, source):
        commit(update, source)
        if update.boundary == "authorize-retirement":
            git(repo, "push", "origin", f"{base}:{ref}")

    candidate.commit = replace_after_authorization
    with pytest.raises(CandidateError, match="became occupied"):
        retire(subject)
    assert not store.candidate("first").absent
    assert remote_ref(repo, "origin", ref) == base
    assert pushes(subject) == []


def test_done_retains_candidate_for_a_reused_open_cycle(subject):
    created = publish(subject)
    candidate, store, repo, _bare, base, head, _commands, admit = subject
    complete_delivery(subject, "first", head)
    generation = store.resource_for_execution("first").authorization.generation
    store.retire_custody(
        generation, execution_id="first", settled=True,
        expected_revision=store.observe()[1],
    )
    admit("second")
    candidate.reuse(
        "second", "first", head, base, validation_execution="first",
        require_validation=lambda: None, require_checkpoint=lambda: None,
    )
    with pytest.raises(RuntimeStoreError, match="open-cycle consumer"):
        candidate.retire(
            "first", kind="done", control="d" * 40,
            require_consumers_finished=lambda: None,
        )
    assert store.candidate("first") == created
    complete_delivery(subject, "second", head)
    assert candidate.retire(
        "first", kind="done", control="d" * 40,
        require_consumers_finished=lambda: None,
    ).absent
    assert remote_ref(repo, "origin", created.ref) is None
