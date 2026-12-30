# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Bounded owner claim gates, exercised with disposable real runtime stores."""

import socket
import threading
import time

import pytest
from _ipc_support import ServiceEngine, UnixIPCServer, make_engine
from test_clean_preview import owner as owner  # noqa: F401

from devlegate.ipc_client import IPCClientError, request
from devlegate.ipc_protocol import (
    mutation_retransmission,
    parse_request,
    receive_frame,
)
from devlegate.runtime import AdmissionOutcomeUnknown, DevlegateError


def wait_for(engine, predicate):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        with engine._operator_command_lock:
            if predicate():
                return
        threading.Event().wait(.001)
    raise AssertionError("owner coordination predicate did not become true")


def submit(engine, rid, outcomes, *, method="cleanup-workspaces", fingerprint="same"):
    try:
        outcomes.append(engine._submit_operator_command(
            method=method, ticket_id="T-1", request_id=rid,
            fingerprint=fingerprint,
        ))
    except DevlegateError as error:
        outcomes.append(error)


def test_eight_intents_eight_waiters_and_exact_identity(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    engine._scheduler_active = True
    threads, outcomes = [], []

    def start(rid):
        thread = threading.Thread(target=submit, args=(engine, rid, outcomes))
        threads.append(thread)
        thread.start()

    try:
        for index in range(8):
            start(f"request-{index}")
            wait_for(engine, lambda: len(engine._operator_waiting) == index + 1)
        first = engine._operator_waiting[0]
        deadline = first.claim_deadline
        for index in range(7):
            start("request-0")
            wait_for(engine, lambda: first.waiters == index + 2)
        assert first.claim_deadline == deadline
        with pytest.raises(DevlegateError, match="waiter limit") as raised:
            engine._submit_operator_command(
                method="cleanup-workspaces", ticket_id="T-1",
                request_id="request-0", fingerprint="same",
            )
        assert raised.value.code == "waiter_limit"
        with pytest.raises(DevlegateError, match="queue full") as raised:
            engine._submit_operator_command(
                method="cleanup-workspaces", ticket_id="T-1",
                request_id="ninth-intent", fingerprint="same",
            )
        assert raised.value.code == "queue_full"
        with pytest.raises(DevlegateError, match="collision"):
            engine._submit_operator_command(
                method="cleanup-workspaces", ticket_id="T-1",
                request_id="request-0", fingerprint="different",
            )
        assert len(engine._operator_requests) == 8
        # A scheduler flag does not reject or claim any queued command.
        assert engine._take_operator_command() is None
        engine._release_scheduler_iteration()
        claimed = []
        while command := engine._take_operator_command():
            claimed.append(command.request_id)
            command.admission_result = {"accepted": True}
            command.admission_event.set()
            engine._release_operator_command()
        assert claimed == [f"request-{index}" for index in range(8)]
    finally:
        engine._reject_pending_operator_command_on_shutdown()
        for thread in threads:
            thread.join(3)
            assert not thread.is_alive()
    assert outcomes == [{"accepted": True}] * 15


@pytest.mark.parametrize("claim_first", [False, True])
@pytest.mark.parametrize("cancel", [False, True])
def test_expiry_and_claim_share_one_gate(
    tmp_path, monkeypatch, short_state_dir, claim_first, cancel,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    outcomes = []
    thread = threading.Thread(target=submit, args=(engine, "race", outcomes))
    thread.start()
    try:
        wait_for(engine, lambda: bool(engine._operator_waiting))
        with engine._operator_command_lock:
            command = engine._operator_waiting[0]
            if claim_first:
                assert engine._take_operator_command() is command
            if cancel:
                if command in engine._operator_waiting:
                    command.cancelled.set()
            else:
                command.claim_deadline = time.monotonic() - 1
            engine._expire_operator_commands()
            if claim_first:
                assert not command.cancelled.is_set()
                command.admission_result = {"accepted": True}
                command.admission_event.set()
                engine._release_operator_command()
            else:
                assert command.cancelled.is_set()
                assert engine._take_operator_command() is None
        thread.join(3)
        assert not thread.is_alive()
        if claim_first:
            assert outcomes == [{"accepted": True}]
        else:
            assert outcomes[0].code == ("cancelled_before_claim" if cancel
                                        else "expired_before_claim")
            # A retransmission does not create a new deadline after cancellation.
            with pytest.raises(DevlegateError, match="before claim"):
                engine._submit_operator_command(
                    method="cleanup-workspaces", ticket_id="T-1",
                    request_id="race", fingerprint="same",
                )
        assert engine._mutable_receipt("race") is None
    finally:
        engine._reject_pending_operator_command_on_shutdown()
        thread.join(6)
        assert not thread.is_alive()


def test_reset_poll_selects_only_reset_and_drain_rejects_rest(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    outcomes, threads = [], []
    try:
        for method, rid in [("retry", "ordinary"), ("reset", "reset")]:
            thread = threading.Thread(target=submit, args=(engine, rid, outcomes),
                                      kwargs={"method": method})
            threads.append(thread)
            thread.start()
            wait_for(engine, lambda: rid in engine._operator_requests)
        with engine._operator_command_lock:
            command = engine._claim_waiting_operator_command(reset_only=True)
            assert command.request_id == "reset"
            assert engine._claim_waiting_operator_command(reset_only=True) is None
            command.admission_result = {"accepted": True}
            command.admission_event.set()
        assert engine.request_lifecycle("stop", "drain")["request_id"] == "drain"
        assert not engine._operator_waiting
        assert not engine._state.get("mutable_receipts")
    finally:
        engine._reject_pending_operator_command_on_shutdown()
        for thread in threads:
            thread.join(3)
            assert not thread.is_alive()
    assert sum(isinstance(outcome, DevlegateError) for outcome in outcomes) == 1


def test_reset_domain_join_indexes_each_live_transport_identity(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    outcomes, threads = [], []
    try:
        for index in range(8):
            rid = f"reset-{index}"
            thread = threading.Thread(target=submit, args=(engine, rid, outcomes),
                                      kwargs={"method": "reset"})
            threads.append(thread)
            thread.start()
            wait_for(engine, lambda: rid in engine._operator_requests)
        assert len(engine._operator_waiting) == 1
        assert engine._operator_waiting[0].waiters == 8
        observation = engine.inspect_request("reset-7")
        assert observation["live_progress"]["state"] == "queued"
        assert observation["live_progress"]["canonical_request_id"] == "reset-0"
        with pytest.raises(DevlegateError, match="collision"):
            engine._submit_operator_command(
                method="retry", ticket_id="T-1", request_id="reset-7",
                fingerprint="same",
            )
        engine.request_lifecycle("stop", "drain-aliases")
    finally:
        engine._reject_pending_operator_command_on_shutdown()
        for thread in threads:
            thread.join(3)
            assert not thread.is_alive()
    assert not engine._operator_requests
    assert len(outcomes) == 8
    assert all(outcome.code == "draining" for outcome in outcomes)
    progress = engine.inspect_request("reset-7")["live_progress"]
    assert progress["state"] == "settled_with_error"
    assert progress["reason"] == "draining"


def test_ambiguous_retransmission_cannot_enqueue_in_replacement(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    token = mutation_retransmission.set(True)
    try:
        with pytest.raises(AdmissionOutcomeUnknown):
            engine._submit_operator_command(
                method="retry", ticket_id="T-1", request_id="old-request",
                fingerprint="same",
            )
        with pytest.raises(AdmissionOutcomeUnknown):
            engine.request_lifecycle("stop", "old-lifecycle", force=True)
    finally:
        mutation_retransmission.reset(token)
    assert not engine._operator_waiting
    assert engine.lifecycle_intent() is None


def test_claimed_reset_keeps_detached_aliases_bounded_until_settlement(
    owner, monkeypatch,
):
    engine = owner
    outcomes, threads = [], []
    native_admitted, release = threading.Event(), threading.Event()
    original_save = engine._save_state
    errors = []

    def save(phase, **fields):
        original_save(phase, **fields)
        if fields.get("ticket_reset") is not None:
            native_admitted.set()
            assert release.wait(15)

    monkeypatch.setattr(engine, "_save_state", save)

    def settle():
        try:
            engine._admit_operator_command(command)
        except BaseException as error:
            errors.append(error)
        finally:
            engine._release_operator_command()

    settlement = threading.Thread(target=settle)
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()

    def client(rid):
        try:
            outcomes.append(request(
                engine.ipc_socket_path, "reset", {"ticket_id": "T-1"},
                mutable=True, request_id=rid,
            ))
        except IPCClientError as error:
            outcomes.append(error)

    try:
        for index in range(8):
            thread = threading.Thread(target=client, args=(f"alias-{index}",))
            threads.append(thread)
            thread.start()
            wait_for(engine, lambda: len(engine._operator_requests) == index + 1)
        command = engine._take_operator_command()
        deadline = command.claim_deadline
        settlement.start()
        assert native_admitted.wait(5)
        intent = engine._runtime_store.observe()[0]["ticket_reset"]
        # Wake the real waiters at the original deadline without relying on
        # sleeps for claim/detachment ordering. No settlement is published.
        for thread in threads:
            thread.join(7)
            assert not thread.is_alive()
        assert time.monotonic() >= deadline
        assert command.waiters == 0
        assert not command.admission_event.is_set()
        assert len(engine._operator_requests) == 8
        assert all(result.uncertain for result in outcomes)
        with pytest.raises(IPCClientError) as raised:
            request(engine.ipc_socket_path, "reset", {"ticket_id": "T-1"},
                    mutable=True, request_id="alias-7")
        assert raised.value.uncertain
        assert engine.inspect_request("alias-7")["live_progress"]["state"] == "claimed"
        with pytest.raises(IPCClientError) as raised:
            request(engine.ipc_socket_path, "reset", {"ticket_id": "T-2"},
                    mutable=True, request_id="alias-7")
        assert raised.value.code == "request_id_collision"
        with pytest.raises(IPCClientError) as raised:
            request(engine.ipc_socket_path, "reset", {"ticket_id": "T-1"},
                    mutable=True, request_id="ninth-alias")
        assert raised.value.code == "waiter_limit"
        assert command.claim_deadline == deadline
        assert not engine._operator_waiting
        release.set()
        settlement.join(5)
        assert not settlement.is_alive() and not errors
        assert command.admission_result["operation_id"] == intent["operation_id"]
        assert not engine._operator_requests
        assert request(engine.ipc_socket_path, "reset", {"ticket_id": "T-1"},
                       mutable=True, request_id="alias-7") == command.admission_result
        assert not engine._operator_waiting
    finally:
        release.set()
        if settlement.ident is not None:
            settlement.join(5)
        engine._reject_pending_operator_command_on_shutdown()
        for thread in threads:
            thread.join(7)
        server.stop()


def test_real_transport_retransmission_after_reopen_is_not_new_admission(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    replacement = ServiceEngine(engine.env_file)
    before = replacement._runtime_store.observe()
    path = engine.ipc_socket_path
    path.parent.mkdir(parents=True, exist_ok=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(1)
    listener.settimeout(3)
    server = UnixIPCServer(replacement, path)
    seen, errors = [], []

    def replace_before_lost_response():
        try:
            connection, _ = listener.accept()
            with connection, connection.makefile("rwb") as stream:
                seen.append(parse_request(receive_frame(stream)))
                # The first owner received but never claimed this intent. Keep
                # its connection open until the replacement endpoint is ready.
                listener.close()
                path.unlink()
                server.start()
                # EOF now causes the actual client to retransmit to replacement.
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=replace_before_lost_response)
    thread.start()
    try:
        with pytest.raises(IPCClientError) as raised:
            request(path, "cleanup-workspaces", {"apply": True, "limit": 1},
                    mutable=True, request_id="old-unclaimed", timeout=3)
        assert raised.value.uncertain
        assert raised.value.request_id == "old-unclaimed"
        assert raised.value.code == "outcome_unknown"
        thread.join(4)
        assert not thread.is_alive()
        assert not errors
        assert len(seen) == 1 and not seen[0].retransmission
        assert not replacement._operator_waiting
        assert not replacement._operator_requests
        assert replacement._runtime_store.observe() == before
    finally:
        listener.close()
        thread.join(4)
        server.stop()


@pytest.mark.parametrize("forced_action", ["stop", "restart"])
def test_real_ipc_pending_force_precedes_opposing_uncommitted_graceful(
    tmp_path, monkeypatch, short_state_dir, forced_action,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    ordinary_action = "restart" if forced_action == "stop" else "stop"
    graceful_entered = threading.Event()
    original = engine._claim_lifecycle_intent

    def claim(intent, rid, *, force):
        if not force:
            graceful_entered.set()
        return original(intent, rid, force=force)

    monkeypatch.setattr(engine, "_claim_lifecycle_intent", claim)
    server = UnixIPCServer(engine, engine.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: engine.request_lifecycle(intent, rid, force=force)
    ))
    server.start()
    outcomes = {}

    def contender(action, rid, force):
        try:
            outcomes[rid] = request(
                engine.ipc_socket_path, action, {"force": force},
                mutable=True, request_id=rid,
            )
        except IPCClientError as error:
            outcomes[rid] = error

    graceful = threading.Thread(target=contender,
                                args=(ordinary_action, "graceful", False))
    forced = threading.Thread(target=contender,
                              args=(forced_action, "forced", True))
    try:
        with engine._operator_command_lock:
            graceful.start()
            assert graceful_entered.wait(2)
            forced.start()
            # Registration is independent of the held owner gate. The graceful
            # request reached that gate first but has not committed authority.
            with engine._lifecycle_ingress:
                assert engine._lifecycle_ingress.wait_for(
                    lambda: engine._lifecycle_force_contenders == 1, timeout=2,
                )
        graceful.join(3)
        forced.join(3)
        assert not graceful.is_alive() and not forced.is_alive()
        assert outcomes["forced"]["request_id"] == "forced"
        assert outcomes["forced"]["intent"] == forced_action
        assert outcomes["forced"]["force"] is True
        assert outcomes["graceful"].code == "domain_conflict"
        assert engine.lifecycle_intent() == forced_action
        repeated = request(engine.ipc_socket_path, forced_action, {"force": True},
                           mutable=True, request_id="same-action")
        assert repeated["request_id"] == "forced"
        with pytest.raises(IPCClientError) as raised:
            request(engine.ipc_socket_path, ordinary_action, {"force": True},
                    mutable=True, request_id="opposing-after-commit")
        assert raised.value.code == "domain_conflict"
    finally:
        graceful.join(7)
        if forced.ident is not None:
            forced.join(7)
        server.stop()


@pytest.mark.parametrize("opposing", [False, True])
def test_real_ipc_first_serialized_forced_contender_commits_canonical_identity(
    tmp_path, monkeypatch, short_state_dir, opposing,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    entered, release = threading.Event(), threading.Event()
    original = engine._claim_lifecycle_intent
    abort = engine._record_forced_lifecycle_abort
    aborts = []

    def claim(intent, rid, *, force):
        if rid == "earlier-arrival":
            entered.set()
            assert release.wait(5)
        return original(intent, rid, force=force)

    def record():
        aborts.append(engine._lifecycle_request_id)
        return abort()

    monkeypatch.setattr(engine, "_claim_lifecycle_intent", claim)
    monkeypatch.setattr(engine, "_record_forced_lifecycle_abort", record)
    server = UnixIPCServer(engine, engine.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: engine.request_lifecycle(intent, rid, force=force)
    ))
    server.start()
    outcomes = []

    def earlier():
        try:
            outcomes.append(request(engine.ipc_socket_path, "stop", {"force": True},
                                    mutable=True, request_id="earlier-arrival"))
        except IPCClientError as error:
            outcomes.append(error)

    thread = threading.Thread(target=earlier)
    thread.start()
    try:
        assert entered.wait(2)
        winner = request(engine.ipc_socket_path, "restart" if opposing else "stop",
                         {"force": True}, mutable=True, request_id="serialized-first")
        release.set()
        thread.join(3)
        assert not thread.is_alive()
        assert winner["request_id"] == "serialized-first"
        assert aborts == ["serialized-first"]
        if opposing:
            assert outcomes[0].code == "domain_conflict"
        else:
            assert outcomes[0]["request_id"] == winner["request_id"]
    finally:
        release.set()
        thread.join(7)
        server.stop()
