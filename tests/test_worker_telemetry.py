# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Telemetry's independent SQLite and actual JSONL worker proof boundary."""

import json
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from devlegate.execution_containment import DurableDeterministicContainmentProvider
from devlegate.execution_workspace import ExecutionWorkspace
from devlegate.opencode_adapter import OpenCodeAdapter, OpenCodeDecoder, PreparedLaunch
from devlegate.worker_egress import WorkerRunResult
from devlegate.worker_supervisor import WorkerAdmissionClosed, WorkerSupervisor
from devlegate.worker_telemetry import (
    MAX_OUTSTANDING_COLLECTORS,
    AttemptTelemetry,
    TelemetryStore,
    ToolFact,
)


def _event(kind, identity, message="msg1", *, timestamp=2000, **part):
    return {"type": kind, "sessionID": "ses1", "timestamp": timestamp,
            "part": {"type": "tool" if kind == "tool_use" else kind.replace("_", "-"),
                     "id": identity,
                     "messageID": message, **part}}


def _tool(identity, start=None, end=None, status="completed", **extra):
    return _event("tool_use", identity, tool="bash", callID=identity,
                  state={"status": status, "input": {"command": "SECRET_ARGUMENT"},
                         "output": "SECRET_RESULT",
                         "time": {"start": start, "end": end}},
                  **extra)


def _sequence():
    tool = _tool("call1", 1000, 1300)
    finish = _event("step_finish", "finish1", tokens={
        "input": 11, "output": 7, "reasoning": 3, "cache": {"read": 100, "write": 5}},
        cost=0.25)
    return [
        _event("step_start", "start1", timestamp=1000),
        _tool("call1", 1000, status="running"), tool, tool,
        _tool("call2", 1100, 1400), finish, finish,
        _event("step_start", "start2", "msg2", timestamp=2100),
        _event("reasoning", "reason", "msg2", timestamp=2200, text="SECRET_REASONING"),
        _event("step_finish", "finish2", "msg2", timestamp=2300,
               tokens={"input": 0, "output": 2}),
        _event("tool_use", "report", "msg2", timestamp=2400,
               tool="devlegate_report", state={
            "status": "completed", "input": {"outcome": "completed",
            "summary": "SECRET_SUMMARY", "remaining": [], "questions": []}}),
    ]


def _settle(sink):
    sink.thread.join(5)
    assert not sink.thread.is_alive()


def _worker(tmp_path, monkeypatch, events, *, code=0, model="openai/model1", sinks=None,
            capacity=256):
    data = "\n".join(json.dumps(event) for event in events) + "\n"
    fixture = tmp_path / "events.jsonl"
    fixture.write_text(data)

    @contextmanager
    def prepare(_self, _path, **_kwargs):
        yield PreparedLaunch([sys.executable, "-c",
            "import sys; from pathlib import Path; sys.stdin.read(); "
            "sys.stdout.write(Path(" + repr(str(fixture)) + ").read_text()"
            + f"); sys.exit({code})"], dict(os.environ))

    monkeypatch.setattr(OpenCodeAdapter, "prepare", prepare)
    if sinks is not None:
        original = AttemptTelemetry.__init__

        def capture(self, *args, **kwargs):
            kwargs["capacity"] = capacity
            original(self, *args, **kwargs)
            sinks.append(self)

        monkeypatch.setattr(AttemptTelemetry, "__init__", capture)
    return WorkerSupervisor(
        OpenCodeAdapter("unused", model, ""), state_dir=tmp_path / "state",
        state_key="project1", show_worker_output=False,
        containment_provider=DurableDeterministicContainmentProvider(
            tmp_path / "contain"))


