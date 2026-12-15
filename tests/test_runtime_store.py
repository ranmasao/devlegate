# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import sqlite3
import threading
from dataclasses import replace
from hashlib import sha256

import pytest

from devlegate.runtime_store import (
    AdmissionRequest,
    DeliveryUpdate,
    ReportPublication,
    ResourceAuthorization,
    ReviewDisposition,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)


def test_sqlite_store_missing_state_is_idle_without_creating_database(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    (store.state_dir / "checkout.json").write_text('{"phase":"agent_running"}\n')

    assert store.load() == {"phase": "idle"}
    assert store.observe() == ({"phase": "idle"}, "missing")
    assert not store.path.exists()


def test_sqlite_store_round_trip_and_revisions(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    assert store.path.suffix == ".sqlite3"

    store.replace({"phase": "idle", "handled_remote_head": "abc"})
    assert store.load()["handled_remote_head"] == "abc"
    assert store.observe()[1] == "sqlite:1"
    assert store.observe()[1] == "sqlite:1"
    store.replace({"phase": "idle", "handled_remote_head": "abc"})
    assert store.observe()[1] == "sqlite:2"


def test_sqlite_store_configures_schema_and_pragmas(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    connection = store._connect(read_only=False)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 14
    assert connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'runtime_state'"
    ).fetchone() == ("runtime_state",)
    assert connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name = 'supervision_authority'"
    ).fetchone() == ("supervision_authority",)
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert connection.execute("PRAGMA synchronous").fetchone()[0] == 2
    connection.close()


def test_sqlite_store_enforces_singleton_row(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.replace({"phase": "idle"})
    connection = sqlite3.connect(store.path)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO runtime_state (id, payload, revision) VALUES (2, '{}', 2)"
        )
    connection.close()


def test_sqlite_store_two_instances_see_committed_updates(tmp_path):
    first = SQLiteRuntimeStore(tmp_path, "checkout")
    second = SQLiteRuntimeStore(tmp_path, "checkout")
    first.replace({"phase": "merge_pending"})

    assert second.load() == {"phase": "merge_pending"}
    before = second.observe()[1]
    first.replace({"phase": "agent_pending"})
    assert second.load() == {"phase": "agent_pending"}
    assert second.observe()[1] != before


def test_sqlite_store_rejects_malformed_payload(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    connection = sqlite3.connect(store.path)
    connection.execute(
        "INSERT INTO runtime_state (id, payload, revision) VALUES (1, ?, 1)",
        ("not json",),
    )
    connection.commit()
    connection.close()

    with pytest.raises(RuntimeStoreError):
        store.load()
    with pytest.raises(RuntimeStoreError):
        store.observe()


def test_sqlite_store_failed_commit_keeps_previous_state(tmp_path, monkeypatch):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.replace({"phase": "idle", "revision": "old"})
    monkeypatch.setattr(store, "_commit", lambda _connection: (_ for _ in ()).throw(
        RuntimeError("forced commit failure")
    ))

    with pytest.raises(RuntimeStoreError):
        store.replace({"phase": "idle", "revision": "new"})

    fresh = SQLiteRuntimeStore(tmp_path, "checkout")
    assert fresh.load() == {"phase": "idle", "revision": "old"}
    assert fresh.observe()[1] == "sqlite:1"


def test_sqlite_store_serializes_competing_replacements(tmp_path, monkeypatch):
    first = SQLiteRuntimeStore(tmp_path, "checkout")
    second = SQLiteRuntimeStore(tmp_path, "checkout")
    first.replace({"phase": "idle", "writer": "initial"})
    entered = threading.Event()
    release = threading.Event()
    errors = []
    original_commit = first._commit

    def hold_commit(connection):
        entered.set()
        assert release.wait(5)
        original_commit(connection)

    def write(store, writer):
        try:
            store.replace({"phase": "idle", "writer": writer})
        except Exception as error:
            errors.append(error)

    monkeypatch.setattr(first, "_commit", hold_commit)
    one = threading.Thread(target=write, args=(first, "first"))
    two = threading.Thread(target=write, args=(second, "second"))
    one.start()
    try:
        assert entered.wait(5)
        two.start()
        assert second.observe() == ({"phase": "idle", "writer": "initial"}, "sqlite:1")
    finally:
        release.set()
        one.join(10)
        if two.ident is not None:
            two.join(10)
    assert not one.is_alive() and not two.is_alive()
    assert not errors
    assert second.observe() == ({"phase": "idle", "writer": "second"}, "sqlite:3")


@pytest.mark.parametrize("version", [6, 13])
def test_sqlite_store_rejects_unsupported_schema_version(tmp_path, version):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    connection = sqlite3.connect(store.path)
    connection.execute(f"PRAGMA user_version = {version}")
    connection.commit()
    connection.close()

    with pytest.raises(RuntimeStoreError, match="unsupported"):
        store.load()
    with pytest.raises(RuntimeStoreError, match="unsupported"):
        store.probe()
    with pytest.raises(RuntimeStoreError, match="unsupported"):
        store.replace({"phase": "idle"})
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (version,)
        assert connection.execute("SELECT * FROM runtime_state").fetchall() == []


def test_sqlite_store_persists_only_systemd_authority(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.establish_systemd_authority(
        unit_name="devlegate-unit.service",
        state_key="a" * 64,
        env_file=tmp_path / "repo" / ".env",
        repository=tmp_path / "repo",
    )

    assert store.supervision_authority() == {
        "authority": "systemd",
        "unit_name": "devlegate-unit.service",
        "state_key": "a" * 64,
        "env_file": str(tmp_path / "repo" / ".env"),
        "repository": str(tmp_path / "repo"),
    }
    store.clear_systemd_authority()
    assert store.supervision_authority() is None


def admission(execution="first", *, cycle=None, ticket="TASK-1"):
    return AdmissionRequest(execution, ticket, "a" * 40, "b" * 40, "c" * 40, cycle)


def admit(store, request, *, revision=None):
    generation = sha256(request.execution_id.encode()).hexdigest()
    current = ([s for s in store.live_resources_for_ticket(request.ticket_id)
                if store.custody(s.authorization.generation)[0] == "current"]
               if store.path.exists() else [])
    predecessor = (current[0].authorization.generation if current
                   and current[0].authorization.generation != generation else None)
    if store.path.exists() and store.find_execution(request.execution_id) is not None:
        predecessor = store.resource_for_execution(
            request.execution_id,
        ).authorization.predecessor_generation
    resource = ResourceAuthorization(
        generation, request.execution_id, request.ticket_id, request.admitted_base,
        "/repo/.git", f"/work/{request.ticket_id}",
        f"refs/heads/work/{request.ticket_id}", "origin", "/remote.git",
        None, False,
        predecessor_generation=predecessor,
    )
    store.admit(
        {"phase": "agent_pending", "execution_id": request.execution_id,
         "execution_resource_generation": generation}, request,
        expected_revision=revision or store.observe()[1],
        resource=resource,
    )
    # These are relation tests: model observed preparation/handoff settlement
    # explicitly rather than manufacture simultaneous fresh claims for one slot.
    if store.custody(generation)[0] != "current":
        store.settle_custody(generation, request.admitted_base,
                             predecessor=predecessor,
                             expected_revision=store.observe()[1])


def test_admission_without_resource_rolls_back_all_relations(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="requires resource authorization"):
        store.admit(
            {"phase": "agent_pending", "execution_id": "first"}, admission(),
            expected_revision=before[1],
        )
    assert store.observe() == before
    assert store.find_execution("first") is None
    assert store.open_cycle("TASK-1") is None


def cycle(store, cycle_id):
    connection = store._connect(read_only=True)
    try:
        return connection.execute(
            "SELECT ticket_id, latest_execution_id, closed FROM cycle "
            "WHERE cycle_id = ?",
            (cycle_id,),
        ).fetchone()
    finally:
        connection.close()


def test_admission_replay_and_chronological_successors(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    first = admission("opaque-z")
    admit(store, first)
    old = store.execution(first.execution_id)
    assert old.cycle_id == first.execution_id
    assert old.predecessor_id is None
    assert (old.admitted_control, old.admitted_spec_blob, old.admitted_base) == (
        first.admitted_control, first.admitted_spec_blob, first.admitted_base,
    )
    admit(store, first)
    assert store.observe_operation().admission == old

    second = admission("opaque-a", cycle=old.cycle_id)
    admit(store, second)
    third = admission("opaque-m", cycle=old.cycle_id)
    admit(store, third)
    assert store.execution(second.execution_id).predecessor_id == old.execution_id
    assert store.execution(third.execution_id).predecessor_id == second.execution_id
    before = store.observe_operation()
    for stale in (second, first):
        with pytest.raises(RuntimeStoreError, match="stale execution admission replay"):
            admit(store, stale)
        assert store.observe_operation() == before
    assert before.state == {
        "phase": "agent_pending", "execution_id": third.execution_id,
        "execution_resource_generation": (
            sha256(third.execution_id.encode()).hexdigest()
        ),
    }
    admit(store, third)
    assert store.execution(first.execution_id) == old
    assert cycle(store, old.cycle_id) == ("TASK-1", third.execution_id, 0)
    connection = store._connect(read_only=True)
    try:
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (3,)
    finally:
        connection.close()


@pytest.mark.parametrize("state", [
    {"phase": "idle"},
    {"phase": "idle", "execution_id": "first"},
    {"phase": "agent_running", "execution_id": "first"},
])
def test_latest_historical_admission_cannot_rebind_outside_pending(tmp_path, state):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    store.replace(state)
    before = store.observe_operation()
    with pytest.raises(RuntimeStoreError, match="stale execution admission replay"):
        admit(store, request)
    assert store.observe_operation() == before
    assert store.execution(request.execution_id).execution_id == request.execution_id
    if state["phase"] == "agent_running":
        with pytest.raises(RuntimeStoreError, match="active execution cannot use"):
            store.settle(
                before.state, (request.execution_id,),
                expected_revision=before.revision,
            )
        assert store.observe_operation() == before
    store.settle(
        {**before.state, "phase": "idle"}, (request.execution_id,),
        expected_revision=before.revision,
    )
    assert cycle(store, request.execution_id) == ("TASK-1", request.execution_id, 1)


@pytest.mark.parametrize("field,value", [
    ("ticket_id", "TASK-2"), ("admitted_control", "d" * 40),
    ("admitted_spec_blob", "e" * 40), ("admitted_base", "f" * 40),
    ("cycle_id", "other-cycle"),
])
def test_conflicting_admission_replay_is_atomic(tmp_path, field, value):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    before = store.observe_operation()
    with pytest.raises(RuntimeStoreError, match="conflicting"):
        admit(store, replace(request, **{field: value}))
    assert store.observe_operation() == before
    assert cycle(store, "first") == ("TASK-1", "first", 0)


@pytest.mark.parametrize("candidate", [
    admission("fresh-without-continuation"),
    admission("cross-ticket", cycle="first", ticket="TASK-2"),
    admission("unknown-cycle", cycle="missing"),
])
def test_admission_refuses_open_cycle_conflict_and_unproved_continuation(
    tmp_path, candidate,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    admit(store, admission())
    before = store.observe_operation()
    with pytest.raises(RuntimeStoreError):
        admit(store, candidate)
    assert store.observe_operation() == before
    with pytest.raises(RuntimeStoreError, match="missing execution"):
        store.execution(candidate.execution_id)


def test_closure_is_exact_idempotent_and_does_not_reopen(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    admit(store, admission())
    old = store.execution("first")
    admit(store, admission("unrelated", ticket="TASK-2"))
    bound = store.load()
    for _ in range(2):
        store.settle(bound, ("first",), expected_revision=store.observe()[1])
        assert store.load() == bound
        assert cycle(store, "first") == ("TASK-1", "first", 1)
        assert cycle(store, "unrelated") == ("TASK-2", "unrelated", 0)
        assert store.execution("first") == old
    with pytest.raises(RuntimeStoreError, match="closed cycle"):
        admit(store, admission())
    with pytest.raises(RuntimeStoreError, match="exact open cycle"):
        admit(store, admission("closed-successor", cycle="first"))
    admit(store, admission("reopened"))
    assert store.execution("reopened").cycle_id == "reopened"
    assert store.execution("reopened").predecessor_id is None
    assert cycle(store, "first")[2] == 1


@pytest.mark.parametrize("operation", ["first", "successor", "closure"])
def test_failed_local_commit_does_not_split_admission_pointer_or_state(
    tmp_path, monkeypatch, operation,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.replace({"phase": "idle"})
    if operation != "first":
        admit(store, admission())
    before = store.observe_operation()

    def fail(_connection):
        raise OSError("injected local commit failure")

    monkeypatch.setattr(store, "_commit", fail)
    with pytest.raises(RuntimeStoreError, match="injected local commit failure"):
        if operation == "closure":
            store.settle(
                {"phase": "idle"}, ("first",), expected_revision=before.revision,
            )
        else:
            admit(store, admission(
                "new", cycle="first" if operation == "successor" else None,
            ))
    restarted = SQLiteRuntimeStore(tmp_path, "checkout")
    assert restarted.observe_operation() == before
    assert cycle(restarted, "first") == (
        None if operation == "first" else ("TASK-1", "first", 0)
    )
    assert cycle(restarted, "new") is None
    with pytest.raises(RuntimeStoreError, match="missing execution"):
        restarted.execution("new")


@pytest.mark.parametrize("operation", ["admission", "closure"])
def test_uncertain_commit_is_exactly_observable_after_restart(
    tmp_path, monkeypatch, operation,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    if operation == "closure":
        admit(store, admission())

    def committed_but_reply_lost(connection):
        connection.commit()
        raise OSError("commit reply lost")

    monkeypatch.setattr(store, "_commit", committed_but_reply_lost)
    with pytest.raises(RuntimeStoreError, match="reply lost"):
        if operation == "closure":
            store.settle(
                {"phase": "idle"}, ("first",), expected_revision=store.observe()[1],
            )
        else:
            admit(store, admission())
    restarted = SQLiteRuntimeStore(tmp_path, "checkout")
    observed = restarted.observe_operation()
    if operation == "closure":
        assert observed.state == {"phase": "idle"}
        assert observed.admission is observed.cycle_closed is None
        assert cycle(restarted, "first") == ("TASK-1", "first", 1)
        restarted.settle(
            observed.state, ("first",), expected_revision=observed.revision,
        )
    else:
        assert observed.state == {
            "phase": "agent_pending", "execution_id": "first",
            "execution_resource_generation": sha256(b"first").hexdigest(),
        }
        assert observed.admission == restarted.execution("first")
        assert observed.cycle_closed is False
        admit(restarted, admission())
        assert cycle(restarted, "first") == ("TASK-1", "first", 0)


def test_stale_revision_and_missing_settlement_cannot_change_relations(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    admit(store, admission())
    old_revision = store.observe()[1]
    store.replace(store.load())
    before = store.observe_operation()
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        admit(store, admission("new", cycle="first"), revision=old_revision)
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.settle({"phase": "idle"}, ("first",), expected_revision=old_revision)
    with pytest.raises(RuntimeStoreError, match="missing settlement"):
        store.settle(
            {"phase": "idle"}, ("first", "missing"), expected_revision=before.revision,
        )
    assert store.observe_operation() == before
    assert cycle(store, "first")[2] == 0


def test_relational_same_cycle_and_immutability_constraints(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    admit(store, admission())
    admit(store, admission("other", ticket="TASK-2"))
    connection = store._connect(read_only=False)
    try:
        for statement, values in (
            ("UPDATE execution SET admitted_control = ? WHERE execution_id = 'first'",
             ("d",)),
            ("DELETE FROM execution WHERE execution_id = 'first'", ()),
            ("UPDATE cycle SET ticket_id = 'TASK-3' WHERE cycle_id = 'first'", ()),
            ("DELETE FROM cycle WHERE cycle_id = 'first'", ()),
            ("INSERT INTO execution VALUES ('bad', 'first', 'a', 'b', 'c', 'other')",
             ()),
            ("INSERT INTO execution VALUES ('bad', 'first', 'a', 'b', 'c', NULL)", ()),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(statement, values)
            connection.rollback()
        connection.execute(
            "UPDATE cycle SET latest_execution_id = 'other' WHERE cycle_id = 'first'"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.commit()
        connection.rollback()
        connection.execute("UPDATE cycle SET closed = 1 WHERE cycle_id = 'first'")
        connection.commit()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE cycle SET closed = 0 WHERE cycle_id = 'first'")
        connection.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO execution VALUES ('late', 'first', 'a', 'b', 'c', 'first')"
            )
    finally:
        connection.close()


@pytest.mark.parametrize("kind,name", [
    ("INDEX", "one_open_cycle_per_ticket"),
    ("TRIGGER", "execution_no_update"),
    ("TABLE", "execution"),
])
def test_current_version_with_missing_admission_schema_is_not_repaired(
    tmp_path, kind, name,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    connection = sqlite3.connect(store.path)
    connection.execute(f"DROP {kind} {name}")
    connection.commit()
    connection.close()
    with pytest.raises(RuntimeStoreError, match="admission schema is incomplete"):
        store.load()
    with pytest.raises(RuntimeStoreError, match="admission schema is incomplete"):
        store.probe()
    connection = sqlite3.connect(store.path)
    try:
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name = ?", (name,),
        ).fetchone() is None
    finally:
        connection.close()


def test_observation_keeps_state_admission_and_closure_in_one_snapshot(
    tmp_path, monkeypatch,
):
    reader = SQLiteRuntimeStore(tmp_path, "checkout")
    writer = SQLiteRuntimeStore(tmp_path, "checkout")
    admit(writer, admission())
    entered, release = threading.Event(), threading.Event()
    original = reader._admission
    observations, errors = [], []

    def held_admission(connection, execution_id):
        entered.set()
        assert release.wait(5)
        return original(connection, execution_id)

    def observe():
        try:
            observations.append(reader.observe_operation())
        except Exception as error:
            errors.append(error)

    monkeypatch.setattr(reader, "_admission", held_admission)
    thread = threading.Thread(target=observe)
    thread.start()
    try:
        assert entered.wait(5)
        writer.settle(
            {"phase": "idle"}, ("first",), expected_revision=writer.observe()[1],
        )
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive()
    assert not errors
    observed, = observations
    assert observed.state == {
        "phase": "agent_pending", "execution_id": "first",
        "execution_resource_generation": sha256(b"first").hexdigest(),
    }
    assert observed.revision == "sqlite:1"
    assert observed.admission.execution_id == "first"
    assert observed.cycle_closed is False
    assert writer.observe_operation().state == {"phase": "idle"}
    assert cycle(writer, "first")[2] == 1


@pytest.mark.parametrize("version", [0, 1, 2, 3])
def test_legacy_or_partial_database_is_refused_without_conversion(tmp_path, version):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    connection = sqlite3.connect(store.path)
    connection.execute(
        "CREATE TABLE runtime_state "
        "(id INTEGER PRIMARY KEY, payload TEXT, revision INTEGER)"
    )
    payload = '{"phase":"agent_pending","execution_id":"legacy"}'
    connection.execute("INSERT INTO runtime_state VALUES (1, ?, 1)", (payload,))
    connection.execute(f"PRAGMA user_version = {version}")
    connection.commit()
    connection.close()
    with pytest.raises(RuntimeStoreError):
        store.probe()
    with pytest.raises(RuntimeStoreError):
        store.load()
    connection = sqlite3.connect(store.path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone() == (version,)
        assert connection.execute(
            "SELECT payload FROM runtime_state"
        ).fetchone() == (payload,)
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'execution'"
        ).fetchone() is None
    finally:
        connection.close()


def publication(execution_id, *, commit="1" * 40, kind="review", reviewed="2" * 40,
                checkpoint="3" * 40):
    return ReportPublication(
        execution_id, commit, "4" * 40, None, None, kind,
        reviewed if kind == "review" else None, checkpoint,
        "c" * 40, "a" * 40, "completed",
    )


def disposition(execution_id, *, applicability="applicable", verified="8" * 40,
                current="9" * 40):
    return ReviewDisposition(
        execution_id, "rework", "5" * 40, "2" * 40, current, "5" * 40,
        "7" * 40, ("5" * 40,), applicability, verified,
    )


def delivery_store(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "delivery")
    request = admission("accepted-execution")
    admit(store, request)
    state, revision = store.observe()
    store.replace(
        {**state, "phase": "idle"}, expected_revision=revision,
        publications=(publication(request.execution_id),),
        dispositions=(replace(disposition(request.execution_id),
                              disposition="accept", transitions=()),),
    )
    return store, request.execution_id


def advance_delivery(store, execution, **fields):
    state, revision = store.observe()
    store.advance_delivery(state, DeliveryUpdate(execution, **fields),
                           expected_revision=revision)


def test_delivery_exact_subject_cas_and_unique_admission(tmp_path):
    store, execution = delivery_store(tmp_path)
    original, revision = store.observe()
    for subject, control in (("missing", "8" * 40), (execution, "7" * 40)):
        with pytest.raises(RuntimeStoreError):
            store.advance_delivery(
                original, DeliveryUpdate(subject, accepted_control=control),
                expected_revision=revision,
            )
        assert store.observe() == (original, revision)
    advance_delivery(store, execution, accepted_control="8" * 40)
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.advance_delivery(
            original, DeliveryUpdate(execution, product_expected_old="c" * 40),
            expected_revision=revision,
        )
    with pytest.raises(RuntimeStoreError, match="exact current ACCEPT"):
        advance_delivery(store, execution, accepted_control="8" * 40)
    with sqlite3.connect(store.path) as connection:
        assert "delivery" not in connection.execute(
            "SELECT payload FROM runtime_state",
        ).fetchone()[0]
    assert store.load()["delivery"]["execution_id"] == execution


def test_delivery_monotonic_settlement_and_atomic_cycle_closure(tmp_path, monkeypatch):
    store, execution = delivery_store(tmp_path)
    advance_delivery(store, execution, accepted_control="8" * 40)
    with pytest.raises(RuntimeStoreError):
        advance_delivery(store, execution, control_parent="8" * 40)
    advance_delivery(store, execution, product_expected_old="c" * 40)
    advance_delivery(store, execution, product_settled_tip="3" * 40)
    for fields in (
        {"product_settled_tip": "4" * 40}, {"product_expected_old": "4" * 40},
    ):
        with pytest.raises(RuntimeStoreError, match="monotonic"):
            advance_delivery(store, execution, **fields)
    advance_delivery(store, execution, control_parent="8" * 40)
    advance_delivery(store, execution, done_commit="6" * 40)
    before = store.observe()
    commit = store._commit
    monkeypatch.setattr(store, "_commit", lambda _c: (
        _ for _ in ()
    ).throw(OSError("cut")))
    with pytest.raises(RuntimeStoreError, match="cut"):
        advance_delivery(store, execution, completed=True)
    assert store.observe() == before
    assert store.open_cycle("TASK-1") is not None
    monkeypatch.setattr(store, "_commit", commit)
    advance_delivery(store, execution, completed=True)
    assert store.open_cycle("TASK-1") is None
    assert store.load().get("delivery") is None
    with store._connect(read_only=False) as connection:
        assert connection.execute(
            "SELECT product_expected_old, product_settled_tip, control_parent, "
            "done_commit, "
            "completed FROM delivery WHERE execution_id = ?", (execution,),
        ).fetchone() == ("c" * 40, "3" * 40, "8" * 40, "6" * 40, 1)
        retained = connection.execute("SELECT * FROM delivery").fetchall()
        with pytest.raises(sqlite3.IntegrityError, match="exact current ACCEPT"):
            connection.execute(
                "INSERT OR REPLACE INTO delivery "
                "(execution_id, cycle_id, accepted_control) VALUES (?, ?, ?)",
                (execution, execution, "8" * 40),
            )
        assert connection.execute("SELECT * FROM delivery").fetchall() == retained
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(RuntimeStoreError):
        advance_delivery(store, execution, completed=True)


def test_delivery_serial_owner_and_exact_cycle_constraints(tmp_path):
    store, first = delivery_store(tmp_path)
    second = admission("other-ticket-execution", ticket="TASK-2")
    admit(store, second)
    state, revision = store.observe()
    store.replace(
        {**state, "phase": "idle"}, expected_revision=revision,
        publications=(publication(second.execution_id),),
        dispositions=(replace(disposition(second.execution_id),
                              disposition="accept", transitions=()),),
    )
    advance_delivery(store, first, accepted_control="8" * 40)
    advance_delivery(store, first, product_expected_old="c" * 40)
    advance_delivery(store, first, product_settled_tip="3" * 40)
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="exact current ACCEPT"):
        advance_delivery(store, second.execution_id, accepted_control="8" * 40)
    with pytest.raises(RuntimeStoreError, match="pending delivery"):
        store.settle(before[0], (first,), expected_revision=before[1])
    assert store.observe() == before
    with store._connect(read_only=False) as connection:
        rows = connection.execute("SELECT * FROM delivery").fetchall()
        cycles = connection.execute("SELECT * FROM cycle ORDER BY cycle_id").fetchall()
        # REPLACE's implicit deletion does not run delete triggers under SQLite's
        # default recursive_triggers=0. Admission must refuse before that cut.
        assert connection.execute("PRAGMA recursive_triggers").fetchone()[0] == 0
        for insert in ("INSERT", "INSERT OR REPLACE", "REPLACE", "INSERT OR IGNORE"):
            with pytest.raises(sqlite3.IntegrityError, match="exact current ACCEPT"):
                connection.execute(
                    f"{insert} INTO delivery "
                    "(execution_id, cycle_id, accepted_control) VALUES (?, ?, ?)",
                    (second.execution_id, second.execution_id, "8" * 40),
                )
            assert connection.execute("SELECT * FROM delivery").fetchall() == rows
            assert connection.execute(
                "SELECT * FROM cycle ORDER BY cycle_id",
            ).fetchall() == cycles
            assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError, match="exact current ACCEPT"):
            connection.execute(
                "INSERT INTO delivery (execution_id, cycle_id, accepted_control) "
                "VALUES (?, ?, ?)", (second.execution_id, first, "8" * 40),
            )
    assert store.observe() == before
    assert store.open_cycle("TASK-1").execution_id == first
    assert store.open_cycle("TASK-2").execution_id == second.execution_id


def test_report_publication_settles_with_state_and_selects_by_admission(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    first = admission("opaque-z")
    admit(store, first)
    before = store.observe()
    store.replace(
        {**before[0], "phase": "idle"},
        expected_revision=before[1],
        publications=(publication(first.execution_id),),
    )
    assert store.publication(first.execution_id) == publication(first.execution_id)
    assert store.live_publications("TASK-1") == (publication(first.execution_id),)

    # A second cycle for the same ticket can be admitted after closure.
    store.settle(
        {"phase": "idle"}, (first.execution_id,),
        expected_revision=store.observe()[1],
    )
    second = admission("opaque-a")
    admit(store, second)
    before = store.observe()
    store.replace(
        {**before[0], "phase": "idle"},
        expected_revision=before[1],
        publications=(publication(second.execution_id, commit="2" * 40),),
    )
    # Chronological admission wins even though the first ID sorts later.
    assert store.live_publications("TASK-1") == (
        publication(second.execution_id, commit="2" * 40),
    )
    assert store.publication(first.execution_id) == publication(first.execution_id)


def test_conflicting_report_publication_replay_is_atomic(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    store.replace(
        {"phase": "idle"}, publications=(publication(request.execution_id),),
    )
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="conflicting report publication"):
        store.replace(
            {"phase": "idle", "changed": True},
            publications=(publication(request.execution_id, commit="2" * 40),),
        )
    assert store.observe() == before


def test_newest_publication_observes_pending_predecessor_without_old_fallback(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    first = admission("opaque-z")
    admit(store, first)
    original = publication(first.execution_id)
    decision = disposition(first.execution_id)
    store.replace(
        {"phase": "idle"}, publications=(original,), dispositions=(decision,),
    )
    second = admission("opaque-a", cycle=first.execution_id)
    admit(store, second)
    assert store.live_publications("TASK-1", newest_only=True) == (original,)
    assert store.live_review_subjects() == (("TASK-1", original, decision),)
    newer = publication(second.execution_id, kind="report-only")
    store.replace({"phase": "idle"}, publications=(newer,))
    restarted = SQLiteRuntimeStore(tmp_path, "checkout")
    assert restarted.live_publications("TASK-1") == (newer, original)
    assert restarted.live_publications("TASK-1", newest_only=True) == (newer,)
    assert restarted.live_review_subjects() == (("TASK-1", newer, None),)


def test_report_publication_requires_its_execution_admission(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.probe()
    with pytest.raises(RuntimeStoreError, match="no execution admission"):
        store.replace(
            {"phase": "idle"}, publications=(publication("missing"),),
        )


def test_stale_publication_revision_cannot_split_local_settlement(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    state, revision = store.observe()
    store.replace(state, expected_revision=revision)
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.replace(
            {"phase": "idle"}, expected_revision=revision,
            publications=(publication(request.execution_id),),
        )
    assert store.observe() == before
    assert store.publication(request.execution_id) is None


def test_review_disposition_identity_is_immutable_but_applicability_advances(
    tmp_path,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    store.replace(
        {"phase": "idle"}, publications=(publication(request.execution_id),),
    )
    original = disposition(request.execution_id)
    store.replace({"phase": "idle"}, dispositions=(original,))
    assert store.disposition(request.execution_id) == original
    assert store.live_review_subjects() == (
        ("TASK-1", publication(request.execution_id), original),
    )
    store.replace({"phase": "idle"}, dispositions=(original,))

    deferred = replace(original, applicability="deferred", verified_through="a" * 40,
                       transitions=original.transitions + ("a" * 40,))
    store.replace({"phase": "idle"}, dispositions=(deferred,))
    promoted = replace(deferred, applicability="promoted", verified_through="b" * 40,
                       transitions=deferred.transitions + ("b" * 40,))
    store.replace({"phase": "idle"}, dispositions=(promoted,))
    assert store.disposition(request.execution_id) == promoted
    advanced = replace(promoted, verified_through="c" * 40)
    store.replace({"phase": "idle"}, dispositions=(advanced,))
    assert store.disposition(request.execution_id) == advanced
    with pytest.raises(RuntimeStoreError, match="regressed"):
        store.replace(
            {"phase": "idle"}, dispositions=(
                replace(advanced, applicability="applicable"),
            ),
        )
    with pytest.raises(RuntimeStoreError, match="changed its spec"):
        store.replace(
            {"phase": "idle"},
            dispositions=(replace(advanced, current_spec_blob="a" * 40),),
        )


def test_report_only_publication_cannot_admit_review_disposition(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    store.replace(
        {"phase": "idle"},
        publications=(publication(request.execution_id, kind="report-only"),),
    )
    with pytest.raises(RuntimeStoreError, match="report-only"):
        store.replace(
            {"phase": "idle"}, dispositions=(disposition(request.execution_id),),
        )


def test_predecision_observation_is_durable_and_uses_owner_cas(tmp_path, monkeypatch):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    request = admission()
    admit(store, request)
    store.replace(
        {"phase": "idle"}, publications=(publication(request.execution_id),),
    )
    state, revision = store.observe()
    progress = (request.execution_id, "a" * 40, "b" * 40)
    store.replace(state, expected_revision=revision, review_observation=progress)
    restarted = SQLiteRuntimeStore(tmp_path, "checkout")
    assert restarted.review_observation(request.execution_id) == progress[1:]
    assert restarted.disposition(request.execution_id) is None
    before = restarted.observe()
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        restarted.replace(
            state, expected_revision=revision,
            review_observation=(request.execution_id, "c" * 40, "b" * 40),
        )
    assert restarted.observe() == before
    assert restarted.review_observation(request.execution_id) == progress[1:]

    def fail(_connection):
        raise sqlite3.OperationalError("injected SQL settlement failure")

    monkeypatch.setattr(restarted, "_commit", fail)
    with pytest.raises(RuntimeStoreError, match="injected SQL settlement failure"):
        restarted.replace(
            state, expected_revision=before[1],
            review_observation=(request.execution_id, "c" * 40, "b" * 40),
        )
    assert restarted.observe() == before
    assert restarted.review_observation(request.execution_id) == progress[1:]


def transition_rows(store):
    with store._connect(read_only=True) as connection:
        return connection.execute(
            "SELECT rowid, execution_id, position, commit_id FROM review_transition "
            "ORDER BY execution_id, position",
        ).fetchall()


def reviewed_store(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    admit(store, admission())
    original = disposition("first")
    store.replace({"phase": "idle"}, publications=(publication("first"),),
                  dispositions=(original,))
    return store, original


def test_transition_suffix_atomic_visibility_replay_and_reopen(tmp_path, monkeypatch):
    store, original = reviewed_store(tmp_path)
    old_rows = transition_rows(store)
    before = store.observe()
    appended = replace(
        original, transitions=original.transitions + ("a" * 40, "b" * 40),
        applicability="promoted", verified_through="b" * 40,
    )
    commit = store._commit
    reader = SQLiteRuntimeStore(tmp_path, "checkout")

    def observe_before_commit(connection):
        assert connection.execute(
            "SELECT count(*) FROM review_transition",
        ).fetchone() == (3,)
        assert reader.disposition("first") == original
        assert transition_rows(reader) == old_rows
        assert reader.observe() == before
        commit(connection)

    monkeypatch.setattr(store, "_commit", observe_before_commit)
    store.replace({"phase": "idle", "progress": "new"}, expected_revision=before[1],
                  dispositions=(appended,))
    monkeypatch.setattr(store, "_commit", commit)
    assert reader.disposition("first") == appended
    rows = transition_rows(reader)
    assert rows[:1] == old_rows
    assert [(row[2], row[3]) for row in rows] == list(enumerate(appended.transitions))
    # Replay and unrelated advancement cannot rewrite any retained row.
    store.replace(store.load(), dispositions=(appended,))
    store.replace(store.load(), dispositions=(
        replace(appended, verified_through="c" * 40),
    ))
    assert transition_rows(reader) == rows
    assert reader.disposition("first").verified_through == "c" * 40
    with reader._connect(read_only=True) as connection:
        assert "transitions" not in {
            row[1] for row in connection.execute(
                "PRAGMA table_info(review_disposition)",
            )
        }
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("INSERT INTO review_transition VALUES ('first', 3, ?)",
                               ("d" * 40,))


@pytest.mark.parametrize("boundary", [
    "before_append", "within_append", "before_commit",
])
def test_transition_interruption_rolls_back_disposition_and_owner(
    tmp_path, monkeypatch, boundary,
):
    store, original = reviewed_store(tmp_path)
    before, rows = store.observe(), transition_rows(store)
    appended = replace(
        original, transitions=original.transitions + ("a" * 40, "b" * 40),
        applicability="promoted", verified_through="b" * 40,
    )
    if boundary == "before_append":
        monkeypatch.setattr(SQLiteRuntimeStore, "_append_transitions", staticmethod(
            lambda *_: (_ for _ in ()).throw(RuntimeError("interrupted append")),
        ))
    elif boundary == "within_append":
        # Fail the second suffix insert, after the first has executed.
        with store._connect(read_only=False) as connection:
            connection.execute(
                "CREATE TRIGGER interrupt_append BEFORE INSERT ON review_transition "
                "WHEN NEW.position = 2 BEGIN "
                "SELECT RAISE(ABORT, 'interrupted append'); END"
            )
    else:
        monkeypatch.setattr(store, "_commit", lambda *_: (_ for _ in ()).throw(
            RuntimeError("interrupted append")))
    with pytest.raises(RuntimeStoreError, match="interrupted append"):
        store.replace({"phase": "idle", "changed": True}, expected_revision=before[1],
                      dispositions=(appended,))
    reopened = SQLiteRuntimeStore(tmp_path, "checkout")
    assert reopened.observe() == before
    assert reopened.disposition("first") == original
    assert transition_rows(reopened) == rows


@pytest.mark.parametrize("changes", [
    {"transitions": ()}, {"transitions": ("a" * 40,)},
    {"transitions": ("5" * 40, "5" * 40)},
    {"decision_commit": "a" * 40}, {"reviewed_spec_blob": "a" * 40},
    {"execution_id": "missing"},
])
def test_conflicting_transition_replay_is_atomic(tmp_path, changes):
    store, original = reviewed_store(tmp_path)
    before, rows = store.observe(), transition_rows(store)
    with pytest.raises(RuntimeStoreError):
        store.replace({"phase": "idle", "changed": True}, expected_revision=before[1],
                      dispositions=(replace(original, **changes),))
    assert store.observe() == before
    assert store.disposition("first") == original
    assert transition_rows(store) == rows


def test_transition_constraints_reject_rewrite_gap_and_wrong_subject(tmp_path):
    store, original = reviewed_store(tmp_path)
    before, rows = store.observe(), transition_rows(store)
    with store._connect(read_only=False) as connection:
        for sql, parameters in (
            ("UPDATE review_transition SET commit_id = ?", ("a" * 40,)),
            ("UPDATE review_transition SET position = 1", ()),
            ("DELETE FROM review_transition", ()),
            ("INSERT INTO review_transition VALUES ('first', 2, ?)", ("a" * 40,)),
            ("INSERT INTO review_transition VALUES ('missing', 0, ?)", ("a" * 40,)),
            ("INSERT INTO review_transition VALUES ('first', 1, ?)", ("x" * 40,)),
            ("UPDATE review_disposition SET decision_commit = ?", ("a" * 40,)),
            ("UPDATE review_disposition SET reviewed_spec_blob = ?", ("a" * 40,)),
            ("INSERT OR REPLACE INTO review_transition VALUES ('first', 0, ?)",
             ("a" * 40,)),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(sql, parameters)
        with pytest.raises(sqlite3.IntegrityError, match="subject differs"):
            connection.execute(
                "INSERT OR REPLACE INTO review_disposition "
                f"({store._DISPOSITION_COLUMNS}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                replace(original, decision_commit="a" * 40).columns(),
            )
    original = replace(
        original, transitions=original.transitions + ("a" * 40, "b" * 40),
        applicability="promoted", verified_through="b" * 40,
    )
    store.replace(store.load(), dispositions=(original,))
    before, rows = store.observe(), transition_rows(store)
    with store._connect(read_only=False) as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)
        connection.execute("PRAGMA recursive_triggers = OFF")
        # REPLACE must not remove position 1 via the unique commit constraint
        # when inserting at the otherwise legal next position.
        with pytest.raises(sqlite3.IntegrityError, match="exact decision"):
            connection.execute(
                "INSERT OR REPLACE INTO review_transition VALUES ('first', 3, ?)",
                ("a" * 40,),
            )
        connection.commit()
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    assert store.observe() == before
    assert store.disposition("first") == original
    assert transition_rows(store) == rows
    # Initial rows require the exact decision and reviewed publication even in SQL.
    admit(store, admission("second", cycle="first"))
    store.replace({"phase": "idle"}, publications=(publication("second"),))
    with store._connect(read_only=False) as connection:
        wrong = replace(original, execution_id="second", reviewed_spec_blob="a" * 40)
        with pytest.raises(sqlite3.IntegrityError, match="subject differs"):
            connection.execute(
                f"INSERT INTO review_disposition ({store._DISPOSITION_COLUMNS}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", wrong.columns(),
            )
        correct = replace(original, execution_id="second")
        connection.execute(
            f"INSERT INTO review_disposition ({store._DISPOSITION_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", correct.columns(),
        )
        with pytest.raises(sqlite3.IntegrityError, match="exact decision"):
            connection.execute("INSERT INTO review_transition VALUES ('second', 0, ?)",
                               ("a" * 40,))
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.commit()
        connection.rollback()
    assert store.disposition("second") is None
    assert store.disposition("first") == original
    assert transition_rows(store) == rows
    # A stale owner never appends even a valid suffix.
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.replace(before[0], expected_revision=before[1], dispositions=(replace(
            original, transitions=original.transitions + ("a" * 40,),
        ),))
    assert transition_rows(store) == rows


@pytest.mark.parametrize("transition", [
    ("5" * 40,), ("5" * 40, "b" * 40, "a" * 40), ("5" * 40, "b" * 40),
])
def test_long_transition_prefix_cannot_be_truncated_reordered_or_skipped(
    tmp_path, transition,
):
    store, original = reviewed_store(tmp_path)
    current = replace(original, transitions=original.transitions + ("a" * 40, "b" * 40))
    store.replace(store.load(), dispositions=(current,))
    before, rows = store.observe(), transition_rows(store)
    with pytest.raises(RuntimeStoreError, match="prefix differs"):
        store.replace({"phase": "idle", "changed": True}, expected_revision=before[1],
                      dispositions=(replace(current, transitions=transition),))
    assert store.observe() == before
    assert transition_rows(store) == rows
