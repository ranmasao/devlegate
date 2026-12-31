# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import socket
import threading

import pytest

from devlegate.cli import _execution_projection, _mutation_request, _render_status_text
from devlegate.ipc_client import (
    IPCClientError,
    request,
)
from devlegate.ipc_protocol import (
    MAX_PAYLOAD_BYTES,
    encode_error_response,
    encode_success_response,
    parse_request,
    receive_frame,
    send_frame,
)
from devlegate.runtime import (
    BlockedReason,
    ExecutionPlan,
    FailedExecution,
    GitObservation,
    StatusSnapshot,
)


def serve_once(path, response):
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(1)

    def serve():
        connection, _ = listener.accept()
        stream = connection.makefile("rwb")
        try:
            request_message = parse_request(receive_frame(stream))
            send_frame(stream, response(request_message))
        finally:
            stream.close()
            connection.close()
            listener.close()

    thread = threading.Thread(target=serve)
    thread.start()
    return thread


def test_request_returns_structured_success(tmp_path):
    path = tmp_path / "devlegate.sock"

    def response(message):
        return encode_success_response(message.request_id, {"value": "ok"})

    thread = serve_once(path, response)
    assert request(path, "ping") == {"value": "ok"}
    thread.join(timeout=2)
    assert not thread.is_alive()


def test_request_rejects_mismatched_response_id(tmp_path):
    path = tmp_path / "devlegate.sock"

    def response(_message):
        return encode_success_response("different", {"value": "ok"})

    thread = serve_once(path, response)
    with pytest.raises(IPCClientError, match="response id does not match"):
        request(path, "ping")
    thread.join(timeout=2)


def test_request_surfaces_application_error(tmp_path):
    path = tmp_path / "devlegate.sock"

    def response(message):
        return encode_error_response(message.request_id, "blocked", "not ready")

    thread = serve_once(path, response)
    with pytest.raises(IPCClientError, match="not ready") as raised:
        request(path, "status")
    assert raised.value.application is True
    assert raised.value.code == "blocked"
    thread.join(timeout=2)


def test_mutable_transport_failure_is_uncertain_and_not_replayed(tmp_path):
    path = tmp_path / "ipc.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(1)

    def close_after_request():
        connection, _address = listener.accept()
        connection.recv(4096)
        connection.close()

    thread = threading.Thread(target=close_after_request)
    thread.start()
    try:
        with pytest.raises(IPCClientError) as raised:
            request(path, "retry", {"ticket_id": "T-1"}, mutable=True)
        assert raised.value.uncertain
    finally:
        listener.close()
        thread.join(timeout=2)


def test_mutable_ambiguous_delivery_replays_same_request_identity(tmp_path):
    path = tmp_path / "ipc-replay.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(2)
    received = []

    def serve():
        try:
            for attempt in range(2):
                connection, _address = listener.accept()
                stream = connection.makefile("rwb")
                try:
                    message = parse_request(receive_frame(stream))
                    received.append(message)
                    if attempt == 1:
                        send_frame(
                            stream,
                            encode_success_response(
                                message.request_id,
                                {"accepted": True, "ticket_id": "T-1"},
                            ),
                        )
                finally:
                    stream.close()
                    connection.close()
        finally:
            listener.close()

    thread = threading.Thread(target=serve)
    thread.start()
    result = request(
        path,
        "retry",
        {"ticket_id": "T-1"},
        mutable=True,
    )
    thread.join(timeout=2)

    assert result == {"accepted": True, "ticket_id": "T-1"}
    assert len(received) == 2
    assert received[0].request_id == received[1].request_id
    assert received[0].method == received[1].method == "retry"
    assert received[0].payload == received[1].payload == {"ticket_id": "T-1"}