def test_real_jsonl_attempts_reopen_exact_usage_and_logical_tools(
    tmp_path, monkeypatch,
):
    """Repeated updates are one call/step; absent usage differs from reported zero.

    Existing worker egress witnesses do not observe independent persisted facts.
    """
    sinks = []
    supervisor = _worker(tmp_path, monkeypatch, _sequence(), sinks=sinks)
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    started = time.monotonic()
    result = supervisor.run(workspace, "SECRET_PROMPT", execution_id="exec1",
                            launch_id="launch1", generation="generation1")
    run_elapsed = time.monotonic() - started
    assert result.egress_ok and result.process_returncode == 0
    _settle(sinks[0])
    error = {"type": "error", "sessionID": "ses1", "error": {
        "name": "APIError", "data": {"statusCode": 429,
        "responseBody": json.dumps({"error": {"type": "usage_limit_reached",
                                               "resets_in_seconds": 10}})}}}
    # Reuse the supervisor, retaining the exact execution but changing launch/model.
    supervisor.adapter = replace(supervisor.adapter, opencode_model="openai/model2")
    _worker(tmp_path, monkeypatch, [_event("step_start", "unfinished"), error], code=1)
    failed = supervisor.run(workspace, "", execution_id="exec1", launch_id="launch2",
                            generation="generation1")
    assert failed.process_returncode == 1 and not failed.egress_ok
    _settle(sinks[1])
    store = TelemetryStore(tmp_path / "state/telemetry/workers.sqlite3")
    attempts = store.attempts(execution="exec1")
    assert len(attempts) == 2
    first, second = attempts
    assert (first["project"], first["ticket"], first["execution"], first["launch"],
            first["generation"], first["session"]) == (
                "project1", "T-1", "exec1", "launch1", "generation1", "ses1")
    assert [row["configured_model"] for row in attempts] == [
        "openai/model1", "openai/model2"]
    assert first["configured_provider"] == "openai"
    assert first["observed_model"] is first["observed_provider"] is None
    assert first["configured_variant"] is first["observed_variant"] is None
    assert first["ended"] >= first["started"] and 0 < first["elapsed"] <= run_elapsed
    assert (first["partial"], first["lost"], first["write_failures"]) == (0, 0, 0)
    assert (first["outcome"], first["report_status"], first["report_valid"]) == (
        "exited", "completed", 1)
    assert (second["outcome"], second["report_status"], second["report_valid"],
            second["provider_kind"], second["error_name"], second["error_status"]) == (
        "process-error", None, 0, "temporary-allowance", "APIError", 429)
    assert store.attempts(ticket="T-1", limit=1, offset=1) == (second,)
    assert store.attempts(project="project1") == attempts
    assert store.attempts(project="other") == ()
    steps = store.steps("launch1")
    assert len(steps) == 2
    assert [(s["start_ms"], s["end_ms"]) for s in steps] == [
        (1000, 2000), (2100, 2300)]
    assert [(s["input"], s["output"], s["reasoning"], s["cache_read"],
             s["cache_write"], s["cost"]) for s in steps] == [
        (11, 7, 3, 100, 5, 0.25), (0, 2, None, None, None, None)]
    assert steps[0]["semantics"] == "per-step-total"
    assert steps[0]["source"] == "cli.step_finish"
    tools = store.tools("launch1")
    assert len(tools) == 3
    assert [t["identity"] for t in tools] == ["call:call1", "call:call2", "part:report"]
    assert all(t["status"] == "completed" for t in tools)
    assert store.tools("launch1", limit=1, offset=1) == (tools[1],)
    assert [(t["name"], t["duration_ms"], t["step"]) for t in tools] == [
        ("bash", 300, "start1"), ("bash", 300, "start1"),
        ("devlegate_report", None, "start2")]
    # 600 tool-ms overlap within 400 reported wall-ms; never label their sum wall time.
    assert sum(t["duration_ms"] or 0 for t in tools) == 600
    assert max(t["end_ms"] or 0 for t in tools) - min(
        t["start_ms"] for t in tools if t["start_ms"] is not None) == 400
    assert store.steps("launch2")[0]["end_ms"] is None
    with sqlite3.connect(store.path) as connection:
        dump = "\n".join(connection.iterdump())
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert "SECRET" not in dump
    with pytest.raises(ValueError, match="bound"):
        store.tools("launch1", limit=1001)
    with pytest.raises(ValueError, match="scope"):
        store.attempts()


