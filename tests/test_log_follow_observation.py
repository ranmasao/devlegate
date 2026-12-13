# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Bounded real traces and observation-cadence/recovery regressions."""

import errno
import json
import os
import select
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest
from service_harness import LiveService
from test_log_reader import (
    _WORKFLOW,
    _admit_log,
    _commit_reports,
    _git,
    _move,
    _report,
    _ticket,
)

import devlegate.log_reader as reader
from devlegate.cli import main
from devlegate.runtime_store import SQLiteRuntimeStore


@pytest.mark.parametrize("owner", [False, True])
def test_real_follower_trace(tmp_path, monkeypatch, capsys, request, owner):
    """Measure the whole public follower, excluding fixture producer effects."""
    engine, _, server = request.getfixturevalue("running_server")
    state, control, key = (
        engine.state_dir, engine.control_worktree, engine._state_key,
    )
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "--env", str(engine.env_file), "logs", "ticket", "T-1",
        "--follow", "--all", "--suppress-markers",
    ])
    if not owner:
        server.stop()
        engine, server = None, None
    for digit in "ab":
        _report(control, digit * 32, "T-1")
        _commit_reports(control)
    log = _admit_log(state, "c" * 32, key)
    for digit in "abc":
        (log.parent / (digit * 32 + ".log")).write_text(digit + "\n")
    if engine is not None:
        engine._observe_workflow_index(_git(control, "rev-parse", "HEAD"))
    effects = Counter()
    original_popen, original_connect = subprocess.Popen, sqlite3.connect
    original_open, original_parse = Path.open, reader.ExecutionReport.from_dict
    original_request, original_tree = reader.request, reader._tree
    original_history = reader.history_changes
    measuring = True

    def popen(args, *a, **kw):
        if measuring and args[0] == "git":
            effects["git"] += 1
            if stage == "outage":
                raise FileNotFoundError(errno.ENOENT, "injected launch outage", "git")
        return original_popen(args, *a, **kw)

    def connect(*a, **kw):
        connection = original_connect(*a, **kw)
        if measuring:
            effects["connections"] += 1
            def statement(sql):
                effects["statements"] += 1
                if sql.lstrip().upper().startswith("SELECT"):
                    effects["selects"] += 1
                if sql.lstrip().upper().startswith("PRAGMA"):
                    effects["pragmas"] += 1
            connection.set_trace_callback(statement)
        return connection

    def opened(path, *a, **kw):
        if measuring and path.parent == log.parent:
            effects["log_opens"] += 1
        return original_open(path, *a, **kw)

    def parse(value):
        if measuring:
            effects["parses"] += 1
        return original_parse(value)

    def ipc(*a, **kw):
        effects["ipc"] += 1
        return original_request(*a, **kw)

    def tree(*a, **kw):
        effects["inventories"] += 1
        return original_tree(*a, **kw)

    def history(*a, **kw):
        effects["histories"] += 1
        return original_history(*a, **kw)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(sqlite3, "connect", connect)
    monkeypatch.setattr(Path, "open", opened)
    monkeypatch.setattr(reader.ExecutionReport, "from_dict", parse)
    monkeypatch.setattr(reader, "request", ipc)
    monkeypatch.setattr(reader, "_tree", tree)
    monkeypatch.setattr(reader, "history_changes", history)
    samples, output, diagnostics = [], [], []
    stage, started, previous = "startup", time.monotonic(), Counter()
    appended = 0
    pending_bytes, byte_latencies = {}, []
    transition_started, transition_latencies = None, []

    def advance(seconds):
        nonlocal measuring, stage, started, previous, appended, server
        nonlocal transition_started
        captured = capsys.readouterr()
        output.append(captured.out)
        diagnostics.append(captured.err)
        now = time.monotonic()
        for record in tuple(pending_bytes):
            if record in captured.out:
                byte_latencies.append(now - pending_bytes.pop(record))
        if "next\n" in captured.out:
            transition_latencies.append(now - transition_started)
        elapsed = time.monotonic() - started
        if stage == "startup" or elapsed >= (4.4 if stage == "outage" else 2.2):
            samples.append({"stage": stage, "seconds": round(elapsed, 3),
                            "effects": dict(effects - previous)})
            previous = effects.copy()
            measuring = False
            if stage == "startup":
                stage = "active"
            elif stage == "active":
                SQLiteRuntimeStore(state, key).replace({"phase": "idle"})
                _move(control, "todo", "review")
                stage = "review-transition"
            elif stage == "review-transition":
                stage = "review"
            elif stage == "review":
                if server is not None:
                    server.stop()
                with original_open(log, "a") as stream:
                    stream.write("outage bytes\n")
                pending_bytes["outage bytes\n"] = time.monotonic()
                stage = "outage"
            elif stage == "outage":
                _admit_log(state, "d" * 32, key).write_text("next\n")
                if engine is not None:
                    from devlegate.ipc_server import UnixIPCServer

                    server = UnixIPCServer(engine, engine.ipc_socket_path)
                    server.start()
                    request.addfinalizer(server.stop)
                transition_started = time.monotonic()
                stage = "next-transition"
            elif stage == "next-transition":
                _report(control, "d" * 32, "T-1")
                _commit_reports(control)
                SQLiteRuntimeStore(state, key).replace({"phase": "idle"})
                stage = "report-transition"
            elif stage == "report-transition":
                _move(control, "review", "done")
                stage = "done-transition"
            if engine is not None:
                engine._observe_workflow_index(_git(control, "rev-parse", "HEAD"))
            started = time.monotonic()
            measuring = True
        if stage == "active" and appended < 5:
            measuring = False
            with original_open(log, "a") as stream:
                stream.write(f"append {appended}\n")
            pending_bytes[f"append {appended}\n"] = time.monotonic()
            appended += 1
            measuring = True
        assert time.monotonic() - started < 5
        time.sleep(seconds)

    monkeypatch.setattr(reader, "_sleep", advance)
    assert main() == 0
    output.append(capsys.readouterr().out)
    samples.append({"stage": stage, "seconds": round(time.monotonic() - started, 3),
                    "effects": dict(effects - previous)})
    assert "".join(output) == "a\nb\nc\n" + "".join(
        f"append {i}\n" for i in range(5)) + "outage bytes\nnext\n"
    assert "".join(diagnostics).count("log observation unavailable;") == 1
    assert not pending_bytes
    for sample in samples:
        if sample["stage"] in {"active", "review"}:
            assert sample["effects"].get("git", 0) <= (0 if owner else 2)
            assert sample["effects"].get("connections", 0) <= (4 if owner else 2)
    print(json.dumps({"samples": samples,
                      "max_byte_latency": round(max(byte_latencies), 3),
                      "next_execution_latency": [round(x, 3)
                                                 for x in transition_latencies]},
                     sort_keys=True))


