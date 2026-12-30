# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Fresh RESET versus lifecycle at real owner/IPC/native SQLite cuts."""

import copy
import sys
import threading

import pytest
from _control_support import Devlegate, control_fixture, git, invoke
from runtime_helpers import run_test_iteration
from test_clean_preview import owner as owner  # noqa: F401
from test_workspace_prune import done as done  # noqa: F401

from devlegate.daemon import ShutdownIntent
from devlegate.execution_workspace import ExecutionWorkspaceManager
from devlegate.ipc_client import IPCClientError, request
from devlegate.ipc_server import UnixIPCServer
from devlegate.ticket_reset import admit, advance
from devlegate.worker_egress import WorkerClaim, WorkerRunResult
from devlegate.worker_supervisor import _run_opencode


@pytest.mark.parametrize("action", ["stop", "restart"])
@pytest.mark.parametrize("worker_poll", [False, True])
def test_force_closes_reset_during_pre_native_observation(
    tmp_path, monkeypatch, action, worker_poll,
):
    import devlegate.ticket_reset as reset

    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    engine = Devlegate(config)
    live, observed, release = (threading.Event() for _ in range(3))
    outcomes, errors = {}, []

    def worker(workspace, prompt, **kwargs):
        if not worker_poll:
            (workspace.path / "implementation.txt").write_text("implementation\n")
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "implemented", (), ()), None,
            )

        def identity(value):
            kwargs["identity_handler"](value)
            live.set()

        result = _run_opencode(
            [sys.executable, "-c", "import time; time.sleep(60)"], prompt,
            execution_id=kwargs["execution_id"], worker_identity_handler=identity,
            interruption_handler=kwargs["interruption_handler"],
            owner_poll=kwargs["owner_poll"], stop_request=kwargs["stop_request"],
            containment=engine._workers.containment_provider.create(kwargs["launch_id"]),
        )
        return WorkerRunResult(
            result.process_returncode, result.transport_error, None, None,
            result.interruption_kind, result.worker_group_retired, True,
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    if not worker_poll:
        assert run_test_iteration(engine) == 0
    lineage = reset._prove_lineage

    def observation(*args):
        lineage(*args)
        observed.set()
        assert release.wait(10)

    monkeypatch.setattr(reset, "_prove_lineage", observation)

    def owner():
        try:
            if worker_poll:
                outcomes["owner"] = run_test_iteration(engine, ShutdownIntent())
            else:
                with engine._lock():
                    engine.begin_hosted_owner()
                    try:
                        assert engine._service_wake.wait(5)
                        command = engine._take_operator_command()
                        assert command is not None
                        try:
                            engine._admit_operator_command(command)
                        except Exception:
                            assert command.admission_error is not None
                        finally:
                            engine._release_operator_command()
                    finally:
                        engine.end_hosted_owner()
        except BaseException as error:
            errors.append(error)

    server = UnixIPCServer(engine, engine.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: engine.request_lifecycle(intent, rid, force=force)
    ))
    server.start()

    def client():
        try:
            outcomes["reset"] = request(
                engine.ipc_socket_path, "reset", {"ticket_id": "T-1"},
                mutable=True, request_id="fresh-reset",
            )
        except IPCClientError as error:
            outcomes["reset"] = error

    thread = threading.Thread(target=owner)
    client_thread = threading.Thread(target=client)
    try:
        if worker_poll:
            thread.start()
            assert live.wait(10)
        else:
            engine._service_wake.clear()
        client_thread.start()
        if not worker_poll:
            thread.start()
        assert observed.wait(10)
        progress = engine.inspect_request("fresh-reset")["live_progress"]
        assert progress["state"] == "claimed"
        before, _revision = engine._runtime_store.observe()
        assert before.get("ticket_reset") is None
        path = engine.recovery_workspace_manager("T-1").path
        assert path.exists()
        forced = request(engine.ipc_socket_path, action, {"force": True},
                         mutable=True, request_id="force-wins")
        assert forced["request_id"] == "force-wins"
        assert forced["intent"] == action and forced["force"] is True
        assert engine._operator_admission_closed()
        assert not engine._state_write_uncertain
        release.set()
        client_thread.join(10)
        thread.join(15)
        assert not client_thread.is_alive() and not thread.is_alive()
        assert not errors
        assert outcomes["reset"].code == "draining"
        state, _revision = engine._runtime_store.observe()
        assert state.get("ticket_reset") is None
        assert path.exists()  # No RESET disposal escaped the fresh gate.
        assert engine._mutable_receipt("fresh-reset") is None
        engine.require_lifecycle_retirement()
        if worker_poll:
            manual_hold = state.get("manual_retry_required") is not None
            assert manual_hold == (action == "stop")
        restored = Devlegate(config)
        assert restored._state.get("ticket_reset") is None
    finally:
        release.set()
        if thread.ident is not None:
            thread.join(15)
        if client_thread.ident is not None:
            client_thread.join(10)
        server.stop()


