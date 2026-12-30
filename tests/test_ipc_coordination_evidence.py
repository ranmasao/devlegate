# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Disposable D004 evidence; no provider or installed service is contacted."""

import sys
import threading

import pytest
from _ipc_support import (
    DevlegateError,
    ServiceEngine,
    UnixIPCServer,
    WorkerRunResult,
    cli,
    make_engine,
    request,
    run_test_iteration,
)

import devlegate.runtime as runtime


@pytest.mark.parametrize("interactive", [False, True])
@pytest.mark.parametrize("expires", [False, True])
def test_listed_failed_retry_during_ordinary_iteration(
    tmp_path, monkeypatch, short_state_dir, capsys, interactive, expires,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    attempts = tmp_path / "inert-attempts"
    worker = tmp_path / "inert-worker.py"
    worker.write_text(
        "#!/usr/bin/env python3\nimport os, pathlib\n"
        f"with pathlib.Path({str(attempts)!r}).open('a') as log:\n"
        "    log.write(str(os.getpid()) + '\\n')\n"
        "raise SystemExit(1)\n"
    )
    worker.chmod(0o755)
    engine.env_file.write_text(engine.env_file.read_text().replace(
        "OPENCODE_BIN=true", f"OPENCODE_BIN={worker}",
    ))
    engine = ServiceEngine(engine.env_file)
    assert run_test_iteration(engine) == 1
    assert run_test_iteration(engine) == 0
    assert engine.retry_candidates_view()[0]["id"] == "T-1"
    selected_execution = engine._state["execution_id"]
    first_attempt = engine._runtime_store.worker_attempt(selected_execution)
    if expires:
        monkeypatch.setattr(runtime, "OPERATOR_ADMISSION_TIMEOUT", .1)
    engine.ensure_hosted_views()
    engine.poll_interval = 60
    held, release, dispatched, queued = (threading.Event() for _ in range(4))
    stop = threading.Event()
    calls = []
    original_iteration = engine.run_iteration
    original_retry = engine._retry_owned

    def iteration(intent=None):
        if intent is None:
            held.set()
            assert release.wait(5)
            return 0
        return original_iteration(intent)

    def retry(ticket_id, _stop=None):
        calls.append(ticket_id)
        result = original_retry(ticket_id, _stop)
        dispatched.set()
        return result

    monkeypatch.setattr(engine, "run_iteration", iteration)
    monkeypatch.setattr(engine, "_retry_owned", retry)
    monkeypatch.setattr(cli, "_interactive_terminal", lambda: interactive)
    monkeypatch.setattr("builtins.input", lambda _: "1")
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "--env", str(engine.env_file), "retry",
        *([] if interactive else ["T-1"]),
    ])
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    owner = threading.Thread(
        target=engine.serve, args=(stop,), kwargs={"lock_handle": authority},
    )
    owner.start()
    try:
        assert held.wait(3)
        candidates = request(engine.ipc_socket_path, "listed", "retry-candidates")
        assert candidates.ok and candidates.result["candidates"][0]["id"] == "T-1"
        before = dict(engine._state.get("mutable_receipts", {}))
        wake = engine.wake

        def admission_wake():
            queued.set()
            wake()

        monkeypatch.setattr(engine, "wake", admission_wake)

        if expires:
            assert cli.main() == 1
            refused = capsys.readouterr()
            assert "before claim" in refused.err
            assert engine._state.get("mutable_receipts", {}) == before
            assert calls == []
            assert len(attempts.read_text().splitlines()) == 1
            assert not engine._operator_command_pending()
            release.set()
            return

        def release_owner():
            assert queued.wait(3)
            assert engine._state.get("mutable_receipts", {}) == before
            assert calls == []
            assert engine._operator_command_pending()
            release.set()

        releaser = threading.Thread(target=release_owner)
        releaser.start()
        assert cli.main() == 0
        releaser.join(3)
        assert not releaser.is_alive()
        accepted = capsys.readouterr()
        assert "retry accepted: T-1" in accepted.out
        assert dispatched.wait(10)
        assert calls == ["T-1"]
        assert len(attempts.read_text().splitlines()) == 2
        execution = engine._state["execution_id"]
        assert execution != selected_execution
        native = engine._runtime_store.worker_attempt(execution)
        assert native.attempt == 1
        assert native.launch_id != first_attempt.launch_id
        receipts = engine._state.get("mutable_receipts", {})
        assert len(receipts) == len(before) + 1
        [rid] = receipts.keys() - before.keys()
        assert receipts[rid]["method"] == "retry"
        assert receipts[rid]["accepted"] is True
        assert receipts[rid]["execution_id"] == selected_execution
    finally:
        release.set()
        stop.set()
        engine.wake()
        owner.join(5)
        server.stop()
        authority.close()
        assert not owner.is_alive()


