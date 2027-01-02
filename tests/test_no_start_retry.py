# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Retained-execution retry authority at real owner/IPC/SQLite boundaries."""

import dataclasses
import errno
import json
import os
import pty
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from _control_support import Devlegate, control_fixture, control_publisher, git, invoke
from _ipc_support import UnixIPCServer, request
from runtime_helpers import run_test_iteration

from devlegate.cli import ReadOnlyView, _render_hosted_status_text
from devlegate.execution_containment import (
    LinuxCgroupContainmentProvider,
    probe_containment,
)
from devlegate.resource_binding import UnprovenResource
from devlegate.runtime import (
    DevlegateError,
    OperatorCommand,
    _retry_request_fingerprint,
)
from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore
from devlegate.worker_attempt import NO_START_HOLD, WorkerAttemptState
from devlegate.worker_supervisor import WorkerAdmissionClosed


class OwnerLost(BaseException):
    pass


def retry_command(request_id="intentional"):
    return OperatorCommand(
        request_id, "retry", _retry_request_fingerprint("T-1"), "T-1",
    )


@pytest.fixture
def held(tmp_path, monkeypatch, short_state_dir):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    repo, config, state = control_fixture(tmp_path)
    config.write_text(config.read_text().replace(str(state), str(short_state_dir)))
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    launches, formations, trees = [], [], []

    class Reject(LinuxCgroupContainmentProvider):
        def create(self, launch_id):
            boundary = super().create(launch_id)
            spawn = boundary.spawn

            def reject(command, **kwargs):
                launches.append(launch_id)
                (kwargs["cwd"] / "operator-wip").write_bytes(b"retain\x00")
                return spawn(command, **{**kwargs, "cwd": tmp_path / "absent"})

            boundary.spawn = reject
            return boundary

    provider = Reject()
    connect = SQLiteRuntimeStore._connect

    def observed_connect(store, **kwargs):
        connection = connect(store, **kwargs)

        def observe(action, table, *_):
            if action == sqlite3.SQLITE_INSERT and table == "checkpoint_formation":
                formations.append(table)
            return sqlite3.SQLITE_OK

        connection.set_authorizer(observe)
        return connection

    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", observed_connect)

    def reopen():
        engine = Devlegate(config)
        engine._workers.containment_provider = provider
        original_git = engine._git_runtime

        def observed_git(path, *args, **kwargs):
            if "write-tree" in args:
                trees.append(args)
            return original_git(path, *args, **kwargs)

        monkeypatch.setattr(engine, "_git_runtime", observed_git)
        monkeypatch.setattr(engine, "_worker_return_report",
                            lambda *_: pytest.fail("synthetic report"))
        return engine

    owner = reopen()
    assert run_test_iteration(owner) == 0
    with pytest.raises(DevlegateError, match="two proved launch rejections"):
        run_test_iteration(owner)
    original = owner._execution_generation_binding().worker_attempt()
    with pytest.raises(DevlegateError, match="two proved launch rejections"):
        run_test_iteration(owner)
    yield SimpleNamespace(owner=owner, reopen=reopen, launches=launches,
                          original=original, config=config, repo=repo)
    assert not formations and not trees
    with sqlite3.connect(owner._runtime_store.path) as connection:
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (1,)
        assert connection.execute(
            "SELECT count(*) FROM report_publication",
        ).fetchone() == (0,)
    workspace = owner._execution_generation_binding().manager.path
    assert (workspace / "operator-wip").read_bytes() == b"retain\x00"


def admit(owner, request_id="intentional"):
    command = retry_command(request_id)
    with owner._lock():
        owner._admit_operator_command(command)
    assert command.admission_result == {"accepted": True, "ticket_id": "T-1"}
    return command


@pytest.mark.parametrize("barrier", ["exhausted", "workspace"])
def test_exhausted_hold_observes_real_control_and_current_workflow(
    held, tmp_path, barrier,
):
    publisher = control_publisher(tmp_path)
    git(publisher, "pull", "--ff-only", "origin", "devlegate/control")
    (publisher / "observation.txt").write_text("legitimate unrelated control update\n")
    todo = publisher / held.owner.todo_path
    # Use the fixture's committed ticket format for an independent runnable ticket.
    source = next(todo.glob("T-1.md"))
    (todo / "T-2.md").write_text(source.read_text().replace("T-1", "T-2"))
    git(publisher, "add", ".")
    git(publisher, "commit", "-m", "Add independent work")
    git(publisher, "push", "origin", "devlegate/control")
    head = git(publisher, "rev-parse", "HEAD").stdout.strip()
    owner = held.reopen()
    if barrier == "workspace":
        workspace = owner._execution_generation_binding().manager.path
        git(workspace, "add", "operator-wip")
        git(workspace, "-c", "user.name=Fixture", "-c", "user.email=f@example.com",
            "commit", "-m", "Preserved operator work")
    for _ in range(2):
        reason = {"exhausted": "two proved launch rejections",
                  "workspace": "workspace"}[barrier]
        with pytest.raises(DevlegateError, match=reason):
            run_test_iteration(owner)
        payload = owner.published_status_payload()
        assert payload["workflow_observation"]["control_head"] == head
        assert payload["tickets"]["counts"]["todo"] == 2
        assert owner._state["execution_id"] == held.original.execution_id
        assert owner._execution_generation_binding().worker_attempt() == held.original
        assert len(held.launches) == 2
    if barrier == "exhausted":
        # A grant awaiting safe proofs does not override later workflow refusal.
        admit(owner, "before-supersession")
    # A superseded selected ticket is observed, but cannot authorize a dispatch.
    git(publisher, "mv", f"{owner.todo_path}/T-1.md", f"{owner.done_path}/T-1.md")
    git(publisher, "commit", "-m", "Move selected ticket")
    git(publisher, "push", "origin", "devlegate/control")
    with pytest.raises(DevlegateError, match="unexpected bound execution state done"):
        run_test_iteration(owner)
    assert len(held.launches) == 2
    assert not owner._retry_candidates()


