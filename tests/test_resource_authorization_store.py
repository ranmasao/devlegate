# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real SQLite proof boundaries for logical resource authorization."""

import sqlite3
from dataclasses import replace

import pytest

from devlegate.runtime_store import (
    AdmissionRequest,
    ReservedResourceAssignment,
    ResourceAuthorization,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)


def resource(execution="first", generation="1" * 64, **changes):
    return replace(ResourceAuthorization(
        generation=generation, execution_id=execution, ticket_id="TASK-1",
        effective_base="c" * 40, common_dir="/repo/.git", worktree_path="/work/TASK-1",
        local_ref="refs/heads/devlegate/work/TASK-1", remote_name="origin",
        remote_endpoint="/remote", prior_local=None, prior_path_exists=False,
    ), **changes)


def admission(intent, *, cycle=None, **changes):
    return replace(AdmissionRequest(
        intent.execution_id, intent.ticket_id, "a" * 40, "b" * 40, "c" * 40, cycle,
    ), **changes)


def admit(store, intent, *, cycle=None, request=None):
    store.admit({
        "phase": "agent_pending", "execution_id": intent.execution_id,
        "execution_resource_generation": intent.generation,
    }, request or admission(intent, cycle=cycle),
        resource=intent if intent.reservation is None else None,
        expected_revision=store.observe()[1])


def pending(source, target):
    return {
        "phase": "idle", "execution_id": source.execution_id,
        "execution_resource_generation": source.generation,
        "transfer_progress": {"active_generation": target.generation},
    }


def materialize(store, intent):
    """Store-level effect input; owner tests supply the real Git observation."""
    revision = store.observe()[1]
    if intent.transfer_origin is not None:
        store.record_installation(intent.generation, intent.effective_base,
                                  retired=False, expected_revision=revision)
        store.record_installation(intent.generation, intent.effective_base,
                                  retired=True, expected_revision=revision)
    store.settle_custody(intent.generation, intent.effective_base,
                         predecessor=intent.predecessor_generation,
                         expected_revision=revision)


def reservation(source, *, execution="target", generation="2" * 64):
    return resource(
        execution, generation, effective_base="d" * 40,
        predecessor_generation=source.generation, transfer_origin="e" * 64,
        reservation=ReservedResourceAssignment("a" * 40, "b" * 40, "c" * 40),
        prior_path_exists=True, prior_local="f" * 40,
        prior_registration=(
            ("branch", "devlegate/work/TASK-1"), ("head", "f" * 40),
            ("path", "/work/TASK-1"),
        ),
    )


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

    monkeypatch.setattr(store, "_commit", observe_before_commit)
    admit(store, first)
    monkeypatch.setattr(store, "_commit", commit)
    subject = reader.resource_for_generation(first.generation)
    assert subject.authorization == first
    assert subject.admission == reader.execution(first.execution_id)
    assert reader.resource_for_execution(first.execution_id) == subject
    admit(store, first)
    assert reader.resource_for_execution(first.execution_id) == subject
    assert not (tmp_path / "bindings").exists()
    with store._connect(read_only=True) as connection:
        assert connection.execute(
            "SELECT count(*) FROM resource_intent",
        ).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (1,)
        for column, value in (("generation", first.generation),
                              ("execution_id", first.execution_id)):
            plan = connection.execute(
                f"EXPLAIN QUERY PLAN SELECT * FROM resource_intent WHERE {column} = ?",
                (value,),
            ).fetchall()
            assert any("SEARCH" in row[3] and "INDEX" in row[3] for row in plan)


@pytest.mark.parametrize("boundary", ["admission", "reservation", "link"])
def test_commit_failure_rolls_back_all_resource_and_admission_facts(
    tmp_path, monkeypatch, boundary,
):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    target = reservation(first)
    if boundary != "admission":
        admit(store, first)
        materialize(store, first)
    if boundary == "link":
        store.reserve_resource(pending(first, target), target,
                               expected_revision=store.observe()[1])
        materialize(store, target)
    before = store.observe()

    def fail(_connection):
        raise RuntimeError("crash before commit")

    monkeypatch.setattr(store, "_commit", fail)
    with pytest.raises(RuntimeStoreError, match="crash before commit"):
        if boundary == "reservation":
            store.reserve_resource(pending(first, target), target,
                                   expected_revision=before[1])
        elif boundary == "link":
            admit(store, target, cycle=first.execution_id)
        else:
            admit(store, first)
    fresh = SQLiteRuntimeStore(tmp_path, "project")
    assert fresh.observe() == before
    if boundary == "admission":
        assert fresh.find_execution(first.execution_id) is None
        with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
            fresh.resource_for_execution(first.execution_id)
    else:
        assert fresh.open_cycle(first.ticket_id).execution_id == first.execution_id
        assert fresh.find_execution(target.execution_id) is None
        if boundary == "link":
            assert fresh.resource_for_execution(target.execution_id).admission is None
        else:
            with pytest.raises(RuntimeStoreError, match="missing resource"):
                fresh.resource_for_execution(target.execution_id)


