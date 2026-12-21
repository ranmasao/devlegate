# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real SQLite boundaries for cycle custody and actual installation operations."""

import sqlite3
from dataclasses import replace

import pytest
from native_worker_support import native_admission

from devlegate.runtime_store import (
    AdmissionRequest,
    ReservedResourceAssignment,
    ResourceAuthorization,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)
from devlegate.workspace_application import ApplicationIdentity, DependencyIdentity


def resource(execution="first", generation="1" * 64, **changes):
    return replace(ResourceAuthorization(
        generation=generation, execution_id=execution, ticket_id="TASK-1",
        effective_base="c" * 40, common_dir="/repo/.git",
        worktree_path=f"/work/TASK-1/{generation}",
        local_ref=f"refs/heads/devlegate/work/TASK-1/{generation}",
        remote_name="origin", remote_endpoint="/remote",
        prior_local=None, prior_path_exists=False,
    ), **changes)


def admit(store, subject, *, cycle=None):
    store.admit({
        "phase": "agent_pending", "execution_id": subject.execution_id,
        "execution_resource_generation": subject.generation,
    }, AdmissionRequest(subject.execution_id, subject.ticket_id, "a" * 40,
                        "b" * 40, subject.effective_base, cycle),
        resource=subject if cycle is None or subject.installation_attempt else None,
        expected_revision=store.observe()[1])


def materialize(store, subject):
    store.settle_custody(subject.generation, subject.effective_base,
                         expected_revision=store.observe()[1])


def operation(source, *, execution="target", attempt="2" * 64):
    return replace(
        source, execution_id=execution, effective_base="d" * 40,
        installation_attempt=attempt, source_execution=source.execution_id,
        source_checkpoint="f" * 40, transfer_origin="e" * 64,
        reservation=ReservedResourceAssignment("a" * 40, "b" * 40, "d" * 40),
    )


def reserve(store, source, target):
    store.reserve_resource({
        "phase": "idle", "execution_id": source.execution_id,
        "execution_resource_generation": source.generation,
        "transfer_progress": {"active_installation": target.installation_attempt},
    }, target, expected_revision=store.observe()[1])


def install(store, target, *, applied=False, settled=False, candidate="f" * 40):
    store.record_installation(target.installation_attempt, candidate,
                              applied=applied, settled=settled,
                              application=ApplicationIdentity("a" * 64),
                              expected_revision=store.observe()[1])


def test_admission_is_atomic_and_replay_uses_indexed_authorization(
    tmp_path, monkeypatch,
):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    reader = SQLiteRuntimeStore(tmp_path, "project")
    commit = store._commit

    def observe_before_commit(connection):
        assert reader.find_execution(first.execution_id) is None
        with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
            reader.resource_for_generation(first.generation)
        assert reader.load() == {"phase": "idle"}
        commit(connection)

    with monkeypatch.context() as patch:
        patch.setattr(store, "_commit", observe_before_commit)
        admit(store, first)
    subject = reader.resource_for_execution(first.execution_id)
    assert subject.authorization == first
    assert subject.admission == reader.execution(first.execution_id)
    admit(store, first)
    assert reader.resource_for_execution(first.execution_id) == subject
    with store._connect(read_only=True) as connection:
        assert connection.execute(
            "SELECT count(*) FROM resource_intent",
        ).fetchone() == (1,)
        for column, value in (("generation", first.generation),
                              ("execution_id", first.execution_id)):
            plan = connection.execute(
                f"EXPLAIN QUERY PLAN SELECT * FROM resource_intent WHERE {column} = ?",
                (value,),
            ).fetchall()
            assert any("SEARCH" in row[3] and "INDEX" in row[3] for row in plan)


@pytest.mark.parametrize("boundary", ["admission", "reservation", "link", "effect"])
def test_commit_failure_rolls_back_exact_facts(tmp_path, monkeypatch, boundary):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    target = operation(first)
    if boundary != "admission":
        admit(store, first)
        materialize(store, first)
    if boundary in {"link", "effect"}:
        reserve(store, first, target)
    if boundary == "link":
        install(store, target, applied=True, settled=True)
    before = store.observe()

    def fail(_connection):
        raise sqlite3.OperationalError("interrupted commit")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_commit", fail)
        with pytest.raises((RuntimeStoreError, sqlite3.OperationalError),
                           match="interrupted"):
            if boundary == "admission":
                admit(store, first)
            elif boundary == "reservation":
                reserve(store, first, target)
            elif boundary == "effect":
                install(store, target)
            else:
                admit(store, target, cycle=first.execution_id)
    assert SQLiteRuntimeStore(tmp_path, "project").observe() == before
    assert store.find_execution(target.execution_id) is None
    if boundary == "effect":
        assert store.installation(target.installation_attempt) == (None, False, False)


