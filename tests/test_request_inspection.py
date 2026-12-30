# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Selected request evidence over real IPC and physical SQLite reopen."""

import json
import shlex
import sys
import threading
from types import SimpleNamespace

import pytest
from _ipc_support import (
    ServiceEngine,
    UnixIPCServer,
    WorkerRunResult,
    cli,
    ipc_server,
    make_engine,
    request,
    run_test_iteration,
)

from devlegate._vendor import nanoyaml
from devlegate.ipc_protocol import parse_response
from devlegate.runtime import OperatorCommand, _retry_request_fingerprint


def test_recovery_invocation_preserves_nondefault_env_and_machine_result(
    tmp_path, monkeypatch, capsys,
):
    config = tmp_path / "selected configuration.env"
    expected = {"accepted": True, "ticket_id": "T-1"}
    monkeypatch.setattr(cli, "request", lambda *a, **kw: expected)
    assert cli._mutation_request(
        tmp_path / "unused.sock", "retry", {"ticket_id": "T-1"},
        request_id="recover-selected", env_file=config,
    ) == expected
    output = capsys.readouterr()
    assert not output.out
    invocation = output.err.split("; inspect: ", 1)[1].strip()
    assert shlex.split(invocation) == [
        "devlegate", "--env", str(config), "inspect", "service",
        "--request-id", "recover-selected",
    ]


def retained_receipt(owner):
    command = OperatorCommand(
        "lost-ack", "retry", _retry_request_fingerprint("T-1"), "T-1",
    )
    # Freeze the existing ordinary receipt-before-dispatch cut. This receipt is
    # deliberately not a no-start grant and the test never dispatches it.
    owner._record_operator_admission(command)


def test_lookup_during_owner_lock_and_across_reopen(
    tmp_path, monkeypatch, short_state_dir, capsys,
):
    owner, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    retained_receipt(owner)
    before = owner._runtime_store.observe()
    held, release = threading.Event(), threading.Event()

    def hold():
        with owner._operator_command_lock:
            held.set()
            assert release.wait(5)

    holder = threading.Thread(target=hold)
    holder.start()
    server = UnixIPCServer(owner, owner.ipc_socket_path)
    server.start()
    try:
        assert held.wait(2)
        response = request(owner.ipc_socket_path, "lookup", "inspect", {
            "object_type": "service", "request_id": "lost-ack",
        })
        assert response.ok
        result = response.result
        assert result["receipt"]["certainty"] == "committed_admission"
        assert result["receipt"]["ticket_id"] == "T-1"
        assert result["live_progress"] == {"state": "unavailable"}
        assert result["instance_id"]
        assert not result["samples_atomic"]
        assert not result["mutation_authorized"]
        assert "fingerprint" not in result["receipt"]
    finally:
        release.set()
        holder.join(3)
        server.stop()
    reopened = ServiceEngine(owner.env_file)
    assert reopened.inspect_request("lost-ack")["receipt"] == result["receipt"]
    assert not reopened._operator_command_pending()
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "--env", str(owner.env_file), "inspect", "service",
        "--request-id", "lost-ack", "--json",
    ])
    assert cli.main() == 0
    displayed = json.loads(capsys.readouterr().out)
    assert displayed["receipt"] == result["receipt"]
    assert displayed["live_progress"] == {"state": "unavailable"}
    sys.argv[-1] = "--yaml"
    assert cli.main() == 0
    assert nanoyaml.loads(capsys.readouterr().out)["receipt"] == result["receipt"]
    monkeypatch.setattr(sys, "argv", sys.argv[:-1])
    monkeypatch.setenv("COLUMNS", "48")
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    assert cli.main() == 0
    human = capsys.readouterr().out
    assert "Request observation" in human and "lost-ack" in human
    assert max(map(len, human.splitlines())) <= 48
    sys.argv[-1] = "r" * 256
    assert cli.main() == 0
    assert max(map(len, capsys.readouterr().out.splitlines())) <= 48
    assert owner._runtime_store.observe() == before


