# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Retained-execution retry authority at real owner/IPC/SQLite boundaries."""

import dataclasses
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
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


@pytest.mark.parametrize("barrier", ["exhausted", "cancelled", "workspace"])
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
    if barrier == "cancelled":
        with owner._lock():
            owner._save_state(
                "agent_pending", execution_interruption_kind="operator_abort",
            )
    if barrier == "workspace":
        workspace = owner._execution_generation_binding().manager.path
        git(workspace, "add", "operator-wip")
        git(workspace, "-c", "user.name=Fixture", "-c", "user.email=f@example.com",
            "commit", "-m", "Preserved operator work")
    for _ in range(2):
        reason = {"exhausted": "two proved launch rejections",
                  "cancelled": "cancelled", "workspace": "workspace"}[barrier]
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
    "before-ack", "receipt", "before-insert", "after-insert", "after-commit",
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
    if cut not in {"before-ack", "receipt"}:
        commit = SQLiteRuntimeStore._commit
        from devlegate import worker_attempt

        original_admit = worker_attempt.admit_attempt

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

        def cut_admit(connection, admission):
            if cut == "before-insert":
                raise OwnerLost()
            return original_admit(connection, admission)

        # runtime_store imports the native function; cut its actual production call.
        monkeypatch.setattr("devlegate.runtime_store.admit_attempt", cut_admit)
        monkeypatch.setattr(SQLiteRuntimeStore, "_commit", cut_commit)
        with pytest.raises(OwnerLost):
            run_test_iteration(owner)
        monkeypatch.setattr("devlegate.runtime_store.admit_attempt", original_admit)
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


@pytest.mark.parametrize("mode", ["first", "automatic", "manual"])
@pytest.mark.parametrize("cut", [
    "gate-drain", "before-insert", "before-commit", "after-commit",
    "insert-drain", "stage-drain", "stage-error",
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
        if cut == "before-insert":
            raise OwnerLost()
        original_admit(connection, worker)
        observe_old()
        if cut == "insert-drain":
            owner.request_lifecycle("stop", "insert-drain")

    def commit(store, connection):
        row = connection.execute(
            "SELECT state FROM worker_attempt WHERE execution_id = ? "
            "ORDER BY attempt DESC LIMIT 1", (owner._state.get("execution_id"),),
        ).fetchone()
        if row == ("admitted",) and cut in {"before-commit", "after-commit"}:
            if cut == "after-commit":
                original_commit(store, connection)
            raise OwnerLost()
        original_commit(store, connection)

    def save(phase, **fields):
        if fields.get("execution_stage") == "worker-launch":
            observe_old()
            if cut == "stage-error":
                raise OSError("stage publication failed")
        original_save(phase, **fields)
        if fields.get("execution_stage") == "worker-launch" and cut == "stage-drain":
            owner.request_lifecycle("stop", "stage-drain")

    with monkeypatch.context() as patches:
        patches.setattr(runtime, "write_worker_prompt_artifact", artifact)
        patches.setattr("devlegate.runtime_store.admit_attempt", admission)
        patches.setattr(SQLiteRuntimeStore, "_commit", commit)
        patches.setattr(owner, "_save_state", save)
        if cut in {"before-insert", "before-commit", "after-commit"}:
            with pytest.raises(OwnerLost):
                run_test_iteration(owner)
        elif cut == "stage-error":
            with pytest.raises(OSError, match="stage publication failed"):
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
    unknown = cut == "after-commit"
    closed = cut in {"insert-drain", "stage-drain"}
    if unknown:
        assert latest.state == WorkerAttemptState.ADMITTED
        assert restored._state["phase"] == "agent_running"
        with pytest.raises(DevlegateError, match="unknown"):
            run_test_iteration(restored)
    else:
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