def test_installation_has_independent_identity_and_monotonic_replay(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = operation(first)
    reserve(store, first, target)
    original_custody = store.custody(first.generation)
    assert target.installation_attempt != first.generation
    assert store.resource_for_operation(target.installation_attempt).admission is None
    assert store.find_execution(target.execution_id) is None
    assert store.installation(target.installation_attempt) == (None, False, False)
    install(store, target)
    install(store, target)
    with pytest.raises(RuntimeStoreError, match="replay differs"):
        install(store, target, candidate="a" * 40)
    install(store, target, applied=True)
    with pytest.raises(RuntimeStoreError, match="replay differs"):
        install(store, target)
    install(store, target, applied=True, settled=True)
    install(store, target, applied=True, settled=True)
    assert store.installation_application(target.installation_attempt) == (
        ApplicationIdentity("a" * 64)
    )
    admit(store, target, cycle=first.execution_id)
    admitted = store.resource_for_execution(target.execution_id)
    assert admitted.authorization.effective_base == target.effective_base
    assert admitted.authorization.installation_attempt == target.installation_attempt
    assert admitted.admission.predecessor_id == first.execution_id
    assert store.resource_for_execution(first.execution_id).authorization == first
    assert store.custody(first.generation) == original_custody
    with store._connect(read_only=False) as connection:
        assert connection.execute(
            "SELECT count(*) FROM resource_intent",
        ).fetchone() == (1,)
        assert connection.execute(
            "SELECT candidate, application_policy, applied, settled "
            "FROM workspace_installation",
        ).fetchone() == ("f" * 40, "a" * 64, 1, 1)
        for statement in (
            "DELETE FROM workspace_installation",
            "UPDATE workspace_installation SET target = '" + "a" * 40 + "'",
            "UPDATE workspace_installation SET candidate = '" + "a" * 40 + "'",
            "UPDATE workspace_installation SET settled = 0",
            "UPDATE workspace_installation SET application_policy = '" + "b" * 64 + "'",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="retained|rewritten"):
                connection.execute(statement)


def test_admitted_application_cannot_be_superseded_into_another_effect(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = operation(first)
    reserve(store, first, target)
    install(store, target)
    before = store.observe()
    with pytest.raises(RuntimeStoreError,
                       match="must settle or receive exact disposition"):
        reserve(store, first, operation(first, execution="other", attempt="3" * 64))
    assert store.observe() == before


@pytest.mark.parametrize("effect", ["change", "add", "remove"])
def test_dependency_intent_is_atomic_typed_and_immutable(tmp_path, effect):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = operation(first)
    reserve(store, first, target)
    empty = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    fact = DependencyIdentity("deps/library", empty if effect == "add" else "1" * 40,
                              empty if effect == "remove" else "2" * 40,
                              "3" * 64, effect)
    application = ApplicationIdentity("a" * 64, (fact,))
    revision = store.observe()[1]
    with pytest.raises(RuntimeStoreError, match="revision changed"):
        store.record_installation(
            target.installation_attempt, "f" * 40, applied=False,
            expected_revision="sqlite:0", application=application,
        )
    assert store.installation(target.installation_attempt) == (None, False, False)
    store.record_installation(
        target.installation_attempt, "f" * 40, applied=False,
        expected_revision=revision, application=application,
    )
    assert store.installation_application(target.installation_attempt) == application
    with pytest.raises(RuntimeStoreError, match="dependency application identity"):
        install(store, target)
    with store._connect(read_only=False) as connection:
        assert connection.execute("SELECT * FROM workspace_dependency").fetchall() == [
            (target.installation_attempt, fact.path, fact.before, fact.after,
             fact.policy, fact.effect),
        ]
        for statement in (
            "DELETE FROM workspace_dependency",
            "UPDATE workspace_dependency SET path = 'other'",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="retained|rewritten"):
                connection.execute(statement)
    assert store.installation(target.installation_attempt) == ("f" * 40, False, False)
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, first.execution_id))