@pytest.mark.parametrize("cut", [
    "before-ack", "after-insert", "after-commit",
])
def test_retry_receipt_and_native_consumption_reopen_cuts(held, monkeypatch, cut):
    owner = held.owner
    ack = {"accepted": True, "ticket_id": "T-1"}
    if cut == "before-ack":
        command = retry_command()
        record = owner._record_operator_admission

        def lose_after_receipt(command):
            record(command)
            raise OwnerLost()

        monkeypatch.setattr(owner, "_record_operator_admission", lose_after_receipt)
        with owner._lock(), pytest.raises(OwnerLost):
            owner._admit_operator_command(command)
        assert command.admission_result is None
    else:
        command = admit(owner)
    receipt = owner._mutable_receipt(command.request_id)
    grant = command.no_start_dispatch
    assert receipt["no_start_dispatch"] == dataclasses.asdict(grant)
    assert grant.prior_launch_id == held.original.launch_id
    assert grant.launch_id not in held.launches
    assert len(held.launches) == 2  # ACK has no worker effect.
    if cut != "before-ack":
        commit = SQLiteRuntimeStore._commit

        def cut_commit(store, connection):
            current = connection.execute(
                "SELECT state FROM worker_attempt WHERE launch_id = ?",
                (grant.launch_id,),
            ).fetchone()
            if current is not None and current[0] == "admitted":
                if cut == "after-commit":
                    commit(store, connection)
                raise OwnerLost()
            return commit(store, connection)

        monkeypatch.setattr(SQLiteRuntimeStore, "_commit", cut_commit)
        with pytest.raises(OwnerLost):
            run_test_iteration(owner)
        monkeypatch.setattr(SQLiteRuntimeStore, "_commit", commit)
    owner = held.reopen()
    assert owner.submit_retry(
        "T-1", request_id=command.request_id,
    ) == ack
    if cut == "after-commit":
        with pytest.raises(DevlegateError, match="unknown"):
            run_test_iteration(owner)
        assert len(held.launches) == 2
        latest = owner._execution_generation_binding().worker_attempt()
        assert latest.launch_id == grant.launch_id
    else:
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(owner)
        assert held.launches[-1] == grant.launch_id
        assert len(held.launches) == 3
        owner = held.reopen()
        assert owner.submit_retry(
            "T-1", request_id=command.request_id,
        ) == ack
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(owner)
        assert len(held.launches) == 3
        # A new deliberate retry binds the new settled rejection, not the old ACK.
        second = admit(owner, "second-intention")
        assert second.no_start_dispatch.prior_launch_id == grant.launch_id
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(owner)
        assert held.launches[-1] == second.no_start_dispatch.launch_id
        assert len(held.launches) == 4
    latest = owner._execution_generation_binding().worker_attempt()
    assert (latest.execution_id, latest.generation, latest.start) == (
        held.original.execution_id, held.original.generation, held.original.start,
    )


