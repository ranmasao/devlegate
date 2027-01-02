# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Fresh runtime schema durability at real SQLite/process boundaries."""

import multiprocessing
import os
import sqlite3

import pytest

from devlegate.runtime_store import (
    _ADMISSION_SCHEMA,
    _RESOURCE_SCHEMA,
    CANDIDATE_SCHEMA,
    PIN_SCHEMA,
    WORKER_ATTEMPT_SCHEMA,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)

DECLARATIONS = 2 + len(
    _ADMISSION_SCHEMA | _RESOURCE_SCHEMA | CANDIDATE_SCHEMA
    | WORKER_ATTEMPT_SCHEMA | PIN_SCHEMA
)
# Keep newer declarations outside the historical deletion slice. The stamp cut
# and transaction trace dominate the audited first 104 statement-prefix cuts.
CUTS = [*range(105, DECLARATIONS + 1), "stamp", "after-commit"]


def schema(path):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
        return (
            connection.execute("PRAGMA user_version").fetchone()[0],
            connection.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name"
            ).fetchall(),
        )


def creator(directory, cut=None, pause=None, channel=None):
    """Exit after real statements, or hold a real uncommitted creator lock."""
    class Connection(sqlite3.Connection):
        declarations = 0

        def reached(self, point):
            if cut == point:
                os._exit(73)
            if pause == point:
                channel.send("held")
                assert channel.recv() == "release"

        def execute(self, sql, parameters=()):
            if sql == "BEGIN IMMEDIATE" and channel is not None:
                channel.send("begin")
            result = super().execute(sql, parameters)
            if sql.startswith("CREATE "):
                self.declarations += 1
                self.reached(self.declarations)
            if sql.startswith("PRAGMA user_version ="):
                self.reached("stamp")
            return result

        def commit(self):
            self.reached("before-commit")
            super().commit()
            self.reached("after-commit")

    original = sqlite3.connect

    def connect(*args, **kwargs):
        return original(*args, factory=Connection, **kwargs)

    sqlite3.connect = connect
    try:
        SQLiteRuntimeStore(directory, "checkout").probe()
        if channel is not None:
            channel.send("complete")
    finally:
        sqlite3.connect = original


@pytest.mark.parametrize("cut", CUTS)
def test_process_exit_never_commits_schema_prefix(tmp_path, cut):
    reference = SQLiteRuntimeStore(tmp_path / "reference", "checkout")
    reference.probe()
    exact = schema(reference.path)
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    process = multiprocessing.get_context("spawn").Process(
        target=creator, args=(tmp_path, cut),
    )
    process.start()
    process.join(15)
    try:
        assert not process.is_alive()
        assert process.exitcode == 73
        # Inspect independently before any initializer could hide a prefix.
        assert schema(store.path) == (exact if cut == "after-commit" else (0, []))
        store.probe()
        assert schema(store.path) == exact
    finally:
        if process.is_alive():
            process.kill()
            process.join()


@pytest.mark.parametrize("pause", ["stamp"])
def test_competing_creators_and_read_only_initialization(tmp_path, pause):
    context = multiprocessing.get_context("spawn")
    first_channel, first_child = context.Pipe()
    second_channel, second_child = context.Pipe()
    first = context.Process(target=creator, args=(tmp_path, None, pause, first_child))
    second = context.Process(target=creator, args=(tmp_path, None, None, second_child))
    first.start()
    try:
        assert first_channel.poll(10) and first_channel.recv() == "begin"
        assert first_channel.poll(10) and first_channel.recv() == "held"
        store = SQLiteRuntimeStore(tmp_path, "checkout")
        assert schema(store.path) == (0, [])
        for read in (store.load, store.observe, store.supervision_authority):
            with pytest.raises(RuntimeStoreError, match="schema version: 0"):
                read()
        second.start()
        assert second_channel.poll(10) and second_channel.recv() == "begin"
        assert not second_channel.poll(0.1)
        first_channel.send("release")
        assert first_channel.poll(10) and first_channel.recv() == "complete"
        assert second_channel.poll(10) and second_channel.recv() == "complete"
        first.join(10)
        second.join(10)
        assert first.exitcode == second.exitcode == 0
        with sqlite3.connect(store.path) as connection:
            SQLiteRuntimeStore._validate_schema(connection)
        assert store.observe() == ({"phase": "idle"}, "missing")
    finally:
        for process in (first, second):
            if process.pid is not None:
                if process.is_alive():
                    process.kill()
                process.join()
        for channel in (first_channel, first_child, second_channel, second_child):
            channel.close()


def operation(store, name):
    if name == "replace":
        store.replace({"phase": "idle", "marker": "retained"})
    elif name == "establish":
        store.establish_systemd_authority(
            unit_name="inert.service", state_key="checkout",
            env_file=store.state_dir / ".env", repository=store.state_dir,
        )
    elif name == "clear":
        store.clear_systemd_authority()
    else:
        store.probe()