@pytest.mark.parametrize("failure", ["git", "sqlite"])
@pytest.mark.parametrize("recover", [True, False])
def test_established_follower_observation_outage(
    tmp_path, monkeypatch, capsys, failure, recover,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    log = _admit_log(state, "a" * 32)
    log.write_text("initial\n")
    clock = 0.0
    producing = False
    attempts, reads, cursors = [], [], []
    popen, connect, init = (
        subprocess.Popen, SQLiteRuntimeStore._connect, reader._LogCursor.__init__,
    )

    def unavailable():
        return clock >= 1 and (not recover or clock < 6)

    def launch(args, *a, **kw):
        if not producing and args[0] == "git":
            attempts.append(clock)
            if failure == "git" and unavailable():
                raise FileNotFoundError(errno.ENOENT, "injected launch outage", "git")
        return popen(args, *a, **kw)

    def connection(self, **kw):
        if not producing:
            reads.append(clock)
            if failure == "sqlite" and unavailable():
                error = sqlite3.OperationalError("database is locked")
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
        return connect(self, **kw)

    def opened(self, *a):
        init(self, *a)
        cursors.append(self)

    def advance(seconds):
        nonlocal clock, producing
        before = int(round(clock * 10))
        clock = round(clock + seconds, 6)
        producing = True
        try:
            if before < 70:
                with log.open("a") as stream:
                    stream.write(f"record {before}\n")
            if before == 59 and recover:
                _admit_log(state, "b" * 32).write_text("replacement\n")
                # A required new coherent committed observation after recovery.
                _move(control, "todo", "review")
            if before == 79 and recover:
                _move(control, "review", "done")
        finally:
            producing = False
        assert clock < 70, "required observation failure must have a finite bound"

    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance)
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", connection)
    monkeypatch.setattr(reader._LogCursor, "__init__", opened)
    if recover:
        assert reader.follow_ticket(state, "key", control, "T-1", None,
                                    _WORKFLOW, markers=False, final_marker=True) == 0
    else:
        with pytest.raises(reader.LogReaderError, match="cannot determine completion"):
            reader.follow_ticket(state, "key", control, "T-1", None,
                                 _WORKFLOW, markers=False, final_marker=True)
    output = capsys.readouterr()
    expected_records = range(60 if recover else 70)
    # An outgoing log is drained at the exact handoff; bytes written to an
    # already retired file after that handoff are outside its producer contract.
    expected = "initial\n" + "".join(f"record {i}\n" for i in expected_records)
    assert output.out == expected + ("replacement\n" if recover else "")
    assert output.err.count("log observation unavailable;") == 1
    assert "retrying for up to 60s" in output.err
    assert len(cursors) == (2 if recover else 1)
    assert len([stamp for stamp in attempts if 1 <= stamp < 6]) == (
        2 if failure == "git" else 0)
    assert reads[:3] == [0, 2, 4]
    assert all(b - a >= 2 for a, b in zip(reads, reads[1:]))
    assert clock >= (8 if recover else 62)