def test_retry_native_transaction_validates_exact_grant_and_revision(held, monkeypatch):
    from native_worker_support import admit_bound_worker, admit_native

    owner = held.owner
    command = admit(owner)
    binding = owner._execution_generation_binding()
    grant = command.no_start_dispatch
    stale = dataclasses.replace(
        held.original, attempt=held.original.attempt + 1, launch_id=grant.launch_id,
        owner_revision="sqlite:0", state=WorkerAttemptState.ADMITTED, returncode=None,
    )
    with pytest.raises(RuntimeStoreError, match="revision|differs from launch state"):
        admit_native(owner._runtime_store, stale)
    statements = []
    connect = SQLiteRuntimeStore._connect

    def traced(store, **kwargs):
        connection = connect(store, **kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", traced)
    with owner._lock():
        with pytest.raises(UnprovenResource, match="differs from retry authority"):
            admit_bound_worker(binding, held.original.start, "f" * 32,
                                owner._workers.launch_evidence("f" * 32))
        assert owner._runtime_store.worker_attempt(
            held.original.execution_id,
        ) == held.original
        admit_bound_worker(binding, held.original.start, grant.launch_id,
                             owner._workers.launch_evidence(grant.launch_id))
    begin = max(i for i, sql in enumerate(statements) if sql == "BEGIN IMMEDIATE")
    insert = next(i for i in range(begin, len(statements))
                  if statements[i].startswith("INSERT INTO worker_attempt"))
    assert any("SELECT payload FROM runtime_state" in sql
               for sql in statements[begin:insert])
    assert any("WHERE launch_id =" in sql for sql in statements[begin:insert])
    assert "COMMIT" in statements[insert:]
    with pytest.raises(RuntimeStoreError, match="revision changed"):
        admit_native(owner._runtime_store, binding.worker_attempt())
    owner = held.reopen()
    with pytest.raises(DevlegateError, match="unknown"):
        run_test_iteration(owner)
    assert len(held.launches) == 2


@pytest.mark.parametrize("barrier", ["closed", "cancelled"])
def test_consumed_manual_grant_does_not_survive_closed_or_cancellation(
    held, monkeypatch, barrier,
):
    from native_worker_support import admit_native

    owner = held.owner
    command = admit(owner)
    if barrier == "cancelled":
        with owner._lock():
            owner._save_state(
                "agent_pending", execution_interruption_kind="operator_abort",
            )
        grant = command.no_start_dispatch
        cancelled_attempt = dataclasses.replace(
            held.original, attempt=held.original.attempt + 1, launch_id=grant.launch_id,
            owner_revision=owner._runtime_store.observe()[1],
            state=WorkerAttemptState.ADMITTED, returncode=None,
        )
        with pytest.raises(RuntimeStoreError, match="cancelled"):
            admit_native(owner._runtime_store, cancelled_attempt)
        with pytest.raises(DevlegateError, match="cancelled"):
            run_test_iteration(owner)
        assert len(held.launches) == 2
    else:
        def closed(*_args, **_kwargs):
            raise WorkerAdmissionClosed()

        monkeypatch.setattr(owner._workers, "run", closed)
        assert run_test_iteration(owner) == 0
        latest = owner._execution_generation_binding().worker_attempt()
        assert latest.state == WorkerAttemptState.CLOSED
        with sqlite3.connect(owner._runtime_store.path) as connection:
            assert connection.execute(
                "SELECT count(*) FROM worker_attempt WHERE state = 'launch-failed'",
            ).fetchone() == (2,)
    owner = held.reopen()
    assert owner.submit_retry(
        "T-1", request_id=command.request_id,
    ) == command.admission_result
    with pytest.raises(DevlegateError, match="cancelled|two proved launch rejections"):
        run_test_iteration(owner)
    assert len(held.launches) == 2
    if barrier == "closed":
        fresh = admit(owner, "after-drain")
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(owner)
        assert held.launches[-1] == fresh.no_start_dispatch.launch_id


def test_real_retry_ipc_receipt_before_dispatch_duplicates_and_distinct_requests(
    held, monkeypatch,
):
    owner = held.owner
    queued = threading.Event()
    monkeypatch.setattr(owner, "wake", queued.set)
    owner.ensure_hosted_views()
    server = UnixIPCServer(owner, owner.ipc_socket_path)
    server.start()
    try:
        status = request(owner.ipc_socket_path, "human-status", "status").result
        text = _render_hosted_status_text(ReadOnlyView(
            None, "ready", owner_progress=status["owner_progress"],
            committed_workflow=status, observed_execution=status["execution"],
            owner_plan=status["plan"],
        ))
        assert "worker did not start" in text
        assert "devlegate retry <ticket-id>" in text
        candidates = request(owner.ipc_socket_path, "candidates", "retry-candidates")
        expected = owner._retry_binding("T-1")
        assert candidates.result["candidates"] == [
            {"id": "T-1", "title": owner._ticket_store().by_id["T-1"].title,
             "reason": NO_START_HOLD, "kind": "no-start", **expected},
        ]
        with ThreadPoolExecutor(max_workers=2) as clients:
            pending = clients.submit(
                request, owner.ipc_socket_path, "ipc-intention", "retry",
                {"ticket_id": "T-1"},
            )
            assert queued.wait(5)
            command, scheduler = owner._claim_owner_work(True)
            assert command is not None and not scheduler
            with owner._lock():
                owner._admit_operator_command(command)
            response = pending.result(5)
            assert response.result == {"accepted": True, "ticket_id": "T-1"}
            duplicate = request(
                owner.ipc_socket_path, "ipc-intention", "retry", {"ticket_id": "T-1"},
            )
            assert duplicate.result == response.result
            conflicting = request(
                owner.ipc_socket_path, "ipc-intention", "retry", {"ticket_id": "T-2"},
            )
            assert conflicting.error is not None
            owner._release_operator_command()
            queued.clear()
            competing = clients.submit(
                request, owner.ipc_socket_path, "different-intention", "retry",
                {"ticket_id": "T-1", **expected},
            )
            assert queued.wait(3)
            command, scheduler = owner._claim_owner_work(True)
            assert command is not None and not scheduler
            with owner._lock(), pytest.raises(
                DevlegateError, match="not currently retryable",
            ):
                owner._admit_operator_command(command)
            owner._release_operator_command()
            assert competing.result(3).error is not None
            # The persisted active grant still refuses a new ID without a command.
            with owner._lock(), pytest.raises(
                DevlegateError, match="not currently retryable",
            ):
                owner._admit_operator_command(retry_command("different-intention"))
    finally:
        server.stop()
        owner.end_hosted_owner()
    restored = held.reopen()
    assert restored.submit_retry(
        "T-1", request_id="ipc-intention", expected=expected,
    ) == response.result
    with pytest.raises(DevlegateError, match="two proved launch rejections"):
        run_test_iteration(restored)
    assert len(held.launches) == 3
    eligibility = restored._runtime_store.no_start_eligibility(restored._state)
    assert eligibility.reason == NO_START_HOLD


def test_accepted_no_start_grant_waits_for_lifecycle_drain(held):
    owner = held.owner
    command = admit(owner)
    owner.request_lifecycle("stop", "drain-before-launch")
    with owner._lock(), pytest.raises(DevlegateError, match="draining"):
        owner._admit_operator_command(retry_command("during-drain"))
    assert run_test_iteration(owner) == 0
    assert owner._execution_generation_binding().worker_attempt() == held.original
    restored = held.reopen()
    with pytest.raises(DevlegateError, match="two proved launch rejections"):
        run_test_iteration(restored)
    assert held.launches[-1] == command.no_start_dispatch.launch_id
    assert len(held.launches) == 3


@pytest.mark.parametrize("cut,mode", [
    ("gate-drain", "automatic"),
    ("before-commit", "first"),
    ("before-commit", "automatic"),
    ("insert-drain", "manual"),
])
def test_native_admission_boundary_reopens_without_stranding_or_duplicate_spawn(
    tmp_path, monkeypatch, short_state_dir, mode, cut,
):
    from devlegate import runtime, worker_attempt
    from devlegate.blackboard_store import BlackboardStore

    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    repo, config, state = control_fixture(tmp_path)
    config.write_text(config.read_text().replace(str(state), str(short_state_dir)))
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    launches = []

    class Reject(LinuxCgroupContainmentProvider):
        def create(self, launch_id):
            boundary = super().create(launch_id)
            spawn = boundary.spawn

            def reject(command, **kwargs):
                launches.append(launch_id)
                (kwargs["cwd"] / "operator-wip").write_bytes(b"preserved\x00")
                return spawn(command, **{**kwargs, "cwd": tmp_path / "absent"})

            boundary.spawn = reject
            return boundary

    provider = Reject()
    owner._workers.containment_provider = provider
    if mode != "first":
        assert run_test_iteration(owner) == 0
    if mode == "manual":
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(owner)
        command = admit(owner)
        grant = command.no_start_dispatch
    before_launches = list(launches)
    before = owner._runtime_store.worker_attempt(owner._state.get("execution_id", ""))
    original_admit = worker_attempt.admit_attempt
    original_commit = SQLiteRuntimeStore._commit
    original_save = owner._save_state
    original_artifact = runtime.write_worker_prompt_artifact
    retained = {}

    def artifact(*args, **kwargs):
        result = original_artifact(*args, **kwargs)
        board = BlackboardStore(owner._runtime_store, "T-1")
        retained["note"] = board.save(
            "Admission cut", "Preserved context", "text",
            execution=owner._state["execution_id"],
        )["id"]
        retained["execution"] = owner._state["execution_id"]
        retained["intent"] = owner._resource_intent()
        if cut == "gate-drain":
            owner.request_lifecycle("stop", "gate-drain")
        return result

    def observe_old():
        # A distinct thread/connection physically reopens while the writer owns
        # BEGIN IMMEDIATE: only the valid pending state may be visible.
        with ThreadPoolExecutor(max_workers=1) as readers:
            observed = readers.submit(Devlegate, config).result(timeout=10)
        assert observed._state["phase"] == "agent_pending"
        assert observed._state.get("execution_stage") is None
        assert observed._runtime_store.worker_attempt(
            observed._state["execution_id"],
        ) == before

    def admission(connection, worker):
        observe_old()
        original_admit(connection, worker)
        observe_old()
        if cut == "insert-drain":
            owner.request_lifecycle("stop", "insert-drain")

    def commit(store, connection):
        row = connection.execute(
            "SELECT state FROM worker_attempt WHERE execution_id = ? "
            "ORDER BY attempt DESC LIMIT 1", (owner._state.get("execution_id"),),
        ).fetchone()
        if row == ("admitted",) and cut == "before-commit":
            raise OwnerLost()
        original_commit(store, connection)

    def save(phase, **fields):
        if fields.get("execution_stage") == "worker-launch":
            observe_old()
        original_save(phase, **fields)

    with monkeypatch.context() as patches:
        patches.setattr(runtime, "write_worker_prompt_artifact", artifact)
        patches.setattr("devlegate.runtime_store.admit_attempt", admission)
        patches.setattr(SQLiteRuntimeStore, "_commit", commit)
        patches.setattr(owner, "_save_state", save)
        if cut == "before-commit":
            with pytest.raises(OwnerLost):
                run_test_iteration(owner)
        else:
            assert run_test_iteration(owner) == 0
    assert launches == before_launches  # No native spawn during any drain/cut.
    assert owner._watchdog_view is None
    assert not owner._published_snapshot.worker_running
    restored = Devlegate(config)  # Physical SQLite reopen, not an in-memory replay.
    restored._workers.containment_provider = provider
    execution = retained["execution"]
    assert restored._state["execution_id"] == execution
    assert restored._resource_intent() == retained["intent"]
    if mode != "first":
        workspace = restored._execution_generation_binding().manager.path
        assert (workspace / "operator-wip").read_bytes() == b"preserved\x00"
    assert BlackboardStore(restored._runtime_store, "T-1").read(
        retained["note"], None,
    )["content"] == "Preserved context"
    latest = restored._runtime_store.worker_attempt(execution)
    closed = cut == "insert-drain"
    assert restored._state["phase"] == "agent_pending"
    if closed:
        assert latest.state == WorkerAttemptState.CLOSED
    else:
        assert latest == before  # Includes first launch with no native row.
    if mode == "manual" and closed:
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(restored)
    else:
        if mode == "first":
            assert run_test_iteration(restored) == 0
        else:
            with pytest.raises(
                DevlegateError, match="two proved launch rejections",
            ):
                run_test_iteration(restored)
        assert len(launches) == len(before_launches) + 1
        if mode == "manual":
            assert launches[-1] == grant.launch_id
    with sqlite3.connect(restored._runtime_store.path) as connection:
        assert connection.execute(
            "SELECT count(*) FROM checkpoint_formation",
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT count(*) FROM report_publication",
        ).fetchone() == (0,)
        if mode == "manual":
            assert connection.execute(
                "SELECT count(*) FROM worker_attempt WHERE launch_id = ?",
                (grant.launch_id,),
            ).fetchone() == (1,)


def test_unsupported_launch_state_without_native_authority_is_not_repaired(
    tmp_path, monkeypatch,
):
    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    save = owner._save_state

    def unsupported_save(phase, **fields):
        if fields.pop("worker_admission", None) is not None:
            # Deliberately manufacture unsupported aggregate-only authority;
            # this is not a reachable owner durability cut.
            save(phase, **fields)
            raise OwnerLost()
        save(phase, **fields)

    monkeypatch.setattr(owner, "_save_state", unsupported_save)
    with pytest.raises(OwnerLost):
        run_test_iteration(owner)
    restored = Devlegate(config)
    execution = restored._state["execution_id"]
    assert restored._runtime_store.worker_attempt(execution) is None
    monkeypatch.setattr(
        restored._workers, "run", lambda *_a, **_kw: pytest.fail("duplicate spawn"),
    )
    with pytest.raises(DevlegateError, match="worker launch admission is missing"):
        run_test_iteration(restored)
    assert restored._runtime_store.worker_attempt(execution) is None
    assert restored._runtime_store.formation(execution) is None
    assert restored._state.get("pending_execution_report") is None


@pytest.mark.parametrize("mode", [
    "no-report", "completed", "incomplete", "blocked", "invalid-report",
    "duplicate-report", "ordinary-429", "unsupported", "missing-session",
    "wrong-session", "nonterminal", "moved-start", "owner-abort",
])
def test_return_decision_requires_terminal_attribution_and_no_report_invocation(mode):
    """The real native witness proves effects; this isolates independent refusal axes.

    In particular a rejected reserved invocation is not the absence of a report.
    """
    from devlegate.opencode_adapter import OpenCodeDecoder, OpenCodeProtocolError
    from devlegate.worker_egress import WorkerEgressParser, WorkerRunResult

    parser = WorkerEgressParser()
    decoder = OpenCodeDecoder(
        "other/inert" if mode == "unsupported" else "openai/inert",
        "ses_expected" if mode == "wrong-session" else None,
    )
    report_modes = {"completed", "incomplete", "blocked", "invalid-report",
                    "duplicate-report"}
    if mode in report_modes:
        value = {"type": "tool_use", "sessionID": "ses_exact", "part": {
            "type": "tool", "tool": "devlegate_report", "state": {
                "status": "completed", "input": {
                    "outcome": (mode if mode in {"incomplete", "blocked"}
                                else "completed"),
                    "summary": None if mode == "invalid-report" else "typed report",
                    "remaining": [], "questions": [],
                },
            },
        }}
        decoder.decode(json.dumps(value).encode(), semantic_handler=parser.consume)
        if mode == "duplicate-report":
            decoder.decode(json.dumps(value).encode(), semantic_handler=parser.consume)
    error = {"type": "error", "sessionID": "ses_exact", "error": {
        "name": "APIError", "data": {
            "statusCode": 429 if mode == "ordinary-429" else 503,
            "isRetryable": True,
        },
    }}
    if mode == "invalid-report":
        # A poisoned invocation also forbids the new allowance continuation;
        # the remaining report outcomes exercise the common gate once.
        error["error"]["data"] = {
            "statusCode": 429,
            "responseBody": json.dumps({"error": {"type": "usage_limit_reached"}}),
        }
    if mode == "missing-session":
        del error["sessionID"]
    transport = None
    try:
        decoder.decode(json.dumps(error).encode(), semantic_handler=parser.consume)
        if mode == "nonterminal":
            decoder.decode(json.dumps({"type": "text", "sessionID": "ses_exact",
                                       "part": {"text": "recovered"}}).encode())
    except OpenCodeProtocolError as error:
        transport = str(error)
    claim, egress = parser.finish()
    run = WorkerRunResult(
        1, transport, claim, egress, process_started=True, return_observed=True,
        observation=decoder.finish(1, transport is None),
        report_invoked=parser.report_invoked,
    )
    worker = SimpleNamespace(execution_id="exact", attempt=1, start="start")
    workspace = SimpleNamespace(head="moved" if mode == "moved-start" else "start")
    binding = SimpleNamespace(
        require_current=lambda: None, worker_attempt=lambda: worker,
        require_local=lambda **_: workspace,
    )
    owner = SimpleNamespace(
        _state={"execution_start_head": "start", "execution_interruption_kind": (
            "operator_abort" if mode == "owner-abort" else None
        )},
        _stop_before_admission=lambda: False,
        _require_execution_generation=lambda **_: None,
        _execution_generation_binding=lambda: binding,
        _runtime_store=SimpleNamespace(observe=lambda: (None, "sqlite:1")),
    )
    fact = Devlegate._eligible_worker_interruption(owner, workspace, run)
    assert (fact is not None) == (mode == "no-report")
    assert run.report_invoked == (mode in report_modes)


@pytest.mark.parametrize("cut", [
    "settled", "before-return", "after-return", "after-admission", "unproven",
    "ipc", "force-stop", "force-restart",
    "reset", "amended", "abandonment", "wait", "missing-session", "wrong-session",
    "moved-start", "return-force-stop", "return-reset",
    "allowance-known", "allowance-unknown", "allowance-known-manual",
])
def test_terminal_transient_retains_subject_and_native_session_after_reopen(
    tmp_path, monkeypatch, short_state_dir, cut,
):
    """A returned provider failure keeps WIP; a new native launch reports once.

    The no-start receipt witness cannot prove reuse after an actual process ran.
    This crosses production owner, Git, SQLite, containment and JSONL boundaries.
    """
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    repo, config, state = control_fixture(tmp_path)
    config.write_text(config.read_text().replace(str(state), str(short_state_dir))
                      .replace("OPENCODE_MODEL=fake", "OPENCODE_MODEL=openai/inert"))
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    launches = []
    script = '''
import json, os, pathlib, sys
command = json.loads(sys.argv[1])
mode = sys.argv[2]
root = pathlib.Path.cwd()
tools = pathlib.Path(os.environ["OPENCODE_CONFIG_DIR"]) / "tools"
assert (tools / "devlegate_report.ts").is_file()
assert (tools / "revisions.ts").is_file()
assert not (root / "finished").exists()
session = "ses_exact_inert"
if (root / "dirty-wip").exists():
    assert command[command.index("--session") + 1] == session
    if mode == "missing-session":
        sys.exit(1)  # Native CLI's missing-session refusal emits no JSONL.
    if mode == "wrong-session":
        session = "ses_unexpected"
print(json.dumps({"type":"step_start", "sessionID":session,
                  "part":{"type":"step-start", "id":"part_new"}}), flush=True)
fresh = not (root / "dirty-wip").exists()
refuse_again = (mode == "allowance-known-manual" and not fresh
                and not (root / "retry-refused").exists())
if fresh or refuse_again:
    if fresh:
        assert "--session" not in command
        (root / "dirty-wip").write_bytes(b"preserved WIP\\x00")
    else:
        (root / "retry-refused").write_text("allowance still exhausted")
    data = {"statusCode":503, "isRetryable":True}
    if mode.startswith("allowance-"):
        body = {"type":"usage_limit_reached"}
        if mode.startswith("allowance-known"):
            body["resets_in_seconds"] = 3600
        data = {"statusCode":429, "responseBody":json.dumps({"error":body})}
    print(json.dumps({"type":"error", "sessionID":session,
                      "error":{"name":"APIError", "data":data}}), flush=True)
    sys.exit(1)
assert command[command.index("--session") + 1] == session
config = json.loads(os.environ["OPENCODE_CONFIG_CONTENT"])
assert config["compaction"] == {"prune":False}
assert (root / "dirty-wip").read_bytes() == b"preserved WIP\\x00"
(root / "finished").write_text("one final result")
print(json.dumps({"type":"tool_use", "sessionID":session,
                  "part":{"type":"tool", "tool":"devlegate_report", "state":{
                      "status":"completed", "input":{
                          "outcome":"completed", "summary":"inert continuation",
                          "remaining":[], "questions":[]}}}}), flush=True)
'''

    class Inert(LinuxCgroupContainmentProvider):
        def create(self, launch_id):
            boundary = super().create(launch_id)
            spawn = boundary.spawn

            def inert(command, **kwargs):
                launches.append((launch_id, command,
                                 kwargs["env"]["OPENCODE_CONFIG_DIR"]))
                return spawn(
                    [sys.executable, "-u", "-c", script, json.dumps(command), cut],
                    **kwargs,
                )

            boundary.spawn = inert
            return boundary

    provider = Inert()
    owner = Devlegate(config)
    owner._workers.containment_provider = provider
    moved_workspaces = []
    with monkeypatch.context() as patches:
        record = owner._runtime_store.record_worker_return
        run = owner._workers.run

        def return_cut(*args, **kwargs):
            if cut == "before-return":
                raise OwnerLost()
            record(*args, **kwargs)
            if cut == "after-return":
                raise OwnerLost()

        def unproven(*args, **kwargs):
            return dataclasses.replace(run(*args, **kwargs), worker_group_retired=False)

        def moved_start(*args, **kwargs):
            result = run(*args, **kwargs)
            workspace = args[0]
            moved_workspaces.append(workspace.path)
            git(workspace.path, "commit", "--allow-empty", "-m", "worker moved START")
            # Use the actual binding's independent expected-START proof, rather
            # than a fake returning a mismatched head.
            from devlegate.execution_workspace import ExecutionWorkspaceError

            with pytest.raises(ExecutionWorkspaceError):
                owner._execution_generation_binding().require_local(clean=False)
            return result

        if cut in {"return-force-stop", "return-reset"}:
            from devlegate.resource_binding import ResourceBinding
            from devlegate.ticket_reset import admit as reset_admit

            settle = ResourceBinding.settle_worker

            def cancel_at_retirement(binding, *args, **kwargs):
                worker = binding.worker_attempt()
                assert owner._runtime_store.worker_interruption(
                    worker.execution_id, worker.attempt,
                ) is not None
                if cut == "return-reset":
                    assert reset_admit(owner, "T-1")["accepted"] is True
                else:
                    owner.request_lifecycle("stop", "return-race", force=True)
                return settle(binding, *args, **kwargs)

            patches.setattr(ResourceBinding, "settle_worker", cancel_at_retirement)
        patches.setattr(owner._runtime_store, "record_worker_return", return_cut)
        if cut == "unproven":
            patches.setattr(owner._workers, "run", unproven)
        if cut == "moved-start":
            patches.setattr(owner._workers, "run", moved_start)
        if cut in {"before-return", "after-return"}:
            with pytest.raises(OwnerLost):
                run_test_iteration(owner)
        elif cut == "return-reset":
            assert run_test_iteration(owner) == 0
        elif cut == "return-force-stop":
            with pytest.raises(
                DevlegateError, match="forced lifecycle interruption requires recovery",
            ):
                run_test_iteration(owner)
        else:
            reason = {"unproven": "retirement is unproven",
                      "moved-start": "post-worker execution integrity",
                      "allowance-known": "allowance exhausted",
                      "allowance-known-manual": "allowance exhausted",
                      "allowance-unknown": "restoration unknown"}.get(
                          cut, "transient provider",
                      )
            with pytest.raises(DevlegateError, match=reason):
                run_test_iteration(owner)
    # Integrity failure clears the bound subject; the native row still exists.
    with sqlite3.connect(owner._runtime_store.path) as connection:
        execution = connection.execute(
            "SELECT execution_id FROM worker_attempt",
        ).fetchone()[0]
    first = owner._runtime_store.worker_attempt(execution)
    fact = owner._runtime_store.worker_interruption(first.execution_id, first.attempt)
    if cut == "moved-start":
        assert first.settled and first.returncode == 1 and fact is None
        assert owner._state["phase"] == "idle"
        assert "integrity failure" in owner._state["failed_executions"]["T-1"]["reason"]
        assert (moved_workspaces[0] / "dirty-wip").read_bytes() == b"preserved WIP\x00"
        assert len(launches) == 1
        assert owner._runtime_store.formation(first.execution_id) is None
        return
    if cut in {"return-force-stop", "return-reset"}:
        assert first.settled and fact is not None
        assert len(launches) == 1
        assert owner._runtime_store.formation(first.execution_id) is None
        restored = Devlegate(config)
        assert restored._runtime_store.worker_interruption(
            first.execution_id, first.attempt,
        ) == fact
        assert (Path(restored._state["execution_path"]) / "dirty-wip").read_bytes() == (
            b"preserved WIP\x00"
        )
        if cut == "return-reset":
            assert restored._state["ticket_reset"]["status"] == "stopping-worker"
        else:
            assert restored._state["execution_interruption_kind"] == "operator_abort"
        assert restored._runtime_store.no_start_eligibility(restored._state).reason
        return
    original = owner._resource_intent()
    assert owner._runtime_store.formation(first.execution_id) is None
    restored = Devlegate(config)
    restored._workers.containment_provider = provider
    assert restored._resource_intent() == original
    if cut == "before-return":
        assert fact is None and first.returncode is None and not first.settled
        assert restored._state["phase"] == "agent_running"
        assert restored._runtime_store.no_start_eligibility(
            restored._state,
        ).session_id is None
        assert len(launches) == 1
        return  # The independent process-loss witnesses own subsequent RESUME.
    allowance = cut.startswith("allowance-")
    assert fact.session_id == "ses_exact_inert"
    assert fact.kind == ("allowance-exhausted" if allowance else "transient")
    if cut in {"after-return", "unproven"}:
        assert not first.settled and first.returncode == 1
        if cut == "unproven":
            from devlegate.execution_containment import ContainmentError

            def refuse(*_):
                raise ContainmentError("exact boundary temporarily unobservable")

            with monkeypatch.context() as patches:
                patches.setattr(provider, "retire_empty", refuse)
                with pytest.raises(DevlegateError, match="held pending retirement"):
                    run_test_iteration(restored)
            assert len(launches) == 1
        assert run_test_iteration(restored) == 0
    assert restored._state["phase"] == "agent_pending"
    eligibility = restored._runtime_store.no_start_eligibility(restored._state)
    due = (fact.observed_at + 3600 if cut.startswith("allowance-known") else
           None if cut == "allowance-unknown" else fact.observed_at + 5)
    assert eligibility.due == due
    assert len(launches) == 1
    if cut == "allowance-known-manual":
        # The automatic-known and manual-unknown witnesses miss CLI discovery,
        # decoding, and wakeup before a known deadline. A second terminal 429
        # must consume the grant and hold again, rather than launch in a loop.
        restored.poll_interval = 600
        waits = [threading.Event() for _ in range(3)]
        intervals = []
        stop = threading.Event()
        wait = restored._wait_for_service_event

        def waiting(event, interval):
            intervals.append(interval)
            waits[len(intervals) - 1].set()
            return wait(event, interval)

        with monkeypatch.context() as patches:
            patches.setattr("devlegate.worker_attempt.time.time",
                            lambda: fact.observed_at + 1)
            patches.setattr(restored, "_wait_for_service_event", waiting)
            restored.ensure_hosted_views()
            authority = restored._lock()
            server = UnixIPCServer(restored, restored.ipc_socket_path)
            server.start()
            with ThreadPoolExecutor(max_workers=1) as owners:
                serving = owners.submit(restored.serve, stop, lock_handle=authority)
                try:
                    assert waits[0].wait(15)
                    from devlegate.ipc_client import decode_retry_candidates

                    response = request(
                        server.path, "manual-candidates", "retry-candidates",
                    )
                    # A real terminal makes the ordinary no-argument CLI select
                    # its candidate through production discovery and decoding.
                    master, slave = pty.openpty()
                    try:
                        os.write(master, b"1\n")
                        result = subprocess.run(
                            [sys.executable, "-m", "devlegate", "--env", str(config),
                             "retry"], cwd=repo, stdin=slave, stdout=slave,
                            stderr=subprocess.PIPE, timeout=20,
                            env={**os.environ,
                                 "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
                                 "XDG_CONFIG_HOME": str(repo / ".registry-config")},
                        )
                        os.close(slave)
                        slave = None
                        chunks = []
                        while True:
                            try:
                                chunk = os.read(master, 65536)
                            except OSError as error:
                                if error.errno == errno.EIO:
                                    break
                                raise
                            if not chunk:
                                break
                            chunks.append(chunk)
                        output = b"".join(chunks).decode()
                        assert result.returncode == 0, (output, result.stderr)
                        assert "Retry candidates" in output
                        assert "restoration known" in output
                        assert "retry accepted: T-1" in output
                    finally:
                        if slave is not None:
                            os.close(slave)
                        os.close(master)
                    assert response.ok, response.error
                    candidates = decode_retry_candidates(response.result)
                    assert len(candidates) == 1
                    assert candidates[0]["id"] == "T-1"
                    assert candidates[0]["kind"] == "provider-continuation"
                    assert candidates[0]["expected_execution"] == first.execution_id
                    assert "restoration known" in candidates[0]["reason"]
                    assert waits[1].wait(15)
                    repeated = restored._runtime_store.worker_interruption(
                        first.execution_id,
                    )
                    assert repeated.attempt == first.attempt + 1
                    assert repeated.kind == "allowance-exhausted"
                    assert repeated.observed_at == fact.observed_at + 1
                    held_again = restored._runtime_store.no_start_eligibility(
                        restored._state,
                    )
                    assert held_again.grant is None
                    assert held_again.due == repeated.observed_at + 3600
                    assert len(launches) == 2
                    assert restored._runtime_store.formation(first.execution_id) is None
                    repeated_candidates = request(
                        server.path, "reheld-candidates", "retry-candidates",
                    )
                    assert repeated_candidates.ok, repeated_candidates.error
                    assert decode_retry_candidates(repeated_candidates.result) == (
                        {**candidates[0], "reason": held_again.reason},
                    )
                    result = invoke(repo, "retry", "T-1", config=config)
                    assert result.returncode == 0, result.stderr
                    assert "retry accepted: T-1" in result.stdout
                    assert waits[2].wait(20)
                    assert intervals == [600, 600, 600]
                finally:
                    stop.set()
                    restored.wake()
                    try:
                        serving.result(10)
                    finally:
                        server.stop()
                        authority.close()
        assert len(launches) == 3
    if allowance and cut != "allowance-known-manual":
        # Config/model change and forced lifecycle cannot release the old subject.
        # The transient crash matrix independently owns retirement/RESET/egress.
        config.write_text(config.read_text().replace("openai/inert", "opencode/inert"))
        restored = Devlegate(config)
        restored._workers.containment_provider = provider
        restored.request_lifecycle("restart", "allowance-restart", force=True)
        restored.require_lifecycle_retirement()
        restored = Devlegate(config)
        restored._workers.containment_provider = provider
        assert restored._runtime_store.worker_interruption(first.execution_id) == fact
        assert restored._runtime_store.no_start_eligibility(restored._state).due == due
        with pytest.raises(DevlegateError, match="allowance exhausted"):
            run_test_iteration(restored)
        before = restored._runtime_store.observe()
        view = restored._continuation_view(restored._state)
        assert view["kind"] == "allowance-exhausted"
        assert view["restoration"] == ("known" if due else "unknown")
        text = _render_hosted_status_text(ReadOnlyView(
            None, "ready", continuation=view,
        ))
        assert f"restoration {view['restoration']}" in text
        assert view["reason"] in " ".join(text.split())
        assert restored._runtime_store.observe() == before and len(launches) == 1
        if due is None:
            with monkeypatch.context() as patches:
                patches.setattr("devlegate.worker_attempt.time.time",
                                lambda: fact.observed_at + 100000)
                with pytest.raises(DevlegateError, match="restoration unknown"):
                    run_test_iteration(restored)
            restored.request_lifecycle("stop", "allowance-stop", force=True)
            restored.require_lifecycle_retirement()
            restored = Devlegate(config)
            restored._workers.containment_provider = provider
            assert "explicit retry" in restored._runtime_store.no_start_eligibility(
                restored._state,
            ).reason
            assert restored._runtime_store.worker_interruption(
                first.execution_id,
            ) == fact
            admit(restored, "unknown-restoration-once")
        else:
            intervals = []
            restored.poll_interval = 600
            with monkeypatch.context() as patches:
                patches.setattr("devlegate.worker_attempt.time.time",
                                lambda: fact.observed_at)
                patches.setattr(
                    restored, "_wait_for_service_event",
                    lambda event, interval: intervals.append(interval) or True,
                )
                assert restored.serve(stop_event=threading.Event()) == 0
            assert intervals == [600] and len(launches) == 1
    if cut == "wait":
        # Budget/store witnesses miss the real owner's interruptible wait bound.
        # Stop at that boundary, without sleeping or letting a second worker run.
        intervals = []
        restored.poll_interval = 600
        with monkeypatch.context() as patches:
            patches.setattr("devlegate.worker_attempt.time.time",
                            lambda: fact.observed_at)
            patches.setattr(restored, "_wait_for_service_event",
                            lambda event, interval: intervals.append(interval) or True)
            assert restored.serve(stop_event=threading.Event()) == 0
        assert intervals == [5]
        assert len(launches) == 1
        assert restored._state["execution_id"] == first.execution_id
        assert restored._runtime_store.formation(first.execution_id) is None
        return
    if cut == "reset":
        from devlegate.ticket_reset import admit as reset_admit
        from devlegate.ticket_reset import advance as reset_advance

        with restored._lock():
            assert reset_admit(restored, "T-1")["accepted"] is True
            reset_advance(restored)
        assert restored._state["ticket_reset"]["status"] == "queued"
        assert restored._state.get("execution_id") != first.execution_id
        assert restored._runtime_store.worker_interruption(
            first.execution_id, first.attempt,
        ) == fact
        assert len(launches) == 1
        assert restored._runtime_store.no_start_eligibility(
            restored._state,
        ).session_id is None
        return
    if cut in {"amended", "abandonment"}:
        publisher = control_publisher(tmp_path)
        git(publisher, "pull", "--ff-only", "origin", "devlegate/control")
        if cut == "amended":
            ticket = publisher / restored.todo_path / "T-1.md"
            ticket.write_text(ticket.read_text() + "\nAmended assignment\n")
        else:
            from test_abandonment import request as abandonment_request

            abandonment_request(publisher, target="T-1", start_head=first.start)
        git(publisher, "add", ".")
        git(publisher, "commit", "-m", "Change held assignment eligibility")
        git(publisher, "push", "origin", "devlegate/control")
        with pytest.raises(
            DevlegateError, match="amend|specification|changed|abandonment",
        ):
            run_test_iteration(restored)
        assert restored._state["execution_id"] == first.execution_id
        assert len(launches) == 1
        workspace = restored._execution_generation_binding().require_local(clean=False)
        assert (workspace.path / "dirty-wip").read_bytes() == b"preserved WIP\x00"
        # The hosted loop publishes early workflow refusals at its loop tail.
        with monkeypatch.context() as patches:
            # The future-deadline witness misses an expired deadline blocked by
            # independent workflow authority. It must use the ordinary interval.
            intervals = []
            restored.poll_interval = 600
            patches.setattr("devlegate.worker_attempt.time.time",
                            lambda: fact.observed_at + 6)
            patches.setattr(restored, "_wait_for_service_event",
                            lambda event, interval: intervals.append(interval) or True)
            assert restored.serve(stop_event=threading.Event()) == 0
            assert intervals == [600]
        status = restored.published_status_payload()
        assert status["continuation"] is not None
        blocker = status["owner_progress"]["blocked_reason"]
        assert blocker and ("abandonment" in blocker if cut == "abandonment"
                            else "ticket eligibility" in blocker)
        if cut == "abandonment":
            assert "resolve the request" in blocker and "WIP is preserved" in blocker
        text = _render_hosted_status_text(ReadOnlyView(
            None, "ready", owner_progress=status["owner_progress"],
            committed_workflow=status, observed_execution=status["execution"],
            owner_plan=status["plan"], continuation=status["continuation"],
        ))
        assert blocker in " ".join(text.split()) and "Provider continuation:" in text
        assert len(launches) == 1
        return
    if cut in {"force-stop", "force-restart"}:
        action = cut.removeprefix("force-")
        restored.request_lifecycle(action, "held-lifecycle", force=True)
        restored.require_lifecycle_retirement()
        restored = Devlegate(config)
        restored._workers.containment_provider = provider
        held_again = restored._runtime_store.no_start_eligibility(restored._state)
        assert restored._state.get("execution_interruption_kind") is None
        if cut == "force-stop":
            assert "explicit retry" in held_again.reason
            admit(restored, "after-manual-stop")
        else:
            assert held_again.due == eligibility.due
    if cut == "ipc":
        queued = threading.Event()
        with monkeypatch.context() as patches:
            patches.setattr("devlegate.worker_attempt.time.time",
                            lambda: fact.observed_at)
            with pytest.raises(DevlegateError, match="transient provider"):
                run_test_iteration(restored)
            patches.setattr(restored, "wake", queued.set)
            restored.ensure_hosted_views()
            server = UnixIPCServer(restored, restored.ipc_socket_path)
            server.start()
            try:
                status = request(restored.ipc_socket_path, "status", "status").result
                assert status["continuation"]["due_at_unix"] == eligibility.due
                text = _render_hosted_status_text(ReadOnlyView(
                    None, "ready", owner_progress=status["owner_progress"],
                    committed_workflow=status, observed_execution=status["execution"],
                    owner_plan=status["plan"], continuation=status["continuation"],
                ))
                assert "Provider continuation: held" in text
                assert f"{eligibility.due:.3f}" in text
                with ThreadPoolExecutor(max_workers=1) as clients:
                    pending = clients.submit(
                        request, restored.ipc_socket_path, "exact-retry", "retry",
                        {"ticket_id": "T-1"},
                    )
                    assert queued.wait(5)
                    command, scheduler = restored._claim_owner_work(True)
                    assert command is not None and not scheduler
                    with restored._lock():
                        restored._admit_operator_command(command)
                    assert pending.result(5).result["accepted"] is True
                    restored._release_operator_command()
                assert len(launches) == 1  # Receipt alone cannot spawn.
            finally:
                server.stop()
                restored.end_hosted_owner()
    # Advance only the scheduling clock, leaving real process clocks unchanged.
    with monkeypatch.context() as patches:
        patches.setattr("devlegate.worker_attempt.time.time",
                        lambda: (due + 1 if due is not None else fact.observed_at + 6))
        if cut == "after-admission":
            commit = SQLiteRuntimeStore._commit

            def admitted(store, connection):
                row = connection.execute(
                    "SELECT state FROM worker_attempt WHERE attempt = 2",
                ).fetchone()
                commit(store, connection)
                if row == ("admitted",):
                    raise OwnerLost()

            patches.setattr(SQLiteRuntimeStore, "_commit", admitted)
            with pytest.raises(OwnerLost):
                run_test_iteration(restored)
        elif cut != "allowance-known-manual":
            assert run_test_iteration(restored) == (
                1 if cut in {"missing-session", "wrong-session"} else 0
            )
    second = restored._runtime_store.worker_attempt(first.execution_id)
    assert second.execution_id == first.execution_id
    assert second.generation == first.generation and second.start == first.start
    assert second.attempt == first.attempt + (
        2 if cut == "allowance-known-manual" else 1
    )
    assert second.launch_id != first.launch_id
    assert second.containment_id != first.containment_id
    if cut == "after-admission":
        reopened = Devlegate(config)
        reopened._workers.containment_provider = provider
        with pytest.raises(DevlegateError, match="unknown"):
            run_test_iteration(reopened)
        assert len(launches) == 1
        assert reopened._runtime_store.formation(first.execution_id) is None
        return
    assert len(launches) == (3 if cut == "allowance-known-manual" else 2)
    assert len({launch[2] for launch in launches}) == len(launches)
    if cut in {"missing-session", "wrong-session"}:
        # A decoder refusal alone misses the owner's failed-checkpoint exit:
        # retain WIP and ordinary retry, without inventing a fresh conversation.
        assert restored._runtime_store.worker_interruption(
            second.execution_id, second.attempt,
        ) is None
        assert restored._state["phase"] == "idle"
        binding = owner._execution_generation_binding()
        workspace = binding.require_local(clean=False)
        assert (workspace.path / "dirty-wip").read_bytes() == b"preserved WIP\x00"
        failures = restored._state["failed_executions"]
        assert any(row["execution_id"] == first.execution_id
                   for row in failures.values())
        assert any(ticket == "T-1" for ticket, _, _ in restored._retry_candidates())
    with sqlite3.connect(restored._runtime_store.path) as connection:
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (1,)
        assert connection.execute(
            "SELECT count(*) FROM checkpoint_formation",
        ).fetchone() == (1,)
        assert connection.execute(
            "SELECT count(*) FROM report_publication",
        ).fetchone() == (1,)