@pytest.mark.parametrize("name", ["probe", "replace", "establish", "clear"])
def test_initialization_commits_once_before_independent_owner_transaction(
    tmp_path, monkeypatch, name,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    statements = []
    connect = store._connect

    def traced(**kwargs):
        connection = connect(**kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(store, "_connect", traced)
    operation(store, name)
    controls = [sql for sql in statements if sql in ("BEGIN IMMEDIATE", "COMMIT")]
    transaction = ["BEGIN IMMEDIATE", "COMMIT"]
    assert controls == transaction * (1 if name == "probe" else 2)
    ddl = [index for index, sql in enumerate(statements) if sql.startswith("CREATE ")]
    begin = statements.index("BEGIN IMMEDIATE")
    stamp = statements.index(f"PRAGMA user_version = {store.schema_version}")
    commit = statements.index("COMMIT")
    # The crash-at-stamp witness dominates interior cuts only when every DDL
    # statement is inside this one transaction, before the schema stamp.
    assert len(ddl) == DECLARATIONS
    assert begin < min(ddl) <= max(ddl) < stamp < commit
    assert {
        statements[index].replace("IF NOT EXISTS ", "") for index in ddl
    } == {sql for _, _, _, sql in schema(store.path)[1] if sql is not None}
    before = schema(store.path)
    state = store.observe()
    authority = store.supervision_authority()
    statements.clear()
    store.probe()
    assert not any(sql.startswith(("BEGIN", "COMMIT", "CREATE")) for sql in statements)
    assert schema(store.path) == before
    assert store.observe() == state
    assert store.supervision_authority() == authority


def test_fresh_owner_failure_does_not_undo_or_nest_schema_commit(tmp_path, monkeypatch):
    store = SQLiteRuntimeStore(tmp_path, "checkout")

    def fail(connection):
        assert connection.in_transaction
        raise RuntimeError("owner commit failure")

    monkeypatch.setattr(store, "_commit", fail)
    with pytest.raises(RuntimeStoreError, match="owner commit failure"):
        store.replace({"phase": "idle", "marker": "uncommitted"})
    assert store.observe() == ({"phase": "idle"}, "missing")
    with sqlite3.connect(store.path) as connection:
        SQLiteRuntimeStore._validate_schema(connection)


def test_initializer_refuses_nested_transaction_without_committing_it(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    store.replace({"phase": "idle"})
    connection = store._connect(read_only=False)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("UPDATE runtime_state SET revision = 2")
        with pytest.raises(RuntimeStoreError, match="requires no transaction"):
            store._initialize_schema(connection)
        assert connection.in_transaction
        assert store.observe()[1] == "sqlite:1"
        connection.rollback()
        assert store.observe()[1] == "sqlite:1"
    finally:
        connection.close()


@pytest.mark.parametrize(
    "occupied", ["table", "view", "unsupported", "corrupt"],
)
def test_nonfresh_database_refused_without_schema_or_data_changes(tmp_path, occupied):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    if occupied == "corrupt":
        store.path.write_bytes(b"not a SQLite database")
        before = store.path.read_bytes()
    else:
        with sqlite3.connect(store.path) as connection:
            if occupied == "table":
                connection.execute("CREATE TABLE foreign_data (value TEXT)")
                connection.execute("INSERT INTO foreign_data VALUES ('preserved')")
            elif occupied == "view":
                connection.execute("CREATE VIEW foreign_view AS SELECT 1")
            else:
                connection.execute("PRAGMA user_version = 999")
        before = schema(store.path)
    for name in ("probe", "replace", "establish", "clear"):
        with pytest.raises(RuntimeStoreError):
            operation(store, name)
        if occupied == "corrupt":
            assert store.path.read_bytes() == before
        else:
            assert schema(store.path) == before
            if occupied == "table":
                with sqlite3.connect(store.path) as connection:
                    rows = connection.execute("SELECT * FROM foreign_data").fetchall()
                    assert rows == [("preserved",)]


def test_validation_failure_rolls_back_whole_schema(tmp_path, monkeypatch):
    store = SQLiteRuntimeStore(tmp_path, "checkout")

    def refuse(connection):
        assert connection.in_transaction
        assert connection.execute("PRAGMA user_version").fetchone() == (
            SQLiteRuntimeStore.schema_version,
        )
        raise RuntimeStoreError("validation failed")

    monkeypatch.setattr(SQLiteRuntimeStore, "_validate_schema", staticmethod(refuse))
    with pytest.raises(RuntimeStoreError, match="validation failed"):
        store.probe()
    assert schema(store.path) == (0, [])


def test_schema_commit_failure_rolls_back_and_releases_creator_lock(
    tmp_path, monkeypatch,
):
    store = SQLiteRuntimeStore(tmp_path, "checkout")
    connect = store._connect

    def deny_commit(action, argument, _second, _database, _trigger):
        if action == sqlite3.SQLITE_TRANSACTION and argument == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def failing_connection(**kwargs):
        connection = connect(**kwargs)
        connection.set_authorizer(deny_commit)
        return connection

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", failing_connection)
        with pytest.raises(RuntimeStoreError, match="not authorized"):
            store.probe()
    assert schema(store.path) == (0, [])
    store.probe()
    assert store.observe() == ({"phase": "idle"}, "missing")