def test_bounded_burst_cannot_delay_worker_egress_or_drain(tmp_path, monkeypatch):
    """A stalled telemetry writer cannot backpressure stdout or launch admission.

    The normal JSONL witness has no contention or bounded-buffer loss.
    """
    entered, release = queue.Queue(), threading.Event()
    write_lock = threading.Lock()
    original = AttemptTelemetry._write

    def hold(self, connection, batch, **kwargs):
        if not getattr(self, "fixture_blocked", False):
            self.fixture_blocked = True
            entered.put(self.launch)
            assert release.wait(15)
        # Isolate resource admission from the separate SQLite-busy witness.
        with write_lock:
            return original(self, connection, batch, **kwargs)

    monkeypatch.setattr(AttemptTelemetry, "_write", hold)
    # Log durability has its own worker_logging witnesses; isolate its fsync cost
    # from the telemetry backpressure proof while retaining all rendered output.
    output = []
    log = SimpleNamespace(path=tmp_path / "log", write=output.append,
                          close=lambda: None)
    monkeypatch.setattr("devlegate.worker_supervisor.open_execution_log",
                        lambda *_: log)
    sinks = []
    diagnostics = []
    monkeypatch.setattr("devlegate.worker_supervisor.service_log", diagnostics.append)
    events = [_tool(f"call{i}") for i in range(24)] + [_sequence()[-1]]
    supervisor = _worker(tmp_path, monkeypatch, events, sinks=sinks, capacity=4)
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    try:
        result = supervisor.run(workspace, "", execution_id="exec1", launch_id="burst")
        assert entered.get(timeout=1) == "burst"
        assert result.egress_ok and result.process_returncode == 0
        assert len(output) >= len(events)
        assert sinks[0].thread.is_alive()  # Worker returned before the blocked write.
        assert sinks[0].events.qsize() <= 4 and sinks[0].lost > 0
        for index in range(1, MAX_OUTSTANDING_COLLECTORS + 3):
            launch = f"burst{index}"
            result = supervisor.run(workspace, "", execution_id="exec1",
                                    launch_id=launch)
            assert result.egress_ok and result.process_returncode == 0
            assert supervisor.active_count == 0
            if index < MAX_OUTSTANDING_COLLECTORS:
                assert entered.get(timeout=1) == launch
            else:
                assert any(f"launch={launch} " in line
                           and "reason=collector-capacity" in line
                           and "project=project1 ticket=T-1 execution=exec1" in line
                           for line in diagnostics)
            assert len(sinks) <= MAX_OUTSTANDING_COLLECTORS
            assert all(sink.events.qsize() <= 4 for sink in sinks)
        assert len(sinks) == MAX_OUTSTANDING_COLLECTORS
        assert all(sink.thread.is_alive() for sink in sinks)
        assert len(output) >= len(events) * (MAX_OUTSTANDING_COLLECTORS + 3)
    finally:
        release.set()
        for sink in sinks:
            _settle(sink)
    rows = sinks[0].store.attempts(execution="exec1")
    row, = [row for row in rows if row["launch"] == "burst"]
    assert row["lost"] == sinks[0].lost and row["partial"] == 1
    assert row["write_failures"] == 0
    assert len(sinks[0].store.tools("burst")) + row["lost"] == len(events)
    assert row["report_status"] == "completed" and row["report_valid"] == 1
    assert not any(row["launch"] == f"burst{MAX_OUTSTANDING_COLLECTORS}"
                   for row in rows)
    # Released slots admit observation again; no telemetry-based worker decision.
    result = supervisor.run(workspace, "", execution_id="exec1", launch_id="recovered")
    assert result.egress_ok and result.process_returncode == 0
    _settle(sinks[-1])
    assert sinks[-1].launch == "recovered"
    assert any(row["launch"] == "recovered" and row["report_valid"] == 1
               for row in sinks[-1].store.attempts(execution="exec1"))
    assert supervisor.active_count == 0 and supervisor.begin_drain()
    with pytest.raises(WorkerAdmissionClosed):
        supervisor.run(workspace, "", execution_id="refused", launch_id="refused")


