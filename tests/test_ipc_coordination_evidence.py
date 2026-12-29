# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Disposable D004 evidence; no provider or installed service is contacted."""

import sys
import threading
import time

from _ipc_support import (
    ServiceEngine,
    UnixIPCServer,
    WorkerRunResult,
    cli,
    make_engine,
    request,
    run_test_iteration,
)


def test_listed_failed_retry_during_ordinary_iteration(
    tmp_path, monkeypatch, short_state_dir, capsys,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(
        engine._workers, "run", lambda *a, **kw: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    assert run_test_iteration(engine) == 0
    assert engine.retry_candidates_view()[0]["id"] == "T-1"
    engine.ensure_hosted_views()
    engine.poll_interval = 60
    held, release, dispatched = (threading.Event() for _ in range(3))
    stop = threading.Event()
    calls = []

    def iteration():
        held.set()
        assert release.wait(5)
        return 0

    def retry(ticket_id, _stop=None):
        calls.append(ticket_id)
        dispatched.set()
        return 0

    monkeypatch.setattr(engine, "run_iteration", iteration)
    monkeypatch.setattr(engine, "_retry_owned", retry)
    monkeypatch.setattr(cli, "_interactive_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "1")
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "--env", str(engine.env_file), "retry",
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
        started = time.monotonic()
        # TODO: replace this defect expectation with waiting/single admission once
        # the bounded common owner-admission queue replaces scheduler refusal.
        assert cli.main() == 1
        refused = capsys.readouterr()
        assert "service busy; mutable request was not admitted" in refused.err
        refusal_seconds = time.monotonic() - started
        assert engine._state.get("mutable_receipts", {}) == before
        assert calls == []
        assert not engine._operator_command_pending()
        release.set()
        deadline = time.monotonic() + 3
        while engine._scheduler_active and time.monotonic() < deadline:
            time.sleep(.01)
        assert not engine._scheduler_active
        assert cli.main() == 0
        accepted = capsys.readouterr()
        assert "retry accepted: T-1" in accepted.out
        assert dispatched.wait(3)
        assert calls == ["T-1"]
        receipts = engine._state.get("mutable_receipts", {})
        assert len(receipts) == len(before) + 1
        [rid] = receipts.keys() - before.keys()
        assert receipts[rid]["method"] == "retry"
        assert receipts[rid]["accepted"] is True
        print(f"listed retry scheduler refusal: {refusal_seconds:.3f}s; "
              "0 first admissions, 1 subsequent admission/dispatch")
    finally:
        release.set()
        stop.set()
        engine.wake()
        owner.join(5)
        server.stop()
        authority.close()
    assert not owner.is_alive()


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
    reopened = ServiceEngine(engine.env_file)
    assert reopened.submit_retry("T-1", request_id="before-dispatch") == results[0]
    assert reopened._mutable_receipt("before-dispatch") == receipt
    assert not reopened._operator_command_pending()
    assert reopened._state["execution_id"] == engine._state["execution_id"]
