# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Native SQLite boundaries for cycle custody and execution permissions."""

from dataclasses import replace

import pytest
from native_worker_support import native_admission

from devlegate.runtime_store import (
    AdmissionRequest,
    ResourceAuthorization,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)


def workspace(execution="first", token="1" * 64):
    return ResourceAuthorization(
        token, execution, "TASK-1", "a" * 40, "/repo/.git",
        f"/work/TASK-1/{token}", f"refs/heads/devlegate/work/TASK-1/{token}",
        "origin", "/remote", None, False,
    )


def admit(store, execution, subject, *, cycle=None, resource=None):
    state, revision = store.observe()
    state.update(phase="agent_pending", execution_id=execution,
                 execution_resource_generation=subject.generation)
    store.admit(
        state, AdmissionRequest(execution, subject.ticket_id, "b" * 40, "c" * 40,
                                subject.effective_base, cycle),
        resource=resource, expected_revision=revision,
    )


def test_multiple_permissions_have_one_custody_and_no_handoff_writes(
    tmp_path, monkeypatch,
):
    store = SQLiteRuntimeStore(tmp_path, "project")
    subject = workspace()
    admit(store, "first", subject, resource=subject)
    store.settle_custody(subject.generation, subject.effective_base,
                         expected_revision=store.observe()[1])
    statements = []
    connect = store._connect

    def traced(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(store, "_connect", traced)
    for execution in ("second", "third"):
        admit(store, execution, subject, cycle="first")
        actual = store.resource_for_execution(execution)
        assert actual.authorization == replace(subject, execution_id=execution)
        assert actual.admission.execution_id == execution
        store.admit_worker_attempt(native_admission(store, execution))
    assert store.resource_for_execution("first").authorization == subject
    assert store.custody(subject.generation) == ("current", subject.effective_base)
    for sql in statements:
        if sql.split()[0] in {"INSERT", "UPDATE", "DELETE"}:
            assert "resource_intent" not in sql
            assert "resource_custody" not in sql
    with connect(read_only=True) as connection:
        for table in ("resource_intent", "resource_custody"):
            count = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
            assert count == (1,)
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (3,)
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'resource_admission'",
        ).fetchone() is None
    with pytest.raises(RuntimeStoreError, match="invalid worker attempt admission"):
        store.admit_worker_attempt(native_admission(store, "first"))


def test_permission_commit_loss_is_atomic_and_replays_exactly(tmp_path, monkeypatch):
    store = SQLiteRuntimeStore(tmp_path, "project")
    subject = workspace()
    admit(store, "first", subject, resource=subject)
    before = store.observe()
    commit = store._commit

    def fail(_connection):
        raise OSError("lost permission commit")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_commit", fail)
        with pytest.raises(RuntimeStoreError, match="lost permission commit"):
            admit(store, "second", subject, cycle="first")
    assert store.observe() == before
    assert store.find_execution("second") is None

    def lose_ack(connection):
        commit(connection)
        raise OSError("lost permission acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_commit", lose_ack)
        with pytest.raises(RuntimeStoreError, match="lost permission acknowledgement"):
            admit(store, "second", subject, cycle="first")
    reopened = SQLiteRuntimeStore(tmp_path, "project")
    admit(reopened, "second", subject, cycle="first")
    assert reopened.open_cycle(subject.ticket_id).execution_id == "second"
    assert reopened.custody(subject.generation) == ("preparing", None)


def test_later_cycle_never_reuses_released_workspace_identity(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    first = workspace()
    admit(store, "first", first, resource=first)
    store.settle_custody(first.generation, first.effective_base,
                         expected_revision=store.observe()[1])
    store.retire_custody(first.generation, execution_id="first", settled=True,
                         expected_revision=store.observe()[1])
    state, revision = store.observe()
    store.settle({"phase": "idle"}, ("first",), expected_revision=revision)
    before = store.observe()
    reused = replace(first, execution_id="next")
    with pytest.raises(RuntimeStoreError):
        admit(store, "next", reused, resource=reused)
    assert store.observe() == before
    next_workspace = workspace("next", "2" * 64)
    admit(store, "next", next_workspace, resource=next_workspace)
    assert store.resource_for_execution("first").authorization == first
    assert store.resource_for_execution("next").authorization == next_workspace
    assert store.custody(first.generation) == ("released", first.effective_base)
    assert store.custody(next_workspace.generation) == ("preparing", None)
