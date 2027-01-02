# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: I001
import dataclasses
import json
import sqlite3
import subprocess
import threading
import time

import pytest
from runtime_helpers import run_test_iteration
from _control_support import control_fixture, control_publisher, git, invoke

from devlegate.runtime import (
    BlockedReason, DevlegateError, ExecutionPlan, ServiceSnapshot,
)
from devlegate.runtime_store import AdmissionRequest, RuntimeStoreError
from devlegate.service import ServiceEngine
from devlegate.worker_egress import WorkerClaim, WorkerRunResult


def make_engine(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    return ServiceEngine(config), state


def test_owner_preparation_refusal_is_scoped_to_pending_execution(
    tmp_path, monkeypatch,
):
    engine, _ = make_engine(tmp_path, monkeypatch)
    monkeypatch.setattr(engine, "_state", {
        "phase": "agent_pending", "execution_id": "refused-execution",
    })
    engine._workspace_preparation_blocker = ("refused-execution", "preparation refused")
    plan = ExecutionPlan("run-worker", "resume persisted bound execution", bound=True)
    for _ in range(2):
        displayed = engine._owner_display_plan(plan)
        assert displayed.action == "blocked"
        assert displayed.reason == "preparation refused"
        assert displayed.bound
        assert plan.action == "run-worker"  # Display is not admission authority.
    engine._state["execution_id"] = "superseding-execution"
    assert engine._owner_display_plan(plan) is plan
    engine._state.update(phase="agent_running", execution_id="refused-execution")
    assert engine._owner_display_plan(plan) is plan
    engine._state["phase"] = "agent_pending"
    engine._workspace_preparation_blocker = None
    assert engine._owner_display_plan(plan) is plan


def test_published_workflow_status_is_independently_attributed(tmp_path, monkeypatch):
    engine, _ = make_engine(tmp_path, monkeypatch)
    engine.status_view()
    initial = engine.published_status_payload()
    assert initial["workflow_observation"]["freshness"] == "initializing"
    assert initial["tickets"]["counts"] is None
    assert initial["tickets"]["eligible"] is None

    head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    engine._observe_workflow_index(head)
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("Git launched")
    )
    known = engine.published_status_payload()
    assert known["workflow_observation"]["control_head"] == head
    assert known["workflow_observation"]["freshness"] == "current"
    assert known["tickets"]["counts"]["todo"] == 1
    assert [ticket["id"] for ticket in known["tickets"]["eligible"]] == ["T-1"]
    assert known["tickets"]["review"] == []
    assert known["tickets"]["accepted"] == []
    engine._mark_workflow_index_unknown()
    failed = engine.published_status_payload()
    assert failed["workflow_observation"]["freshness"] == "unknown"
    assert failed["workflow_observation"]["control_head"] == head
    assert failed["tickets"]["counts"] == known["tickets"]["counts"]


def test_unchanged_owner_publication_does_not_acquire_write_transaction(
    tmp_path, monkeypatch,
):
    engine, _ = make_engine(tmp_path, monkeypatch)
    head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    statements = []
    connect = engine._runtime_store._connect

    def traced_connect(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(engine._runtime_store, "_connect", traced_connect)
    engine._observe_workflow_index(head)
    assert any("BEGIN IMMEDIATE" in sql for sql in statements)
    statements.clear()
    # Each publication opens a fresh connection, as does a restarted owner.
    engine._observe_workflow_index(head)
    assert not any("BEGIN IMMEDIATE" in sql for sql in statements)
    assert not any(sql.lstrip().startswith(("CREATE", "INSERT", "UPDATE", "DELETE"))
                   for sql in statements)
    payload = engine.published_status_payload()
    assert payload["workflow_observation"]["control_head"] == head
    assert payload["workflow_observation"]["freshness"] == "current"


@pytest.mark.parametrize("schema", ["runtime", "workflow"])
def test_status_during_initial_database_creation_is_unknown(
    tmp_path, monkeypatch, schema,
):
    from devlegate import workflow_index

    engine, _ = make_engine(tmp_path, monkeypatch)
    engine._runtime_store._path = tmp_path / "starting.sqlite3"
    with sqlite3.connect(engine._runtime_store.path):
        pass
    entered, release = threading.Event(), threading.Event()
    errors = []

    def initialize():
        connection = engine._runtime_store._connect(read_only=False)
        try:
            def pause(sql):
                if ("CREATE TABLE IF NOT EXISTS " + (
                    "runtime_state" if schema == "runtime" else "workflow_claim"
                )) in sql:
                    entered.set()
                    assert release.wait(5)

            connection.set_trace_callback(pause)
            if schema == "runtime":
                engine._runtime_store._initialize_schema(connection)
            else:
                workflow_index.initialize(connection)
        except BaseException as error:
            errors.append(error)
        finally:
            connection.close()

    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("Git launched"),
    )
    writer = threading.Thread(target=initialize)
    writer.start()
    try:
        assert entered.wait(5)
        with sqlite3.connect(engine._runtime_store.path) as reader:
            assert not reader.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'workflow_%'"
            ).fetchall()
        payload = engine.published_status_payload()
        assert payload["workflow_observation"]["freshness"] == "initializing"
        assert payload["tickets"]["counts"] is None
        assert payload["plan"] is None
    finally:
        release.set()
        writer.join(5)
    assert not writer.is_alive() and not errors
    assert engine.published_status_payload()["workflow_observation"]["freshness"] == (
        "initializing"
    )