@pytest.mark.parametrize("action", ["stop", "restart"])
def test_committed_reset_survives_force_and_physical_reopen(
    owner, monkeypatch, action,
):
    admitted, release = threading.Event(), threading.Event()
    original = owner._save_state
    old_path = owner._execution_generation_binding().manager.path
    errors = []

    def save(phase, **fields):
        original(phase, **fields)
        if fields.get("ticket_reset", {}).get("status") == "stopping-worker":
            admitted.set()
            assert release.wait(10)

    monkeypatch.setattr(owner, "_save_state", save)

    def native_admission():
        try:
            admit(owner, "T-1")
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=native_admission)
    force_result = []
    server = UnixIPCServer(owner, owner.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: owner.request_lifecycle(intent, rid, force=force)
    ))
    server.start()

    def force():
        try:
            force_result.append(request(owner.ipc_socket_path, action, {"force": True},
                                        mutable=True, request_id="after-native"))
        except BaseException as error:
            errors.append(error)

    forced = threading.Thread(target=force)
    try:
        thread.start()
        assert admitted.wait(10)
        committed = copy.deepcopy(owner._runtime_store.observe()[0]["ticket_reset"])
        forced.start()
        with owner._lifecycle_ingress:
            assert owner._lifecycle_ingress.wait_for(
                lambda: owner._lifecycle_intent == action, timeout=5,
            )
        assert not force_result  # Existing atomic settlement still owns the gate.
        release.set()
        thread.join(10)
        forced.join(10)
        assert not thread.is_alive() and not forced.is_alive()
        assert not errors
        assert force_result[0]["force"] is True
        assert owner._state["ticket_reset"] == committed
        restored = Devlegate(owner.env_file)
        assert admit(restored, "T-1")["operation_id"] == committed["operation_id"]
        advance(restored)
        assert restored._state["ticket_reset"]["status"] == "queued"
        settled = restored._state["ticket_reset"]
        assert settled["operation_id"] == committed["operation_id"]
        again = Devlegate(owner.env_file)
        assert admit(again, "T-1")["operation_id"] == committed["operation_id"]
        assert not old_path.exists()
        owner.require_lifecycle_retirement()
    finally:
        release.set()
        thread.join(10)
        if forced.ident is not None:
            forced.join(10)
        server.stop()


@pytest.mark.parametrize("action", ["stop", "restart"])
def test_reset_reopening_preparation_rechecks_after_retirement_validation(
    done, monkeypatch, action,
):
    engine = done
    control = engine.control_worktree
    (control / "kanban/done/T-1.md").rename(control / "kanban/todo/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "reopen integrated ticket")
    git(control, "push", "origin", engine.control_branch)
    head, _ = engine._sync_control()
    reopening = engine._ticket_reopening(head, "T-1")
    binding = engine._execution_generation_binding()
    path = binding.manager.path
    before = binding.custody()
    observed, release = threading.Event(), threading.Event()
    original = ExecutionWorkspaceManager._retire
    errors, forced_result = [], []

    def retirement(manager, *args, **kwargs):
        observed.set()
        assert release.wait(10)
        return original(manager, *args, **kwargs)

    monkeypatch.setattr(ExecutionWorkspaceManager, "_retire", retirement)

    def prepare():
        try:
            engine._prepare_reopened_ticket(
                "T-1", head, reopening, reset_admission=True,
            )
        except Exception as error:
            errors.append(error)

    server = UnixIPCServer(engine, engine.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: engine.request_lifecycle(intent, rid, force=force)
    ))
    server.start()

    def force():
        forced_result.append(request(engine.ipc_socket_path, action, {"force": True},
                                     mutable=True, request_id="reopening-force"))

    thread, forced = threading.Thread(target=prepare), threading.Thread(target=force)
    try:
        thread.start()
        assert observed.wait(10)
        forced.start()
        with engine._lifecycle_ingress:
            assert engine._lifecycle_ingress.wait_for(
                lambda: engine._lifecycle_intent == action, timeout=5,
            )
        release.set()
        thread.join(10)
        forced.join(10)
        assert not thread.is_alive() and not forced.is_alive()
        assert len(errors) == 1 and errors[0].code == "draining"
        assert forced_result[0]["request_id"] == "reopening-force"
        assert forced_result[0]["force"] is True
        assert path.exists() and binding.custody() == before
        assert engine._runtime_store.observe()[0].get("ticket_reset") is None
        engine.require_lifecycle_retirement()
    finally:
        release.set()
        thread.join(10)
        if forced.ident is not None:
            forced.join(10)
        server.stop()