def test_real_cli_follower_across_owner_process_restart(git_fixture):
    """Historical relation gaps and a new publication span two real owners."""
    config, control, state = (
        git_fixture[name] for name in ("config", "control", "state")
    )
    ticket = control / "kanban/backlog/T-1.md"
    ticket.write_text('---\n"type": "devlegate.ticket"\n"title": "Logs"\n---\nwork\n')
    _git(control, "add", "kanban")
    _git(control, "commit", "-qm", "Publish backlog ticket")
    for digit in "ab":
        _report(control, digit * 32, "T-1")
        _commit_reports(control)
    _git(control, "push", "origin", "HEAD:devlegate/control")
    service = LiveService(git_fixture["working"], config)
    key = service.locator.state_key
    for digit in "ab":
        path = reader.execution_log_path(state, key, digit * 32)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(digit + "\n")
    follower = None
    output = ""

    def received(text):
        nonlocal output
        deadline = time.monotonic() + 15
        while text not in output and time.monotonic() < deadline:
            if select.select([follower.stdout], [], [], 0.1)[0]:
                output += os.read(follower.stdout.fileno(), 65536).decode()
            assert follower.poll() is None, output
        assert text in output, output

    try:
        service.start().wait_ready()
        first = reader.request(service.locator.socket_path, "ping")["instance_id"]
        follower = service.start_cli("logs", "ticket", "T-1", "--follow", "--all",
                                     "--suppress-markers")
        received("a\nb\n")
        service.stop()
        assert follower.poll() is None
        service.start().wait_ready()
        second = reader.request(service.locator.socket_path, "ping")["instance_id"]
        assert first != second
        publisher = git_fixture["tmp"] / "log-publisher"
        _git(git_fixture["tmp"], "clone", "--branch", "devlegate/control",
             str(git_fixture["bare"]), str(publisher))
        _report(publisher, "c" * 32, "T-1")
        _commit_reports(publisher)
        reader.execution_log_path(state, key, "c" * 32).write_text("later\n")
        _git(publisher, "push", "origin", "HEAD:devlegate/control")
        received("later\n")
        _move(publisher, "backlog", "done")
        _git(publisher, "push", "origin", "HEAD:devlegate/control")
        rest, errors = follower.communicate(timeout=20)
        assert follower.returncode == 0, errors
        assert output + rest == "a\nb\nlater\n"
        assert errors == ""
    finally:
        if follower is not None and follower.poll() is None:
            follower.terminate()
            follower.communicate(timeout=5)
        service.stop()


def test_owner_observation_freshness_and_transport_fallback(
    running_server, monkeypatch,
):
    engine, _, _ = running_server
    control, state, key = engine.control_worktree, engine.state_dir, engine._state_key
    observer = reader._TicketControlObservation(control, "T-1", _WORKFLOW)
    observer.observe()
    engine._observe_workflow_index(_git(control, "rev-parse", "HEAD"))
    launches = []
    popen = subprocess.Popen

    def launch(args, *a, **kw):
        if args[0] == "git":
            launches.append(args)
        return popen(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", launch)

    def sample():
        return reader._observe_ticket_lifecycle(observer, state, key, "T-1")

    sample()
    assert not launches
    engine._mark_workflow_index_unknown()
    sample()
    assert len(launches) == 1
    engine._observe_workflow_index(observer.head)
    launches.clear()
    request = reader.request

    def unavailable(*a, **kw):
        raise reader.IPCClientError("service IPC unavailable: injected disconnect")

    monkeypatch.setattr(reader, "request", unavailable)
    sample()
    assert len(launches) == 1
    monkeypatch.setattr(reader, "request", request)
    sample()
    assert len(launches) == 1


def test_execution_follow_keeps_exact_cursor_during_sql_outage(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    log = _admit_log(state, "a" * 32)
    log.write_text("initial\n")
    clock = 0.0
    producing = False
    reads = []
    connect = SQLiteRuntimeStore._connect

    def connection(self, **kw):
        if not producing:
            reads.append(clock)
            if 1 <= clock < 6:
                error = sqlite3.OperationalError("database is locked")
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
        return connect(self, **kw)

    def advance(seconds):
        nonlocal clock, producing
        clock = round(clock + seconds, 6)
        if clock == 1:
            with log.open("a") as stream:
                stream.write("during outage\n")
        if clock == 6:
            producing = True
            try:
                _report(control, "a" * 32, "T-1")
                _admit_log(state, "b" * 32).write_text("unrelated successor\n")
            finally:
                producing = False
        assert clock < 7

    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", connection)
    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader.time, "sleep", advance)
    assert reader.follow_execution(state, "key", control, "a" * 32, None,
                                   ticket_id="T-1") == 0
    captured = capsys.readouterr()
    assert captured.out == "initial\nduring outage\n"
    assert captured.err.count("log observation unavailable;") == 1
    assert reads == [0, 2, 4]