def test_status_observation_serialization_and_read_only_boundary(tmp_path, monkeypatch):
    engine, _ = make_engine(tmp_path, monkeypatch)
    store = engine._runtime_store
    original_path = store.path
    store._path = tmp_path / "not-opened.sqlite3"
    before_open = json.dumps(engine.published_status_payload(), sort_keys=True)
    assert not store.path.exists()
    with sqlite3.connect(store.path):
        pass
    assert json.dumps(engine.published_status_payload(), sort_keys=True) == before_open
    store.probe()
    assert json.dumps(engine.published_status_payload(), sort_keys=True) == before_open
    store._path = original_path
    head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    engine._observe_workflow_index(head)
    current = engine.published_status_payload()
    statements, connections = [], []
    connect = store._connect

    def traced_connect(*, read_only):
        assert read_only
        connection = connect(read_only=True)
        connection.set_trace_callback(statements.append)
        connections.append(connection)
        return connection

    monkeypatch.setattr(store, "_connect", traced_connect)
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("process launched"),
    )
    assert json.dumps(engine.published_status_payload(), sort_keys=True) == json.dumps(
        current, sort_keys=True,
    )
    assert len(connections) == 1
    assert statements[0] == "BEGIN"
    assert all(sql.lstrip().startswith(("BEGIN", "SELECT")) for sql in statements)


@pytest.mark.parametrize("change, freshness, graph", [
    ("UPDATE workflow_observation SET latest_status = 'unknown'", "unknown", True),
    ("UPDATE workflow_observation SET parser_version = -1", "unknown", False),
    ("UPDATE workflow_directory SET path = 'wrong' WHERE state = 'todo'",
     "unknown", False),
    ("UPDATE workflow_blob SET error = 'malformed ticket'", "current", False),
])
def test_status_serialized_graph_states(
    tmp_path, monkeypatch, change, freshness, graph,
):
    engine, _ = make_engine(tmp_path, monkeypatch)
    head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    engine._observe_workflow_index(head)
    expected = engine.published_status_payload()
    with sqlite3.connect(engine._runtime_store.path) as connection:
        connection.execute(change)
    expected["workflow_observation"]["freshness"] = freshness
    if not graph:
        expected["tickets"].update(
            counts=None, eligible=None, review=None, accepted=None,
        )
    actual = engine.published_status_payload()
    if "workflow_blob" in change:
        assert actual["workflow_observation"]["diagnostics"]
        expected["workflow_observation"]["diagnostics"] = (
            actual["workflow_observation"]["diagnostics"]
        )
    assert json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)


@pytest.mark.parametrize("payload, error", [
    ("{", json.JSONDecodeError), ("[]", AttributeError),
])
def test_status_malformed_runtime_payload_refuses(
    tmp_path, monkeypatch, payload, error,
):
    engine, _ = make_engine(tmp_path, monkeypatch)
    with sqlite3.connect(engine._runtime_store.path) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO runtime_state VALUES (1, ?, 1)", (payload,),
        )
    with pytest.raises(error):
        engine.published_status_payload()