@pytest.mark.parametrize("later", ["draining", "request_id_collision", None])
def test_later_refusal_or_loss_cannot_erase_ambiguous_delivery(tmp_path, later):
    path = tmp_path / "lost.sock"
    received = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        listener.listen(2)
        listener.settimeout(3)

        def serve():
            for attempt in range(2):
                connection, _ = listener.accept()
                with connection, connection.makefile("rwb") as stream:
                    message = parse_request(receive_frame(stream))
                    received.append(message)
                    if attempt and later:
                        send_frame(stream, encode_error_response(
                            message.request_id, later, "this delivery was refused",
                        ))

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            with pytest.raises(IPCClientError) as raised:
                request(path, "retry", {"ticket_id": "T-1"},
                        mutable=True, request_id="recover-me")
            assert raised.value.uncertain
            assert raised.value.code == "outcome_unknown"
            assert raised.value.request_id == "recover-me"
            assert "inspect service --request-id recover-me" in str(raised.value)
        finally:
            thread.join(4)
        assert not thread.is_alive()
    assert len(received) == 2
    assert received[0].request_id == received[1].request_id
    assert received[0].payload == received[1].payload
    assert received[0].method == received[1].method
    assert not received[0].retransmission and received[1].retransmission


def test_owner_unknown_is_not_automatically_resubmitted(tmp_path):
    path = tmp_path / "unknown.sock"
    thread = serve_once(path, lambda message: encode_error_response(
        message.request_id, "outcome_unknown", "owner effect is uncertain",
    ))
    with pytest.raises(IPCClientError) as raised:
        request(path, "retry", {"ticket_id": "T-1"}, mutable=True,
                request_id="owner-unknown")
    thread.join(2)
    assert raised.value.uncertain and raised.value.application
    assert raised.value.request_id == "owner-unknown"


@pytest.mark.parametrize("identity", ["", "bad id", "x\n", "x" * 257])
@pytest.mark.parametrize("client", [request, _mutation_request])
def test_invalid_recoverable_identity_refuses_before_transport(
    tmp_path, monkeypatch, identity, client,
):
    monkeypatch.setattr(socket, "socket", lambda *_a, **_kw: pytest.fail("connected"))
    with pytest.raises(IPCClientError) as raised:
        client(tmp_path / "absent.sock", "retry", {}, request_id=identity)
    assert raised.value.code == "invalid_request"
    assert not raised.value.uncertain


@pytest.mark.parametrize("invalid", ["oversized", "unencodable"])
def test_invalid_mutation_frame_never_opens_transport(tmp_path, monkeypatch, invalid):
    monkeypatch.setattr(socket, "socket", lambda *_a, **_kw: pytest.fail("connected"))
    value = "x" * MAX_PAYLOAD_BYTES if invalid == "oversized" else object()
    with pytest.raises(IPCClientError) as raised:
        request(tmp_path / "unused.sock", "retry", {"value": value},
                mutable=True, request_id="pre-effect-frame")
    assert not raised.value.uncertain
    assert raised.value.code == (
        "oversized_frame" if invalid == "oversized" else "invalid_request"
    )


def representative_observation(branch="main"):
    return GitObservation(
        branch,
        False,
        "local-head",
        "origin/main",
        "remote-head",
        True,
        "fingerprint",
    )


def representative_plan():
    observation = representative_observation()
    return ExecutionPlan(
        "run-worker",
        "deterministic runnable ticket selection",
        "T-1",
        "Ticket",
        "todo",
        True,
        observation,
        representative_observation("devlegate/control"),
    )