def test_real_jsonl_lost_start_never_splices_surviving_step(tmp_path, monkeypatch):
    """Dropped parents and unknown/conflicting messages cannot fabricate attribution.

    The burst witness counts loss but cannot select which parent is omitted.
    """
    events = [
        _event("step_start", "first", timestamp=1000),
        _event("step_finish", "first_finish", tokens={"input": 1}),
        _event("step_start", "second", "msg2", timestamp=2100),
        _tool("second", 2200, 2300, message="msg2"),
        _event("step_finish", "second_finish", "msg2", timestamp=2400,
               tokens={"input": 2, "cache": {"read": 10}}),
        _tool("after_second", 2400, 2500, message="msg2"),
        _event("step_start", "unknown_start", None),
        _tool("unknown", message=None),
        _event("step_finish", "unknown_finish", None, tokens={"input": 3}),
        _event("step_start", "conflict_start", "msg3"),
        _tool("conflict", message="msg4"),
        _event("step_finish", "conflict_finish", "msg4", tokens={"input": 4}),
        # A distinct finish on the same message is not a duplicate finish.
        _event("step_finish", "another_finish", "msg4", tokens={"input": 5}),
        _sequence()[-1],
    ]
    # Omit the field, rather than passing an invalid explicit null identity.
    for event in events:
        if event["part"].get("messageID") is None:
            del event["part"]["messageID"]
    original = AttemptTelemetry.observe

    def omit_start(self, session, fact):
        if fact is not None and fact.identity == "second":
            self.drop()
            return
        original(self, session, fact)

    monkeypatch.setattr(AttemptTelemetry, "observe", omit_start)
    sinks = []
    supervisor = _worker(tmp_path, monkeypatch, events, sinks=sinks)
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    result = supervisor.run(workspace, "", execution_id="exec1", launch_id="loss")
    assert result.egress_ok and result.process_returncode == 0
    _settle(sinks[0])
    store = TelemetryStore(tmp_path / "state/telemetry/workers.sqlite3")
    row, = store.attempts(execution="exec1")
    assert (row["lost"], row["write_failures"], row["partial"],
            row["report_valid"]) == (1, 0, 1, 1)
    steps = {step["identity"]: step for step in store.steps("loss")}
    assert set(steps) == {"first", "second", "unknown_start", "unknown_finish",
                          "conflict_start", "conflict_finish", "another_finish"}
    assert steps["second"]["start_ms"] is None
    assert steps["second"]["finish_identity"] == "second_finish"
    assert steps["second"]["message"] == "msg2"
    assert steps["second"]["cache_read"] == 10
    assert steps["unknown_start"]["end_ms"] is None
    assert steps["conflict_start"]["end_ms"] is None
    assert sum(step["input"] or 0 for step in steps.values()) == 15
    tools = {tool["identity"]: tool for tool in store.tools("loss")}
    assert {key: tool["step"] for key, tool in tools.items()} == {
        "call:second": None, "call:after_second": "second", "call:unknown": None,
        "call:conflict": None, "part:report": None}
    assert sum(tool["duration_ms"] or 0 for tool in tools.values()) == 200
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert "SECRET" not in "\n".join(connection.iterdump())


@pytest.mark.parametrize("failure", ["busy", "write"])
def test_sqlite_failure_is_observation_loss_not_worker_failure(
    tmp_path, monkeypatch, failure,
):
    """Real busy admission and transaction write failure leave authority unchanged."""
    store = TelemetryStore(tmp_path / "state/telemetry/workers.sqlite3")
    connection = store.writer()
    if failure == "busy":
        connection.execute("BEGIN EXCLUSIVE")
    else:
        connection.execute("""CREATE TRIGGER refuse_step BEFORE INSERT ON step
                            BEGIN SELECT RAISE(FAIL, 'injected'); END""")
        connection.commit()
    sinks = []
    supervisor = _worker(tmp_path, monkeypatch, _sequence(), sinks=sinks)
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    try:
        result = supervisor.run(workspace, "", execution_id="exec1",
                                launch_id="failure")
        assert result.egress_ok and result.process_returncode == 0
        _settle(sinks[0])
        assert sinks[0].write_failures > 0 and sinks[0].lost > 0
    finally:
        connection.rollback()
        connection.close()
    # A fully inaccessible store may retain no row; it must not fabricate zeros.
    rows = store.attempts(execution="exec1")
    assert not rows or rows[0]["partial"] == 1
    if failure == "write":
        row, = rows
        assert row["write_failures"] == sinks[0].write_failures
        assert row["lost"] == sinks[0].lost
        assert row["report_status"] == "completed" and row["report_valid"] == 1


def test_process_loss_retains_partial_without_cross_boot_clock_math(tmp_path):
    """Collector process loss must not fabricate a terminal observation on reopen."""
    path = tmp_path / "telemetry.sqlite3"
    script = """
import os, sys, time, threading
from pathlib import Path
from devlegate.worker_telemetry import AttemptTelemetry, TelemetryStore, StepFact
store = TelemetryStore(Path(sys.argv[1]))
sink = AttemptTelemetry(store, project='p', ticket='t', execution='e', launch='l',
                        generation='g', model='openai/m')
ready = threading.Event()
original = sink._fact
def commit_fact(connection, fact):
    original(connection, fact)
    connection.commit()
    ready.set()
sink._fact = commit_fact
sink.clock = time.monotonic() - 3
sink.observe('session', StepFact('step_start', 'start', 'msg', 100))
if ready.wait(5):
    os._exit(0)
os._exit(2)
"""
    environment = {**os.environ,
                   "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    result = subprocess.run([sys.executable, "-c", script, str(path)], timeout=10,
                            capture_output=True, env=environment)
    assert result.returncode == 0, result.stderr
    before, = TelemetryStore(path).attempts(execution="e")
    assert before["partial"] == 1 and before["elapsed"] >= 3
    assert before["ended"] is before["outcome"] is before["report_status"] is None
    assert len(TelemetryStore(path).steps("l")) == 1
    # A later process/boot's monotonic epoch is irrelevant to persisted lower bounds.
    assert TelemetryStore(path).attempts(execution="e") == (before,)