def test_progress_publication_real_lifecycle(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    launches = []
    collections = []
    refreshes = []
    original_popen = subprocess.Popen
    original_collect = engine._collect_status_attempt
    original_refresh = engine._refresh_published_status
    original_publish = engine._publish_service_snapshot
    progress = []

    def popen(args, *a, **kw):
        if str(args[0]).endswith("git"):
            launches.append(tuple(str(arg) for arg in args))
        return original_popen(args, *a, **kw)

    def collect(*a, **kw):
        collections.append(engine._state.get("execution_stage"))
        return original_collect(*a, **kw)

    def refresh():
        before = len(launches)
        started = time.monotonic()
        original_refresh()
        refreshes.append((engine._state.get("execution_stage"),
                          len(launches) - before, time.monotonic() - started))

    def worker(workspace, _prompt, **_kw):
        # Scheduler observations publish discovery before the worker returns;
        # no guarded status refresh is needed while it is active.
        assert engine.published_retry_candidates_view() == ()
        (workspace.path / "progress.txt").write_text("implemented\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    def publish(**kw):
        before = len(launches)
        original_publish(**kw)
        if engine._state.get("execution_stage") == "post-publication":
            progress.append(engine.service_snapshot())
            assert engine._runtime_store.load()["execution_stage"] == "post-publication"
            payload = engine.published_status_payload()
            assert (payload["owner_progress"]["runtime"]["execution_stage"]
                    == "post-publication")
            assert len(launches) == before

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(engine, "_collect_status_attempt", collect)
    monkeypatch.setattr(engine, "_refresh_published_status", refresh)
    monkeypatch.setattr(engine, "_publish_service_snapshot", publish)
    monkeypatch.setattr(engine._workers, "run", worker)
    started = time.monotonic()
    assert run_test_iteration(engine) == 0
    elapsed = time.monotonic() - started
    assert engine._runtime_store.load()["phase"] == "idle"
    assert engine.published_status_payload()["tickets"]["counts"]["review"] == 1
    payload = engine.published_status_payload()
    assert len(payload["tickets"]["review"]) == 1
    assert len(progress) == 1
    assert progress[0].execution_stage == "post-publication"
    assert not progress[0].worker_running
    assert "post-publication" not in collections
    assert all(count == 0 for _, count, _ in refreshes)
    print({"git": len(launches), "collections": len(collections),
           "owner_seconds": elapsed, "refreshes": refreshes})


def test_hosted_idle_reuses_observations_and_discovers_control(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    control = engine.control_worktree
    ticket = control / "kanban/todo/T-1.md"
    ticket.rename(control / "kanban/backlog/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "defer ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    assert engine.serve(threading.Event(), once=True) == 0
    launches = []
    samples = []
    original_popen = subprocess.Popen
    original_collect = engine._collect_status_attempt
    original_save = engine._save_state
    saves = []

    def save(*a, **kw):
        original_save(*a, **kw)
        saves.append(engine._state)

    def popen(args, *a, **kw):
        if str(args[0]).endswith("git"):
            launches.append(tuple(str(arg) for arg in args))
        return original_popen(args, *a, **kw)

    def collect(*a, **kw):
        assert saves, "hosted idle diagnostics must follow the durable idle save"
        started = time.monotonic()
        before = len(launches)
        result = original_collect(*a, **kw)
        samples.append((launches[before:], time.monotonic() - started))
        assert engine._runtime_store.load() == engine._state
        return result

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(engine, "_collect_status_attempt", collect)
    monkeypatch.setattr(engine, "_save_state", save)
    started = time.monotonic()
    assert engine.serve(threading.Event(), once=True) == 0
    elapsed = time.monotonic() - started
    print({"idle_git": len(launches), "collections": len(samples),
           "owner_seconds": elapsed, "samples": samples})
    assert not samples
    before = len(launches)
    payload = engine.published_status_payload()
    assert payload["tickets"]["counts"]["backlog"] == 1
    assert len(launches) == before

    # An external amendment is discovered on the next ordinary poll; no
    # diagnostic or scheduling observation was turned into cached authority.
    publisher = control_publisher(tmp_path)
    git(publisher, "fetch", "origin", "devlegate/control")
    git(publisher, "merge", "--ff-only", "FETCH_HEAD")
    amended = publisher / "kanban/backlog/T-1.md"
    amended.write_text(amended.read_text().replace("Control ticket", "Amended ticket"))
    git(publisher, "add", "-A")
    git(publisher, "commit", "-m", "amend deferred ticket")
    git(publisher, "push", "origin", "HEAD:refs/heads/devlegate/control")
    head = git(publisher, "rev-parse", "HEAD").stdout.strip()
    assert engine.serve(threading.Event(), once=True) == 0
    assert (engine.published_status_payload()["workflow_observation"]["control_head"]
            == head)
    before = len(launches)
    snapshot = engine.status_view()
    assert snapshot.control.local_head == head
    assert not any("ls-tree" in command or "cat-file" in command
                   for command in launches[before:])


def test_progress_remains_detached_during_lifecycle_git_read(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    entered, release = threading.Event(), threading.Event()
    original_popen = subprocess.Popen
    result, errors = [], []

    def popen(args, *a, **kw):
        child = original_popen(args, *a, **kw)
        if (
            str(args[0]).endswith("git")
            and "status" in args
            and engine._state.get("execution_stage") == "lifecycle"
            and not entered.is_set()
        ):
            entered.set()
            assert release.wait(10)
        return child

    def run():
        try:
            result.append(run_test_iteration(engine))
        except Exception as error:
            errors.append(error)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(engine._workers, "run", lambda *_a, **_kw: WorkerRunResult(
        0, None, WorkerClaim("completed", "done", (), ()), None,
    ))
    owner = threading.Thread(target=run)
    owner.start()
    try:
        assert entered.wait(10)
        started = time.monotonic()
        progress = engine.service_snapshot()
        payload = engine.published_status_payload()
        assert progress.execution_stage == "lifecycle"
        assert payload["owner_progress"]["runtime"]["execution_stage"] == "lifecycle"
        assert not progress.worker_running
        assert "worker_liveness" not in payload
        engine.request_lifecycle("stop", "slow-status-stop")
        assert engine.lifecycle_status_payload()["intent"] == "stop"
        print(f"detached query and stop during owner status Git: "
              f"{1000 * (time.monotonic() - started):.2f} ms")
        assert not release.is_set()
    finally:
        release.set()
        owner.join(20)
    assert not owner.is_alive()
    assert not errors
    assert result == [0]
    assert engine._runtime_store.load()["phase"] == "idle"


def _persist_active_execution(
    engine, phase, stage, execution_id="execution-1", worker_identity=None
):
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    control = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    blob = git(
        engine.control_worktree, "rev-parse", "HEAD:kanban/todo/T-1.md",
    ).stdout.strip()
    from devlegate.resource_binding import ResourceBinding

    binding = ResourceBinding.plan(
        engine.recovery_workspace_manager("T-1"), execution_id=execution_id,
        base=base, control=control, ticket_blob=blob, remote="origin",
    )
    engine._save_state(
        phase,
        admission=AdmissionRequest(execution_id, "T-1", control, blob, base),
        resource=binding,
        execution_resource_generation=binding.intent["generation"],
        local_head=base,
        remote_head=base,
        changed_paths="",
        control_head=control,
        execution_base_head=base,
        execution_branch=binding.manager.branch,
        execution_path=str(binding.manager.path),
        execution_id=execution_id,
        execution_stage=stage,
        worker_identity=worker_identity,
    )


def test_service_snapshot_is_deeply_immutable_and_replaced(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    first = engine.service_snapshot()

    with pytest.raises(dataclasses.FrozenInstanceError):
        first.lifecycle = "worker"  # type: ignore[misc]

    engine._publish_service_snapshot(lifecycle="ready", blocked_reason="blocked")
    second = engine.service_snapshot()

    assert isinstance(first, ServiceSnapshot)
    assert first is not second
    assert first.lifecycle == "initialized"
    assert first.blocked_reason is None
    assert second.lifecycle == "ready"
    assert second.blocked_reason == "blocked"


def test_service_snapshot_read_performs_no_canonical_io(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    engine.status_view()
    expected = engine.service_snapshot()

    monkeypatch.setattr(engine._runtime_store, "observe", lambda: pytest.fail("SQLite"))
    monkeypatch.setattr(
        "devlegate.runtime._git",
        lambda *_args, **_kwargs: pytest.fail("Git"),
    )
    monkeypatch.setattr(engine, "_ticket_store", lambda: pytest.fail("workflow"))

    assert engine.service_snapshot() is expected


def test_service_snapshot_read_does_not_acquire_project_lock(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    with engine._lock():
        snapshot = engine.service_snapshot()
    assert snapshot.lifecycle == "initialized"


def test_cleanup_inventory_save_failure_preserves_owner_observation(
    tmp_path, monkeypatch
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    engine._save_state("idle")
    before = engine._runtime_store.observe()
    monkeypatch.setattr(engine, "_workspace_cleanup_cohort", lambda *_a, **_k: [])
    monkeypatch.setattr(
        engine, "cleanup_workspaces", lambda **_kwargs: {"decisions": []}
    )

    def fail(_state, **_kwargs):
        raise RuntimeStoreError("forced failure")

    monkeypatch.setattr(engine._runtime_store, "replace", fail)
    with pytest.raises(DevlegateError, match="forced failure"):
        engine._publish_workspace_cleanup_inventory()

    assert engine._state == before[0]
    assert engine._runtime_store.observe() == before


@pytest.mark.parametrize("changed_payload", [False, True])
def test_ordinary_save_refuses_revision_changed_after_owner_observation(
    tmp_path, monkeypatch, changed_payload,
):
    # Native admission CAS misses ordinary writes; equal payloads additionally
    # prove that comparing state values cannot substitute for revision admission.
    engine, _ = make_engine(tmp_path, monkeypatch)
    engine._save_state("idle", local_head="observed")
    store = engine._runtime_store
    original = store.replace
    newer = []

    def interleave(state, **kwargs):
        with sqlite3.connect(store.path) as connection:
            payload = json.loads(connection.execute(
                "SELECT payload FROM runtime_state WHERE id = 1",
            ).fetchone()[0])
            if changed_payload:
                payload["local_head"] = "newer"
            connection.execute(
                "UPDATE runtime_state SET payload = ?, revision = revision + 1",
                (json.dumps(payload),),
            )
        # A diagnostic observation after the interleaving must not promote the
        # owner's old desired state to the newly observed revision.
        newer.append(store.observe())
        engine.published_status_payload()
        original(state, **kwargs)

    monkeypatch.setattr(store, "replace", interleave)
    with store.owner_session():
        with pytest.raises(
            DevlegateError, match="generation changed before intent commit",
        ):
            engine._save_state("idle", local_head="stale desired write")
        assert store.observe() == newer[0]
        assert engine._state["local_head"] == "observed"
        with pytest.raises(DevlegateError, match="restart required"):
            engine._save_state("idle")
    restarted = ServiceEngine(engine.env_file)
    assert restarted._state == newer[0][0]
    restarted._save_state("idle", local_head="reopened")
    assert restarted._runtime_store.load()["local_head"] == "reopened"


def test_forced_stop_waits_for_inflight_owner_save(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    entered, release = threading.Event(), threading.Event()
    original = engine._runtime_store.replace
    errors = []

    def replace(state, **kwargs):
        if threading.current_thread().name == "owner-save":
            entered.set()
            assert release.wait(10)
        original(state, **kwargs)

    def save():
        try:
            engine._save_state("agent_running", execution_stage="post-worker")
        except Exception as error:
            errors.append(error)

    monkeypatch.setattr(engine._runtime_store, "replace", replace)
    thread = threading.Thread(target=save, name="owner-save")
    thread.start()
    stopped = threading.Event()

    def stop():
        try:
            engine.request_lifecycle("stop", "request-1", force=True)
            stopped.set()
        except Exception as error:
            errors.append(error)

    stopper = threading.Thread(target=stop)
    try:
        assert entered.wait(10)
        stopper.start()
        assert not stopped.wait(0.1)
    finally:
        release.set()
        thread.join(10)
        stopper.join(10)
    assert not thread.is_alive()
    assert not stopper.is_alive()
    assert not errors
    state = engine._runtime_store.load()
    assert state["execution_interruption_kind"] == "operator_abort"
    assert state["manual_retry_required"]["request_id"] == "request-1"
    assert state["execution_stage"] == "post-worker"
    assert engine._state == state


def test_state_save_reentry_fails_closed(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    before = engine._runtime_store.observe()

    def replace(_state, **_kwargs):
        engine._save_state("agent_running", local_head="nested")

    monkeypatch.setattr(engine._runtime_store, "replace", replace)
    with pytest.raises(DevlegateError, match="reentrant runtime state save"):
        engine._save_state("agent_running", local_head="outer")
    assert engine._runtime_store.observe() == before


def test_forced_stop_rejects_normal_completion_and_survives_restart(
    tmp_path, monkeypatch
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    engine.request_lifecycle("stop", "request-1", force=True)
    before = engine._runtime_store.load()
    with pytest.raises(DevlegateError, match="requires recovery"):
        engine._save_state("idle", clear_execution=True, manual_retry_required=None)
    assert engine._runtime_store.load() == before
    restarted = ServiceEngine(engine.env_file)
    assert restarted._state == before


def test_interrupted_completion_transfers_abort_to_failure(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    engine.request_lifecycle("stop", "request-1", force=True)
    failure = {
        "execution_id": "execution-1",
        "interruption_kind": "operator_abort",
        "manual_retry_required": True,
        "product_head": "unknown",
        "remote_head": "unknown",
        "control_head": "unknown",
        "todo_fingerprint": "unknown",
        "reason": "interrupted",
    }
    engine._save_state(
        "idle", clear_execution=True, manual_retry_required=None,
        failed_executions={"T-1": failure},
    )
    assert engine._runtime_store.load()["failed_executions"]["T-1"] == failure


def test_completion_before_forced_stop_is_not_marked_interrupted(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    engine._save_state("idle", clear_execution=True, local_head="completed")
    engine.request_lifecycle("stop", "request-1", force=True)
    state = engine._runtime_store.load()
    assert state["local_head"] == "completed"
    assert state.get("manual_retry_required") is None
    assert state.get("execution_interruption_kind") is None


def test_ambiguous_commit_blocks_later_saves_and_signals(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    original = engine._runtime_store.replace
    stop = threading.Event()
    engine._stop_event = stop

    def commit_then_fail(state, **kwargs):
        original(state, **kwargs)
        raise RuntimeStoreError("ambiguous commit")

    monkeypatch.setattr(engine._runtime_store, "replace", commit_then_fail)
    with pytest.raises(DevlegateError, match="ambiguous commit"):
        engine._save_state("agent_running", local_head="committed")
    with pytest.raises(DevlegateError, match="restart required"):
        engine.request_lifecycle("stop", "request-1", force=True)
    assert not stop.is_set()
    assert engine._runtime_store.load()["local_head"] == "committed"
    assert ServiceEngine(engine.env_file)._state["local_head"] == "committed"


def test_stop_callback_can_reenter_state_save(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")

    class Stop:
        def request(self, kind, *, source):
            assert kind == "operator_abort" and source == "force"
            assert engine._runtime_store.load()["execution_interruption_kind"] == kind
            engine._save_state("agent_running", local_head="callback")

    engine._stop_event = Stop()
    engine.request_lifecycle("stop", "request-1", force=True)
    assert engine._runtime_store.load()["local_head"] == "callback"


def test_status_and_service_publication_can_be_observed_between_generations(
    tmp_path, monkeypatch
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    old_status = engine.published_status_payload()
    _persist_active_execution(engine, "agent_running", "worker-launch")
    entered, release = threading.Event(), threading.Event()
    original = engine._publish_service_snapshot
    errors = []

    def publish(**kwargs):
        original(**kwargs)
        entered.set()
        assert release.wait(10)

    def refresh():
        try:
            engine._refresh_published_status()
        except Exception as error:
            errors.append(error)

    monkeypatch.setattr(engine, "_publish_service_snapshot", publish)
    thread = threading.Thread(target=refresh)
    thread.start()
    try:
        assert entered.wait(10)
        assert engine.service_snapshot().phase == "agent_running"
        status = engine.published_status_payload()
        assert status.pop("owner_progress")["runtime"]["phase"] == "agent_running"
        old_status.pop("owner_progress")
        execution = status.pop("execution")
        assert execution["phase"] == "agent_running"
        assert execution["stage"] == "worker-launch"
        assert execution["source"] == "owner_progress"
        old_status.pop("execution")
        assert status == old_status
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive()
    assert not errors


def test_long_worker_publishes_live_snapshot_before_blocking(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    worker_entered = threading.Event()
    worker_release = threading.Event()
    stop_event = threading.Event()
    result = []

    def worker(_workspace, _prompt, **_kwargs):
        worker_entered.set()
        durable = engine._runtime_store.load()
        assert durable["phase"] == "agent_running"
        assert durable["execution_start_head"]
        assert worker_release.wait(10)
        stop_event.set()
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine._workers, "run", worker)
    thread = threading.Thread(target=lambda: result.append(engine.serve(stop_event)))
    thread.start()
    assert worker_entered.wait(10)

    snapshot = engine.service_snapshot()
    assert snapshot.lifecycle == "worker"
    assert snapshot.phase == "agent_running"
    assert snapshot.worker_running is True
    assert snapshot.selected_ticket_id == "T-1"
    assert snapshot.execution_id
    published = engine.published_status_payload()
    assert published["owner_progress"]["runtime"]["selected_ticket_id"] == "T-1"
    assert (published["owner_progress"]["runtime"]["execution_id"]
            == snapshot.execution_id)

    worker_release.set()
    thread.join(10)
    assert not thread.is_alive()
    assert result == [0]
    assert engine.service_snapshot().worker_running is False


def test_worker_running_clears_when_worker_raises(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)

    def worker(_workspace, _prompt, **_kwargs):
        raise RuntimeError("worker exploded")

    monkeypatch.setattr(engine._workers, "run", worker)
    with pytest.raises(RuntimeError, match="worker exploded"):
        run_test_iteration(engine)

    snapshot = engine.service_snapshot()
    assert snapshot.worker_running is False
    assert snapshot.phase == "agent_running"


def test_stranded_agent_running_is_not_reported_as_live(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", None, "stranded-execution")
    restarted = ServiceEngine(engine.env_file)

    snapshot = restarted.service_snapshot()
    assert snapshot.phase == "agent_running"
    assert snapshot.worker_running is False
    assert snapshot.execution_id == "stranded-execution"


@pytest.mark.parametrize(
    ("phase", "stage"),
    [
        ("agent_running", "worker-launch"),
    ],
)
def test_restarted_active_execution_has_no_current_service_evidence(
    tmp_path, monkeypatch, phase, stage
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, phase, stage)

    restarted = ServiceEngine(engine.env_file)

    assert restarted._owned_execution_id is None
    assert restarted.live_execution_evidence() is None


@pytest.mark.parametrize(
    ("phase", "stage"),
    [
        ("agent_pending", "lifecycle"),
        ("agent_running", "worker-launch"),
        ("agent_running", "post-worker"),
    ],
)
def test_current_service_execution_ownership_produces_evidence(
    tmp_path, monkeypatch, phase, stage
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, phase, stage)
    engine._owned_execution_id = "execution-1"

    assert engine.live_execution_evidence() == {
        "ticket_id": "T-1",
        "execution_id": "execution-1",
        "stage": stage,
        "ownership": "current-service",
    }


def test_execution_ownership_evidence_rejects_wrong_process_execution(
    tmp_path, monkeypatch
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "post-worker")
    engine._owned_execution_id = "different-execution"

    assert engine.live_execution_evidence() is None


def test_worker_evidence_still_requires_matching_live_identity(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    identity = {
        "execution_id": "execution-1",
        "pid": 1,
        "pgid": 1,
        "sid": 1,
        "boot_id": "test-boot",
        "start_time": 0,
    }
    _persist_active_execution(
        engine, "agent_running", "worker-running", worker_identity=identity
    )
    engine._owned_execution_id = "execution-1"
    monkeypatch.setattr(engine._workers, "owns", lambda _execution_id: True)

    monkeypatch.setattr(
        "devlegate.worker_supervisor.observe_worker_identity",
        lambda _identity: "matching-live",
    )

    assert engine.live_execution_evidence() == {
        "ticket_id": "T-1",
        "execution_id": "execution-1",
        "stage": "worker-running",
        "ownership": "current-service",
        "identity_state": "matching-live",
    }

    monkeypatch.setattr(
        "devlegate.worker_supervisor.observe_worker_identity",
        lambda _identity: "not-live",
    )
    assert engine.live_execution_evidence() is None


def pending_delivery_engine(tmp_path, monkeypatch):
    from test_exact_product_delivery import accepted_execution

    engine, *_ = accepted_execution(tmp_path, monkeypatch)
    integrate = engine._integrate_accepted

    def interrupt(*_args):
        raise SystemExit("admitted delivery")

    monkeypatch.setattr(engine, "_integrate_accepted", interrupt)
    with pytest.raises(SystemExit, match="admitted delivery"):
        run_test_iteration(engine)
    monkeypatch.setattr(engine, "_integrate_accepted", integrate)
    return ServiceEngine(engine.env_file)


def test_accepted_integration_takes_plan_and_status_precedence(tmp_path, monkeypatch):
    engine = pending_delivery_engine(tmp_path, monkeypatch)

    assert engine.published_status_payload()["integration"] == {
        "ticket_id": "T-1", "state": "in-progress",
    }
    snapshot = engine.status_view()

    assert snapshot.lifecycle_integration == ("T-1", "in-progress")
    assert snapshot.plan.action == "none"
    assert "accepted integration recovery in progress" in snapshot.plan.reason
    assert engine.service_snapshot().lifecycle == "initialized"

    engine._publish_workflow_blocker("recovery refused")
    payload = engine.published_status_payload()
    assert payload["integration"]["ticket_id"] == "T-1"
    assert payload["plan"]["action"] == "blocked"
    assert payload["plan"]["reason"] == "recovery refused"
    assert run_test_iteration(engine) == 0
    assert engine.published_status_payload()["integration"] is None


def test_status_integration_uses_durable_state_after_failed_save(tmp_path, monkeypatch):
    engine = pending_delivery_engine(tmp_path, monkeypatch)
    # Even an invalid nested mutation cannot replace native delivery authority.
    engine._state["delivery"]["ticket_id"] = "T-2"
    with pytest.raises(
        DevlegateError, match="runtime state changed before owner write",
    ):
        engine._save_state("idle")
    assert engine.published_status_payload()["integration"] == {
        "ticket_id": "T-1", "state": "in-progress",
    }


def test_status_reads_integration_and_workflow_in_one_snapshot(tmp_path, monkeypatch):
    from devlegate import workflow_index

    engine = pending_delivery_engine(tmp_path, monkeypatch)
    head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    engine._observe_workflow_index(head)
    original = workflow_index.observed_graph
    before = engine.published_status_payload()
    new_plan = ExecutionPlan("blocked", "owner advanced during store read")

    def publish_progress():
        engine._publish_service_snapshot(lifecycle="stopping")
        with engine._snapshot_lock:
            engine._published_plan = new_plan

    def interleaved(connection, *args, **kwargs):
        assert connection.in_transaction
        owner = threading.Thread(target=publish_progress)
        owner.start()
        owner.join(5)
        assert not owner.is_alive(), "store reads must not hold the progress lock"
        writer = engine._runtime_store._connect(read_only=False)
        try:
            state = json.loads(writer.execute(
                "SELECT payload FROM runtime_state WHERE id = 1"
            ).fetchone()[0])
            state["reconciliation"] = {"state": "new observation"}
            writer.execute(
                "UPDATE runtime_state SET payload = ?", (json.dumps(state),),
            )
            writer.execute(
                "UPDATE workflow_observation SET control_head = ?", ("f" * 40,)
            )
            writer.commit()
        finally:
            writer.close()
        return original(connection, *args, **kwargs)

    monkeypatch.setattr(workflow_index, "observed_graph", interleaved)
    payload = engine.published_status_payload()
    assert payload["integration"]["ticket_id"] == "T-1"
    assert payload["workflow_observation"]["control_head"] == head
    assert payload["reconciliation"] == before["reconciliation"]
    assert payload["owner_progress"] == before["owner_progress"]
    assert payload["plan"] == before["plan"]
    monkeypatch.setattr(workflow_index, "observed_graph", original)
    after = engine.published_status_payload()
    assert after["workflow_observation"]["control_head"] == "f" * 40
    assert after["reconciliation"] == {"state": "new observation"}
    assert after["owner_progress"]["service"]["lifecycle"] == "stopping"
    assert after["plan"] == new_plan.as_dict()


@pytest.mark.parametrize("owner", ["T-1", "T-2"])
def test_pending_cycle_ref_retirement_keeps_its_failure_current(
    tmp_path, monkeypatch, owner,
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    monkeypatch.setattr(engine, "live_execution_evidence", lambda: None)
    state = {
        "phase": "idle",
        "execution_ref_retirement": {
            "branch": f"devlegate/work/{owner}/{'1' * 64}",
        },
    }
    history = [("kanban/todo/T-1.md", "blob"), ("kanban/review/T-1.md", "blob")]
    assert engine._historical_failure_retired(
        "T-1", {"execution_id": "old"}, state, history,
    ) == (owner != "T-1")


def test_live_superseding_execution_hides_only_its_historical_failure(
    tmp_path, monkeypatch
):
    engine, _state = make_engine(tmp_path, monkeypatch)
    _persist_active_execution(engine, "agent_running", "worker-launch")
    metadata = {
        "execution_id": "old-execution",
        "product_head": "old-product",
        "remote_head": "old-remote",
        "control_head": "old-control",
        "todo_fingerprint": "old-todo",
        "reason": "old failure",
        "report_unavailable": True,
    }
    engine._save_state(
        "agent_running",
        failed_executions={"T-1": metadata, "T-99": metadata},
    )
    engine._owned_execution_id = "execution-1"

    active = engine.status_view()

    assert [failure.ticket_id for failure in active.failed_executions] == ["T-99"]
    assert "T-1" not in active.as_dict()["failed_executions"]

    # A live owner cannot hide a failure recorded for that very generation.
    engine._save_state("agent_running", failed_executions={
        "T-1": {**metadata, "execution_id": "execution-1"}, "T-99": metadata,
    })
    assert {f.ticket_id for f in engine.status_view().failed_executions} == {
        "T-1", "T-99",
    }

    engine._owned_execution_id = None
    ended = engine.status_view()

    assert {failure.ticket_id for failure in ended.failed_executions} == {"T-1", "T-99"}


def test_guarded_status_does_not_publish_owner_progress(tmp_path, monkeypatch):
    engine, state = make_engine(tmp_path, monkeypatch)
    control = next((state / "worktrees").glob("*/control"))
    (control / "kanban/todo/T-1.md").write_text("invalid workflow\n")

    blocked = engine.status_view()
    snapshot = engine.service_snapshot()
    assert blocked.plan.action == "blocked"
    assert snapshot.lifecycle == "initialized"
    assert snapshot.blocked_reason is None
    assert snapshot.worker_running is False

    (control / "kanban/todo/T-1.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Control ticket"\n---\nwork\n'
    )
    engine.status_view()
    assert engine.service_snapshot().blocked_reason is None


def test_bound_execution_is_current_and_blocks_other_runnable_tickets(
    tmp_path, monkeypatch
):
    engine, state = make_engine(tmp_path, monkeypatch)
    control = next((state / "worktrees").glob("*/control"))
    (control / "kanban/todo/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Second"\n---\nwork\n'
    )
    git(control, "add", "kanban/todo/T-2.md")
    git(control, "commit", "-m", "add second ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    _persist_active_execution(engine, "agent_pending", "lifecycle")

    snapshot = engine.status_view()

    assert snapshot.bound_ticket_id == "T-1"
    assert snapshot.eligible == ()
    assert snapshot.blocked == (
        ("T-2", "Second", BlockedReason("active-execution", ticket_id="T-1")),
    )
    assert snapshot.blocked == (
        ("T-2", "Second", BlockedReason("active-execution", ticket_id="T-1")),
    )


def test_service_snapshot_keeps_last_known_coordinates(tmp_path, monkeypatch):
    engine, _state = make_engine(tmp_path, monkeypatch)
    engine.status_view()
    expected = engine.service_snapshot()

    monkeypatch.setattr(
        engine,
        "_status_git_observation",
        lambda: pytest.fail("unexpected fresh observation"),
    )
    observed = engine.service_snapshot()
    assert observed.product == expected.product
    assert observed.control == expected.control