def test_standalone_status_serializes_complete_view():
    plan = representative_plan()
    snapshot = StatusSnapshot(
        "agent_running",
        "T-1",
        True,
        representative_observation(),
        representative_observation("devlegate/control"),
        (("backlog", 1), ("todo", 2), ("review", 3), ("accepted", 4), ("done", 5),
         ("abandoned", 6)),
        (("T-1", "Ticket"),),
        (
            (
                "T-2",
                "Waiting",
                BlockedReason("dependencies", tickets=(("D-1", "review"),)),
            ),
        ),
        (("R-1", "Review"),),
        (("A-1", "Accepted"),),
        ("T-1", "Ticket"),
        plan,
        (FailedExecution("F-1", "Failed", "broken", True, None, "operator_abort"),),
        {"ticket": "T-1", "onto": "main"},
        execution_stage="worker-running",
        execution_id="execution-1",
        bound_ticket_title="Ticket",
        workspace_cleanup={
            "status": "blocked",
            "ticket_id": "T-1",
            "reason": "execution worktree is dirty",
        },
    )

    payload = snapshot.as_dict()
    assert set(payload) == {
        "execution",
        "observation",
        "tickets",
        "plan",
        "failed_executions",
        "reconciliation",
        "workspace_cleanup",
        "continuation",
    }
    assert payload["continuation"] is None
    assert payload["execution"] == {
        "phase": "agent_running",
        "stage": "worker-running",
        "execution_id": "execution-1",
        "bound_ticket": "T-1",
        "ticket_title": "Ticket",
        "persisted_body": True,
    }
    assert set(payload["tickets"]) == {
        "counts",
        "eligible",
        "blocked",
        "review",
        "accepted",
        "next",
    }
    assert payload["tickets"]["eligible"] == []
    assert payload["workspace_cleanup"] == {
        "status": "blocked",
        "ticket_id": "T-1",
        "reason": "execution worktree is dirty",
    }
    assert payload["tickets"]["blocked"] == [{
        "id": "T-2", "title": "Waiting",
        "reason": {"kind": "dependencies", "tickets": [
            {"id": "D-1", "state": "review"},
        ]},
    }]
    assert payload["failed_executions"] == [{
        "id": "F-1", "title": "Failed", "reason": "broken",
        "retryable": True, "nonretryable_reason": None,
        "interruption_kind": "operator_abort", "manual_retry_required": False,
    }]


def test_standalone_plan_serializes_complete_view():
    plan = representative_plan()

    payload = plan.as_dict()
    assert payload["action"] == "run-worker"
    assert payload["reason"] == plan.reason
    assert payload["ticket"] == {"id": "T-1", "title": "Ticket", "state": "todo"}
    assert payload["bound"] is True
    assert payload["observation"] == {
        "code": plan.code.as_dict(), "control": plan.control.as_dict(),
    }


def test_standalone_status_text_renders_dependencies():
    snapshot = StatusSnapshot(
        "idle",
        None,
        False,
        representative_observation(),
        representative_observation("devlegate/control"),
        (("backlog", 1), ("todo", 2), ("review", 3), ("accepted", 4), ("done", 5),
         ("abandoned", 6)),
        (("T-1", "Ticket"),),
        (
            (
                "T-2",
                "Waiting",
                BlockedReason("dependencies", tickets=(("D-1", "review"),)),
            ),
        ),
        (("R-1", "Review"),),
        (("A-1", "Accepted"),),
        ("T-1", "Ticket"),
        representative_plan(),
    )

    direct_text = _render_status_text(
        snapshot, "stopped", _execution_projection(snapshot)
    )
    assert "T-2" in direct_text
    assert "D-1" in direct_text
    assert "review" in direct_text


@pytest.mark.parametrize("status", ["pending", "resolved"])
def test_reconciliation_text_distinguishes_actionable_history(status):
    reconciliation = {
        "status": status,
        "ticket_id": "T-1",
        "original_base": "base-1",
        "observed_product": "product-1",
        "worker_checkpoint": "checkpoint-1",
        "product_branch": "main",
        "product_local_head": "local-1",
        "product_dirty": False,
        "product_target_eligible": True,
        "product_observation": "clean",
    }
    snapshot = StatusSnapshot(
        "idle",
        None,
        False,
        representative_observation(),
        representative_observation("devlegate/control"),
        (("backlog", 1), ("todo", 2), ("review", 3), ("accepted", 4), ("done", 5),
         ("abandoned", 6)),
        (),
        (),
        (),
        (),
        None,
        representative_plan(),
        reconciliation=reconciliation,
    )

    text = _render_status_text(
        snapshot, "stopped", _execution_projection(snapshot)
    )
    payload = snapshot.as_dict()
    assert payload["reconciliation"]["status"] == status
    if status == "pending":
        assert "Reconciliation" in text
        assert "Product Target Eligible" in text
        assert "yes" in text
    else:
        assert "Reconciliation required:" not in text
        assert "  ticket: T-1" not in text
    assert snapshot.plan.action == "run-worker"