def test_stale_selected_retry_refuses_newer_failure_over_real_ipc(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    attempts = []

    def worker(*a, **kw):
        attempts.append(kw["execution_id"])
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    assert run_test_iteration(engine) == 0
    expected = engine._retry_binding("T-1")
    assert engine.retry("T-1") == 1
    assert run_test_iteration(engine) == 0
    observed = engine._retry_binding("T-1")
    assert observed["expected_execution"] != expected["expected_execution"]
    queued = threading.Event()
    monkeypatch.setattr(engine, "wake", queued.set)
    responses = []
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    client = threading.Thread(target=lambda: responses.append(request(
        engine.ipc_socket_path, "stale-selection", "retry",
        {"ticket_id": "T-1", **expected},
    )))
    client.start()
    try:
        assert queued.wait(2)
        command, scheduler = engine._claim_owner_work(True)
        assert command is not None and not scheduler
        with pytest.raises(DevlegateError, match="retry binding changed"):
            engine._admit_operator_command(command)
        engine._release_operator_command()
        client.join(3)
        assert not client.is_alive()
        assert responses[0].error["code"] == "domain_conflict"
        message = responses[0].error["message"]
        assert expected["expected_execution"] in message
        assert observed["expected_execution"] in message
        assert engine._mutable_receipt("stale-selection") is None
        assert len(attempts) == 2
    finally:
        engine._reject_pending_operator_command_on_shutdown()
        client.join(7)
        server.stop()


def test_failed_candidate_never_borrows_a_new_pending_execution_binding(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(engine._workers, "run",
                        lambda *a, **kw: WorkerRunResult(1, None, None, None))
    assert run_test_iteration(engine) == 1
    assert run_test_iteration(engine) == 0
    failed = engine._state["failed_executions"]["T-1"]["execution_id"]

    class OwnerCut(BaseException):
        pass

    def before_launch(*a, **kw):
        raise OwnerCut()

    # Stop at the actual native pending-admission / launch-preparation cut.
    # Failure metadata still describes the prior failed execution, not this row.
    monkeypatch.setattr(runtime, "write_worker_prompt_artifact", before_launch)
    with pytest.raises(OwnerCut):
        engine.retry("T-1")
    pending = engine._state["execution_id"]
    assert pending != failed
    assert engine._runtime_store.worker_attempt(pending) is None
    reopened = ServiceEngine(engine.env_file)
    assert reopened._state["failed_executions"]["T-1"]["execution_id"] == failed
    with pytest.raises(OwnerCut):
        run_test_iteration(reopened)
    candidates = reopened.published_retry_candidates_view()
    assert all(candidate["expected_execution"] == failed for candidate in candidates
               if candidate["kind"] == "failed")
    assert reopened._failed_retry_binding("T-1")["expected_execution"] == failed


def test_ordinary_retry_receipt_before_dispatch_is_not_reopen_permission(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(
        engine._workers, "run", lambda *a, **kw: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    assert run_test_iteration(engine) == 0
    queued = threading.Event()
    monkeypatch.setattr(engine, "wake", queued.set)
    results = []
    client = threading.Thread(target=lambda: results.append(
        engine.submit_retry("T-1", request_id="before-dispatch"),
    ))
    client.start()
    try:
        assert queued.wait(2)
        command, scheduler = engine._claim_owner_work(True)
        assert command is not None and not scheduler
        engine._admit_operator_command(command)
    finally:
        client.join(3)
        engine._release_operator_command()
    assert not client.is_alive()
    assert results == [{"accepted": True, "ticket_id": "T-1"}]
    receipt = engine._mutable_receipt("before-dispatch")
    assert "no_start_dispatch" not in receipt
    # Physical SQLite reopen at the receipt/dispatch cut, without redispatch.
    expected = engine._retry_binding("T-1")
    reopened = ServiceEngine(engine.env_file)
    assert reopened.submit_retry(
        "T-1", request_id="before-dispatch", expected=expected,
    ) == results[0]
    assert reopened._mutable_receipt("before-dispatch") == receipt
    assert not reopened._operator_command_pending()
    assert reopened._state["execution_id"] == engine._state["execution_id"]