def test_transfer_reservation_links_only_at_exact_actual_admission(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = reservation(first)
    state = pending(first, target)
    store.reserve_resource(state, target, expected_revision=store.observe()[1])
    reserved = store.resource_for_execution(target.execution_id)
    assert reserved.authorization == target
    assert reserved.admission is None
    assert store.find_execution(target.execution_id) is None
    assert store.open_cycle(first.ticket_id).execution_id == first.execution_id
    store.reserve_resource(state, target, expected_revision=store.observe()[1])
    assert store.resource_for_execution(target.execution_id) == reserved
    assert store.custody(first.generation)[0] == "current"
    assert store.custody(target.generation) == ("pending", None)
    with pytest.raises(RuntimeStoreError, match="settled current installation"):
        admit(store, target, cycle=first.execution_id)
    materialize(store, target)
    assert store.custody(first.generation)[0] == "released"

    # Reservation records original admission separately from the effective target.
    for changed in ({"admitted_control": "f" * 40},
                    {"admitted_spec_blob": "f" * 40},
                    {"admitted_base": target.effective_base}, {"ticket_id": "TASK-2"}):
        before = store.observe()
        with pytest.raises(RuntimeStoreError, match="identity differs|exact open"):
            admit(store, target, request=admission(
                target, cycle=first.execution_id, **changed,
            ))
        assert store.observe() == before
        assert store.find_execution(target.execution_id) is None
    admit(store, target, cycle=first.execution_id)
    linked = store.resource_for_execution(target.execution_id)
    assert linked.authorization == target
    assert linked.admission.admitted_base == "c" * 40
    assert linked.authorization.effective_base == "d" * 40
    assert linked.admission.predecessor_id == first.execution_id
    admit(store, target, cycle=first.execution_id)
    assert store.resource_for_execution(target.execution_id) == linked


def test_worker_admission_is_exact_execution_evidence_not_custody(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    revision = store.observe()[1]
    assert not store.worker_admitted(first.execution_id)
    with pytest.raises(RuntimeStoreError, match="exact live execution permission"):
        store.admit_worker_operation(first.execution_id, expected_revision=revision)
    materialize(store, first)
    custody = store.custody(first.generation)
    store.admit_worker_operation(first.execution_id, expected_revision=revision)
    reader = SQLiteRuntimeStore(tmp_path, "project")
    assert reader.worker_admitted(first.execution_id)
    assert reader.custody(first.generation) == custody
    # Lost acknowledgement is idempotent for the same live permission. It does
    # not stand in for the independent process launch or retirement journal.
    store.admit_worker_operation(first.execution_id, expected_revision=revision)
    with reader._connect(read_only=False) as connection:
        assert connection.execute(
            "SELECT * FROM execution_worker_admission",
        ).fetchall() == [(first.execution_id,)]
        assert "worker_admitted" not in {
            row[1] for row in connection.execute("PRAGMA table_info(resource_custody)")
        }
        for statement in (
            "UPDATE execution_worker_admission SET execution_id = 'other'",
            "DELETE FROM execution_worker_admission",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="immutable|retained"):
                connection.execute(statement)
    second = resource("second", "2" * 64, predecessor_generation=first.generation)
    admit(store, second, cycle=first.execution_id)
    with pytest.raises(RuntimeStoreError, match="revision changed"):
        store.admit_worker_operation(second.execution_id, expected_revision=revision)
    materialize(store, second)
    revision = store.observe()[1]
    with pytest.raises(RuntimeStoreError, match="exact live execution permission"):
        store.admit_worker_operation(first.execution_id, expected_revision=revision)
    assert reader.worker_admitted(first.execution_id)
    assert not reader.worker_admitted(second.execution_id)
    store.admit_worker_operation(second.execution_id, expected_revision=revision)
    assert reader.worker_admitted(second.execution_id)
    store.settle({**store.load(), "phase": "idle"}, (second.execution_id,),
                 expected_revision=revision)
    with pytest.raises(RuntimeStoreError, match="exact live execution permission"):
        store.admit_worker_operation(
            second.execution_id, expected_revision=store.observe()[1],
        )
    assert reader.worker_admitted(second.execution_id)


def test_worker_admission_commit_failure_has_no_custody_effect(tmp_path, monkeypatch):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    revision = store.observe()[1]
    custody = store.custody(first.generation)

    def fail(_connection):
        raise sqlite3.OperationalError("interrupted worker admission commit")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_commit", fail)
        with pytest.raises(RuntimeStoreError, match="interrupted worker admission"):
            store.admit_worker_operation(first.execution_id, expected_revision=revision)
    reader = SQLiteRuntimeStore(tmp_path, "project")
    assert not reader.worker_admitted(first.execution_id)
    assert reader.custody(first.generation) == custody
    store.admit_worker_operation(first.execution_id, expected_revision=revision)
    assert reader.worker_admitted(first.execution_id)


def test_installation_effects_are_operation_facts_with_exact_replay(
    tmp_path, monkeypatch,
):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = reservation(first)
    store.reserve_resource(pending(first, target), target,
                           expected_revision=store.observe()[1])
    revision = store.observe()[1]
    candidate = "f" * 40
    assert store.installation(target.generation) == (None, False)

    def fail(_connection):
        raise sqlite3.OperationalError("interrupted installation commit")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_commit", fail)
        with pytest.raises(RuntimeStoreError, match="interrupted installation commit"):
            store.record_installation(target.generation, candidate, retired=False,
                                      expected_revision=revision)
    reader = SQLiteRuntimeStore(tmp_path, "project")
    assert reader.installation(target.generation) == (None, False)
    store.record_installation(target.generation, candidate, retired=False,
                              expected_revision=revision)
    assert reader.installation(target.generation) == (candidate, False)
    store.record_installation(target.generation, candidate, retired=False,
                              expected_revision=revision)
    with pytest.raises(RuntimeStoreError, match="invalid resource custody transition"):
        store.settle_custody(target.generation, candidate,
                             predecessor=first.generation, expected_revision=revision)
    assert reader.custody(first.generation)[0] == "current"
    with reader._connect(read_only=False) as connection:
        assert not {"install_head", "source_retired"} & {
            row[1] for row in connection.execute("PRAGMA table_info(resource_custody)")
        }
        assert connection.execute(
            "SELECT * FROM workspace_installation",
        ).fetchall() == [(target.generation, candidate, 0)]
        for statement in (
            "DELETE FROM workspace_installation",
            "UPDATE workspace_installation SET candidate = '" + "a" * 40 + "'",
            "INSERT OR REPLACE INTO workspace_installation VALUES ('"
            + target.generation + "', '" + "a" * 40 + "', 0)",
        ):
            with pytest.raises(sqlite3.IntegrityError,
                               match="retained|monotonic|intent"):
                connection.execute(statement)
    store.record_installation(target.generation, candidate, retired=True,
                              expected_revision=revision)
    with pytest.raises(RuntimeStoreError, match="claim differs"):
        store.record_installation(target.generation, candidate, retired=False,
                                  expected_revision=revision)
    store.settle_custody(target.generation, candidate, predecessor=first.generation,
                         expected_revision=revision)
    assert reader.installation(target.generation) == (candidate, True)
    with pytest.raises(RuntimeStoreError, match="pending operation"):
        store.record_installation(target.generation, candidate, retired=True,
                                  expected_revision=revision)


def test_resource_owner_cas_and_immutable_identity_refuse_retargeting(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    stale = store.observe()[1]
    target = reservation(first)
    state = pending(first, target)
    store.reserve_resource(state, target, expected_revision=stale)
    for changed in (target, replace(target, generation="3" * 64)):
        with pytest.raises(RuntimeStoreError, match="generation changed"):
            store.reserve_resource(
                pending(first, changed), changed, expected_revision=stale,
            )
    before = store.observe()
    for changed in (replace(target, effective_base="f" * 40),
                    replace(target, execution_id="different")):
        with pytest.raises(RuntimeStoreError, match="identity changed"):
            store.reserve_resource(state, changed, expected_revision=before[1])
        assert store.observe() == before
    reused_execution = replace(target, generation="3" * 64)
    with pytest.raises(RuntimeStoreError, match="UNIQUE"):
        store.reserve_resource(pending(first, reused_execution), reused_execution,
                               expected_revision=before[1])
    assert store.observe() == before


def test_superseded_reservation_is_retained_and_cannot_be_linked(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    old = reservation(first)
    new = reservation(first, execution="new-target", generation="3" * 64)
    for target in (old, new):
        store.reserve_resource(pending(first, target), target,
                               expected_revision=store.observe()[1])
    with pytest.raises(RuntimeStoreError, match="settled current installation"):
        admit(store, old, cycle=first.execution_id)
    assert store.find_execution(old.execution_id) is None
    assert store.resource_for_execution(old.execution_id).admission is None
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="requires atomic reservation"):
        store.replace(pending(first, old), expected_revision=before[1])
    with pytest.raises(RuntimeStoreError, match="cannot be reused"):
        store.reserve_resource(pending(first, old), old, expected_revision=before[1])
    assert store.observe() == before
    materialize(store, new)
    admit(store, new, cycle=first.execution_id)
    assert store.execution(new.execution_id).predecessor_id == first.execution_id


def test_transfer_reservation_cannot_cross_a_closed_and_reopened_cycle(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = reservation(first)
    state = pending(first, target)
    store.reserve_resource(state, target, expected_revision=store.observe()[1])
    materialize(store, target)
    store.settle(state, (first.execution_id,), expected_revision=store.observe()[1])
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="identity differs"):
        # A first admission would open another cycle. It must not consume the old
        # cycle's pending reservation even with equal ticket/control/spec/base.
        admit(store, target)
    assert store.observe() == before
    assert store.find_execution(target.execution_id) is None
    assert store.resource_for_execution(target.execution_id).admission is None
    another = reservation(first, execution="another", generation="3" * 64)
    with pytest.raises(RuntimeStoreError, match="pending transfer source"):
        store.reserve_resource(pending(first, another), another,
                               expected_revision=store.observe()[1])


def test_relation_constraints_and_read_only_missing_lookup(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    with pytest.raises(RuntimeStoreError):
        store.resource_for_generation("1" * 64)
    assert not store.path.exists()
    first = resource()
    admit(store, first)
    with store._connect(read_only=False) as connection:
        for table in ("resource_intent", "resource_admission"):
            for mutation in (f"DELETE FROM {table}",
                             f"UPDATE {table} SET generation = 'different'"):
                with pytest.raises(sqlite3.IntegrityError, match="immutable|retained"):
                    connection.execute(mutation)
    before = store.observe()
    # Files and equal base/checkpoint values cannot supply an absent relation.
    orphan = tmp_path / "bindings" / ("9" * 64)
    orphan.mkdir(parents=True)
    (orphan / "intent.json").write_text('{"execution_id": "orphan"}')
    for lookup, key in ((store.resource_for_execution, "orphan"),
                        (store.resource_for_generation, "9" * 64)):
        with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
            lookup(key)
    assert store.observe() == before


@pytest.mark.parametrize("changes", [
    {"generation": "x" * 64}, {"effective_base": "bad"},
    {"common_dir": "relative"}, {"worktree_path": "relative"},
    {"local_ref": "HEAD"}, {"remote_endpoint": ""},
    {"prior_local": "bad"},
    {"transfer_origin": "bad"}, {"prior_path_exists": 2},
])
def test_invalid_resource_rolls_back_ordinary_admission(tmp_path, changes):
    store = SQLiteRuntimeStore(tmp_path, "project")
    intent = resource(**changes)
    with pytest.raises(RuntimeStoreError):
        admit(store, intent)
    assert store.find_execution(intent.execution_id) is None
    assert store.open_cycle(intent.ticket_id) is None
    assert store.observe() == ({"phase": "idle"}, "missing")


def test_ordinary_intent_requires_link_at_commit_not_a_later_commit(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    store.probe()
    intent = resource()
    connection = store._connect(read_only=False)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO resource_intent VALUES ("
            + ", ".join("?" for _ in intent.columns()) + ")", intent.columns(),
        )
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.commit()
        connection.rollback()
    finally:
        connection.close()
    with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
        store.resource_for_generation(intent.generation)


def test_foreign_predecessor_and_stale_link_are_refused(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource()
    admit(store, first)
    materialize(store, first)
    target = reservation(first)
    before = store.observe()
    foreign = replace(target, ticket_id="TASK-2")
    with pytest.raises(RuntimeStoreError, match="predecessor identity differs"):
        store.reserve_resource(pending(first, foreign), foreign,
                               expected_revision=before[1])
    assert store.observe() == before
    store.reserve_resource(pending(first, target), target,
                           expected_revision=before[1])
    stale = store.observe()[1]
    store.replace(store.load(), expected_revision=stale)
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.admit({
            "phase": "agent_pending", "execution_id": target.execution_id,
            "execution_resource_generation": target.generation,
        }, admission(target, cycle=first.execution_id), expected_revision=stale)
    assert store.find_execution(target.execution_id) is None
    assert store.resource_for_execution(target.execution_id).admission is None


@pytest.mark.parametrize("missing", ["schema", "intent", "admission"])
def test_missing_relation_never_falls_back_to_other_state(tmp_path, missing):
    store = SQLiteRuntimeStore(tmp_path, "project")
    intent = resource()
    admit(store, intent)
    with sqlite3.connect(store.path) as connection:
        if missing == "schema":
            connection.execute("DROP TABLE resource_admission")
        elif missing == "intent":
            connection.execute("DROP TRIGGER resource_intent_no_delete")
            connection.execute("DELETE FROM resource_intent")
        else:
            connection.execute("DROP TRIGGER resource_admission_no_delete")
            connection.execute("DELETE FROM resource_admission")
    # Schema tampering itself is refused, before attempting an authority lookup.
    with pytest.raises(RuntimeStoreError, match="schema is incomplete"):
        store.resource_for_generation(intent.generation)


def test_ticket_inventory_is_bounded_and_not_execution_chronology(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = resource(generation="3" * 64)
    second = resource("second", "1" * 64, predecessor_generation=first.generation)
    admit(store, first)
    materialize(store, first)
    admit(store, second, cycle=first.execution_id)
    assert second.effective_base == first.effective_base
    assert store.resource_for_execution(first.execution_id).authorization == first
    assert store.resource_for_execution(second.execution_id).authorization == second
    page = store.resources_for_ticket(first.ticket_id, limit=1)
    assert [subject.authorization for subject in page] == [second]
    assert [subject.authorization for subject in store.resources_for_ticket(
        first.ticket_id, after=page[-1].authorization.generation, limit=1,
    )] == [first]
    assert store.resources_for_ticket("TASK-unrelated") == ()
    with pytest.raises(RuntimeStoreError, match="limit"):
        store.resources_for_ticket(first.ticket_id, limit=101)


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
    reopened = SQLiteRuntimeStore(tmp_path, "project")
    assert reopened.resource_for_execution(intent.execution_id).authorization == intent
    with reopened._connect(read_only=True) as connection:
        columns = [row[1] for row in connection.execute(
            "PRAGMA table_info(resource_intent)",
        )]
        assert "prior_registration" not in columns
        assert connection.execute(
            "SELECT registration_path, registration_head, registration_branch, "
            "registration_bare, registration_detached, registration_locked, "
            "registration_prunable FROM resource_intent WHERE generation = ?",
            (intent.generation,),
        ).fetchone() == tuple(fields.get(key) for key in (
            "path", "head", "branch", "bare", "detached", "locked", "prunable",
        ))
    admit(store, intent)
    assert reopened.resource_for_generation(intent.generation).authorization == intent
    before = store.observe()
    changed = replace(intent, prior_registration=tuple(
        {**fields, "locked": "changed"}.items(),
    ))
    with pytest.raises(RuntimeStoreError, match="identity changed"):
        admit(store, changed)
    assert store.observe() == before


@pytest.mark.parametrize("registration", [
    ("/work/TASK-1", None, "work/TASK-1", None, None, None, None),
    ("/work/TASK-1", "f" * 40, None, None, None, None, None),
    ("/work/TASK-1", "f" * 40, "work/TASK-1", None, "", None, None),
    ("/work/TASK-1", "f" * 40, None, "not-a-flag", None, None, None),
    (None, None, None, None, None, "", None),
])
def test_registration_sql_rejects_incomplete_or_conflicting_records(
    tmp_path, registration,
):
    store = SQLiteRuntimeStore(tmp_path, "project")
    store.probe()
    intent = resource()
    columns = intent.columns()
    with store._connect(read_only=False) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            connection.execute(
                "INSERT INTO resource_intent VALUES ("
                + ", ".join("?" for _ in columns) + ")",
                (*columns[:11], *registration, *columns[18:]),
            )
    with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
        store.resource_for_generation(intent.generation)