def test_observed_cancellation_retains_attempt_without_fabricating_report(
    tmp_path, monkeypatch,
):
    """An actual signal/return boundary ends telemetry independently of egress."""
    sinks = []
    supervisor = _worker(tmp_path, monkeypatch, [], sinks=sinks)
    stop = SimpleNamespace(kind=None)
    original = AttemptTelemetry.observe

    def observe(self, session, fact):
        original(self, session, fact)
        if fact is not None:
            stop.kind = "operator_abort"

    monkeypatch.setattr(AttemptTelemetry, "observe", observe)
    data = json.dumps(_event("step_start", "start")) + "\n"

    @contextmanager
    def prepare(_self, _path, **_kwargs):
        yield PreparedLaunch([sys.executable, "-c",
            "import sys, signal; sys.stdin.read(); sys.stdout.write(" + repr(data)
            + "); sys.stdout.flush(); signal.pause()"], dict(os.environ))

    monkeypatch.setattr(OpenCodeAdapter, "prepare", prepare)
    deadline = time.monotonic() + 5

    def bounded_poll():
        if time.monotonic() > deadline:
            raise TimeoutError("fixture did not reach cancellation readiness")

    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    result = supervisor.run(workspace, "", execution_id="exec1", launch_id="cancel",
                            stop_request=stop, owner_poll=bounded_poll)
    assert result.interruption_kind == "operator_abort" and result.worker_group_retired
    assert result.transport_error is None and not result.egress_ok
    _settle(sinks[0])
    row, = sinks[0].store.attempts(execution="exec1")
    assert row["outcome"] == "operator_abort" and row["returncode"] != 0
    assert row["ended"] is not None and row["report_status"] is None
    assert row["partial"] == 0 and row["report_valid"] == 0


def test_missing_identity_is_explicit_and_untrusted_fields_are_not_retained(tmp_path):
    sink = AttemptTelemetry(TelemetryStore(tmp_path / "t.sqlite3"), project="p",
                            ticket="t", execution="e", launch="l", generation=None,
                            model=None)
    decoder = OpenCodeDecoder()
    event = decoder.decode(json.dumps(_event(
        "step_finish", "finish", tokens={"input": -1, "output": False,
        "reasoning": 0, "cache": {"read": "secret"}}, model="SECRET_MODEL",
        provider="SECRET_PROVIDER", cost="SECRET_COST")).encode())
    sink.observe(event.identity.session_id, event.telemetry)
    sink.observe(None, ToolFact(None, "bash", "completed", None, None))
    sink.closed.set()
    _settle(sink)
    row, = sink.store.attempts(execution="e")
    assert row["identity_missing"] == 1 and row["partial"] == 1
    step, = sink.store.steps("l")
    assert (step["input"], step["output"], step["reasoning"], step["cost"]) == (
        None, None, 0, None)
    assert sink.store.tools("l") == ()
    assert row["observed_model"] is row["observed_provider"] is None


def test_inert_collection_overhead(tmp_path, capsys):
    """Retained inert measurement with no providers or timing thresholds."""
    raw = [json.dumps(event).encode() for event in _sequence()] * 50
    decoder = OpenCodeDecoder()
    start = time.perf_counter()
    for event in raw:
        decoder.decode(event)
    baseline = time.perf_counter() - start
    sink = AttemptTelemetry(TelemetryStore(tmp_path / "t.sqlite3"), project="p",
                            ticket="t", execution="e", launch="l", generation=None,
                            model="openai/m", capacity=1024)
    start = time.perf_counter()
    for event in raw:
        decoded = decoder.decode(event)
        sink.observe(decoded.identity.session_id, decoded.telemetry)
    collection = time.perf_counter() - start
    sink.finish(WorkerRunResult(0, None, None, None, return_observed=True))
    _settle(sink)
    persisted = time.perf_counter() - start
    assert sink.lost == sink.write_failures == 0
    with capsys.disabled():
        print(f"telemetry inert events={len(raw)} decode_ms={baseline * 1000:.3f} "
              f"decode_enqueue_ms={collection * 1000:.3f} "
              f"through_sqlite_ms={persisted * 1000:.3f}")