def test_lookup_missing_and_malformed_receipt_is_unknown(
    tmp_path, monkeypatch, short_state_dir,
):
    owner, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    owner._save_state("idle")
    before = owner._runtime_store.observe()
    for request_id in ("absent", "prior-instance"):
        result = owner.inspect_request(request_id)
        assert result["receipt"]["certainty"] == "unknown"
        assert not result["mutation_authorized"]
        assert result["live_progress"]["state"] == "not_observed"
    assert owner._runtime_store.observe() == before
    connection = owner._runtime_store._connect(read_only=False)
    try:
        state = {**owner._state, "mutable_receipts": {"malformed": {
            "accepted": True, "method": "retry", "fingerprint": "x",
            "ticket_id": {"prompt": "do not disclose"},
        }}}
        connection.execute("UPDATE runtime_state SET payload = ? WHERE id = 1",
                           (json.dumps(state),))
        connection.commit()
    finally:
        connection.close()
    result = owner.inspect_request("malformed")
    assert result["receipt"]["certainty"] == "unknown"
    assert "do not disclose" not in json.dumps(result)


@pytest.mark.parametrize("identity", ["", "bad identity", "x\n", "x" * 257, None])
def test_lookup_rejects_malformed_identity_before_observation(
    tmp_path, monkeypatch, short_state_dir, identity,
):
    owner, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(owner, "inspect_request", lambda *_: pytest.fail("observed"))
    server = UnixIPCServer(owner, owner.ipc_socket_path)
    server.start()
    try:
        response = request(owner.ipc_socket_path, "lookup", "inspect", {
            "object_type": "service", "request_id": identity,
        })
        assert not response.ok
        assert response.error["code"] == "invalid_request"
    finally:
        server.stop()


@pytest.mark.parametrize("lost_frames", [1, 2])
def test_real_cli_lost_admission_response_lookup_never_dispatches(
    tmp_path, monkeypatch, short_state_dir, capsys, lost_frames,
):
    owner, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(owner._workers, "run",
                        lambda *a, **kw: WorkerRunResult(1, None, None, None))
    assert run_test_iteration(owner) == 1
    assert run_test_iteration(owner) == 0
    capsys.readouterr()
    queued = threading.Event()
    monkeypatch.setattr(owner, "wake", queued.set)
    monkeypatch.setattr(cli, "uuid", SimpleNamespace(
        uuid4=lambda: SimpleNamespace(hex="lost-cli-response"),
    ))
    before = owner._runtime_store.observe()
    original_send = ipc_server.send_frame
    dropped = []

    def lose_response(stream, payload):
        response = parse_response(payload)
        if (response.request_id == "lost-cli-response" and response.ok
                and len(dropped) < lost_frames):
            dropped.append(response)
            return
        original_send(stream, payload)

    monkeypatch.setattr(ipc_server, "send_frame", lose_response)
    authority = owner._lock()
    server = UnixIPCServer(owner, owner.ipc_socket_path)
    server.start()
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "--env", str(owner.env_file), "retry", "T-1", "--json",
    ])
    outcomes = []
    client = threading.Thread(target=lambda: outcomes.append(cli.main()))
    client.start()
    try:
        assert queued.wait(2)
        command, scheduler = owner._claim_owner_work(True)
        assert command is not None and not scheduler
        # This is the ordinary receipt/dispatch cut, not a continuation grant.
        owner._admit_operator_command(command)
        owner._release_operator_command()
        client.join(16)
        assert not client.is_alive()
        assert outcomes == [0 if lost_frames == 1 else 1]
        captured = capsys.readouterr()
        assert "inspect service --request-id lost-cli-response" in captured.err
        if lost_frames == 2:
            assert "uncertain" in captured.err
            assert captured.out == ""
        else:
            assert json.loads(captured.out)["result"] == "accepted"
        admitted = owner._runtime_store.observe()
        assert admitted != before
        receipts = owner._state["mutable_receipts"]
        assert list(receipts) == ["lost-cli-response"]
        assert "no_start_dispatch" not in receipts["lost-cli-response"]
        assert owner._state["execution_id"] == before[0]["execution_id"]
        monkeypatch.setattr(sys, "argv", [
            "devlegate", "--env", str(owner.env_file), "inspect", "service",
            "--request-id", "lost-cli-response", "--json",
        ])
        assert cli.main() == 0
        result = json.loads(capsys.readouterr().out)
        assert result["receipt"]["certainty"] == "committed_admission"
        assert not owner._operator_command_pending()
        assert owner._runtime_store.observe() == admitted
    finally:
        server.stop()
        authority.close()
        client.join(3)
    reopened = ServiceEngine(owner.env_file)
    assert reopened.inspect_request("lost-cli-response")["receipt"]["certainty"] == (
        "committed_admission"
    )
    assert not reopened._operator_command_pending()