def test_superseded_operation_cannot_mutate_or_retarget(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    old, new = operation(first), operation(first, execution="new", attempt="3" * 64)
    reserve(store, first, old)
    stale = store.observe()[1]
    reserve(store, first, new)
    with pytest.raises(RuntimeStoreError, match="superseded"):
        store.installation(old.installation_attempt, current=True)
    with pytest.raises(RuntimeStoreError, match="replay differs"):
        install(store, old)
    with pytest.raises(RuntimeStoreError, match="intent replay differs"):
        reserve(store, first, replace(new, effective_base="a" * 40))
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.reserve_resource(store.load(), new, expected_revision=stale)
    assert store.resource_for_operation(old.installation_attempt).admission is None
    install(store, new, applied=True, settled=True)
    admit(store, new, cycle=first.execution_id)
    store.settle({"phase": "idle"}, (new.execution_id,),
                 expected_revision=store.observe()[1])
    with pytest.raises(RuntimeStoreError, match="permission"):
        install(store, new, applied=True, settled=True)


@pytest.mark.parametrize("admit_before_install", [False, True])
def test_worker_requires_settled_linked_installation(tmp_path, admit_before_install):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = operation(first)
    if admit_before_install:
        admit(store, target, cycle=first.execution_id)
    else:
        reserve(store, first, target)
    execution = target.execution_id if admit_before_install else first.execution_id
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, execution))
    with store._connect(read_only=False) as connection:
        from devlegate.worker_attempt import admit_attempt

        with pytest.raises(sqlite3.IntegrityError,
                           match="invalid worker attempt admission"):
            admit_attempt(connection, native_admission(store, execution))
    install(store, target, applied=True, settled=True)
    if not admit_before_install:
        with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
            store.admit_worker_attempt(native_admission(store, first.execution_id))
        admit(store, target, cycle=first.execution_id)
    store.admit_worker_attempt(native_admission(store, target.execution_id))
    assert store.worker_admitted(target.execution_id)
    assert not store.worker_admitted(first.execution_id)


def test_worker_admission_is_exact_execution_evidence_not_custody(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, first.execution_id))
    materialize(store, first)
    revision = store.observe()[1]
    store.admit_worker_attempt(native_admission(store, first.execution_id,
                                               revision=revision))
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, first.execution_id,
                                                   revision=revision))
    second = replace(first, execution_id="second")
    admit(store, second, cycle=first.execution_id)
    with pytest.raises(RuntimeStoreError, match="revision changed"):
        store.admit_worker_attempt(native_admission(store, second.execution_id,
                                                   revision=revision))
    revision = store.observe()[1]
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, first.execution_id,
                                                   revision=revision))
    store.admit_worker_attempt(native_admission(store, second.execution_id,
                                               revision=revision))
    assert store.worker_admitted(first.execution_id)
    assert store.worker_admitted(second.execution_id)
    assert store.custody(first.generation) == ("current", first.effective_base)
    target = operation(second)
    admit(store, target, cycle=first.execution_id)
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, target.execution_id))


@pytest.mark.parametrize("changes", [
    {"generation": "x" * 64}, {"effective_base": "bad"},
    {"common_dir": "relative"}, {"worktree_path": "relative"},
    {"local_ref": "HEAD"}, {"remote_endpoint": ""}, {"prior_local": "bad"},
    {"transfer_origin": "bad"}, {"prior_path_exists": 2},
])
def test_invalid_resource_rolls_back_ordinary_admission(tmp_path, changes):
    store = SQLiteRuntimeStore(tmp_path, "project")
    intent = resource(**changes)
    with pytest.raises(RuntimeStoreError):
        admit(store, intent)
    assert store.find_execution(intent.execution_id) is None
    assert store.observe() == ({"phase": "idle"}, "missing")


@pytest.mark.parametrize("flags", [
    {"branch": "work/TASK-1"}, {"detached": ""}, {"bare": ""},
    {"branch": "work/TASK-1", "locked": ""},
    {"branch": "work/TASK-1", "locked": "reason\nwith newline", "prunable": "missing"},
])
def test_registration_is_native_exact_and_retained(tmp_path, flags):
    store = SQLiteRuntimeStore(tmp_path, "project")
    fields = {"path": "/work/TASK-1", "head": "f" * 40, **flags}
    intent = resource(prior_registration=tuple(fields.items()), prior_path_exists=True)
    admit(store, intent)
    assert store.resource_for_execution(intent.execution_id).authorization == intent
    with store._connect(read_only=False) as connection:
        assert "prior_registration" not in {
            row[1] for row in connection.execute("PRAGMA table_info(resource_intent)")
        }
        for statement in ("DELETE FROM resource_intent",
                          "UPDATE resource_intent SET remote_endpoint = 'other'"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable|retained"):
                connection.execute(statement)


def test_missing_relation_never_falls_back_to_files_or_matching_sha(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    with pytest.raises(RuntimeStoreError):
        store.resource_for_generation("1" * 64)
    assert not store.path.exists()
    first = resource()
    admit(store, first)
    orphan = tmp_path / "bindings" / ("9" * 64)
    orphan.mkdir(parents=True)
    (orphan / "intent.json").write_text('{"execution_id": "orphan"}')
    with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
        store.resource_for_execution("orphan")
    with sqlite3.connect(store.path) as connection:
        connection.execute("DROP TABLE workspace_installation")
    with pytest.raises(RuntimeStoreError, match="schema is incomplete"):
        store.resource_for_execution(first.execution_id)
