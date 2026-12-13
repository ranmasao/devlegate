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
    _admit_execution,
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
                if sql.lstrip().upper().startswith(("SELECT", "WITH")):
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
                # Both reportless attempts depart between lifecycle samples.
                _admit_log(state, "e" * 32, key).write_text("intermediate one\n")
                _admit_log(state, "f" * 32, key).write_text("intermediate two\n")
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
        f"append {i}\n" for i in range(5)
    ) + "outage bytes\nintermediate one\nintermediate two\nnext\n"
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
    routine = reads[:-1] if recover else reads
    assert all(b - a >= 2 for a, b in zip(routine, routine[1:]))
    if recover:
        assert reads[-2:] == [8, 8]  # Terminal-boundary revalidation only.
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


@pytest.mark.parametrize("failure", [None, "git", "sqlite"])
@pytest.mark.parametrize("reset", [False, True])
def test_unsampled_admissions_preserve_order_and_delayed_logs(
    tmp_path, monkeypatch, capsys, failure, reset,
):
    """All producer transitions occur without a follower observation between them."""
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    store = SQLiteRuntimeStore(state, "key")
    # Prior reportless history must not be replayed by a tail continuation.
    _admit_log(state, "f" * 32).write_text("prior history\n")
    old = _admit_log(state, "a" * 32)
    old.write_text("omit initial tail\n")
    clock, producing = 0.0, False
    launches, reads, opens = [], [], []
    popen, connect, opened = subprocess.Popen, sqlite3.connect, Path.open

    def launch(args, *a, **kw):
        if not producing and args[0] == "git":
            launches.append(clock)
            if failure == "git" and 1 <= clock < 6:
                raise FileNotFoundError(errno.ENOENT, "injected outage", "git")
        return popen(args, *a, **kw)

    def connection(*a, **kw):
        if not producing:
            reads.append(clock)
            if failure == "sqlite" and 1 <= clock < 6:
                error = sqlite3.OperationalError("database is locked")
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
        return connect(*a, **kw)

    def opening(path, *a, **kw):
        if not producing and path.parent == old.parent:
            opens.append(path.stem)
        return opened(path, *a, **kw)

    def advance(seconds):
        nonlocal clock, producing
        clock = round(clock + seconds, 6)
        producing = True
        try:
            if clock == 1:
                with old.open("a") as stream:
                    stream.write("outgoing final\n")
                _admit_log(state, "b" * 32)  # Delayed, reportless intermediate log.
                _admit_log(state, "c" * 32).write_text("reportless\n")
                if reset:
                    store.settle({"phase": "idle"}, ("c" * 32,),
                                 expected_revision=store.observe()[1])
                _admit_log(state, "d" * 32).write_text("reported\n")
                _report(control, "d" * 32, "T-1")
                _commit_reports(control)
                _admit_log(state, "e" * 32).write_text("current\n")
                # Arbitrary existing files never establish attribution.
                path = reader.execution_log_path(state, "key", "9" * 32)
                path.write_text("guessed\n")
            if clock == 7:
                path = reader.execution_log_path(state, "key", "b" * 32)
                path.write_text("delayed\n")
            if clock == 9:
                store.replace({"phase": "idle"})
                _move(control, "todo", "done")
        finally:
            producing = False
        assert clock <= 11

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(sqlite3, "connect", connection)
    monkeypatch.setattr(Path, "open", opening)
    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance)
    assert reader.follow_ticket(state, "key", control, "T-1", 0, _WORKFLOW,
                                markers=False, final_marker=True) == 0
    captured = capsys.readouterr()
    assert captured.out == "outgoing final\ndelayed\nreportless\nreported\ncurrent\n"
    assert captured.err.count("log observation unavailable;") == int(
        failure is not None)
    assert opens == [digit * 32 for digit in "abcde"]
    assert reads == [0, 2, 4, 6, 8, 10, 10]  # Final read closes SQL/control race.
    assert all(stamp % 2 == 0 for stamp in launches)


@pytest.mark.parametrize("failure", ["git", "sqlite"])
@pytest.mark.parametrize("recover", [True, False])
def test_resolved_empty_ticket_recovers_before_first_admission(
    tmp_path, monkeypatch, capsys, failure, recover,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "backlog")
    SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})
    clock, producing = 0.0, False
    popen, connect = subprocess.Popen, sqlite3.connect

    def launch(args, *a, **kw):
        if (not producing and args[0] == "git" and failure == "git"
                and clock >= 1 and (not recover or clock < 6)):
            raise FileNotFoundError(errno.ENOENT, "injected outage", "git")
        return popen(args, *a, **kw)

    def connection(*a, **kw):
        if (not producing and failure == "sqlite" and clock >= 1
                and (not recover or clock < 6)):
            error = sqlite3.OperationalError("database is locked")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error
        return connect(*a, **kw)

    def advance(seconds):
        nonlocal clock, producing
        clock = round(clock + seconds, 6)
        producing = True
        try:
            if clock == 5 and recover:
                _admit_log(state, "a" * 32).write_text("first log\n")
            if clock == 7 and recover:
                _move(control, "backlog", "abandoned")
        finally:
            producing = False
        assert clock < 65

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(sqlite3, "connect", connection)
    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance)
    if recover:
        assert reader.follow_ticket(state, "key", control, "T-1", None,
                                    _WORKFLOW, final_marker=True) == 0
    else:
        with pytest.raises(reader.LogReaderError, match="cannot determine completion"):
            reader.follow_ticket(state, "key", control, "T-1", None,
                                 _WORKFLOW, final_marker=True)
    captured = capsys.readouterr()
    assert captured.err.count("log observation unavailable;") == 1
    assert ("first log\n" in captured.out) == recover
    assert ("ticket T-1: abandoned" in captured.out) == recover


def test_unsampled_cycles_without_order_refuse_truthfully(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    _admit_log(state, "a" * 32).write_text("initial\n")
    store = SQLiteRuntimeStore(state, "key")
    clock = 0.0

    def advance(seconds):
        nonlocal clock
        clock = round(clock + seconds, 6)
        if clock == 1:
            for digit in "ab":
                store.settle({"phase": "idle"}, (digit * 32,),
                             expected_revision=store.observe()[1])
                _admit_log(state, chr(ord(digit) + 1) * 32).write_text("unordered\n")
        assert clock <= 2

    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance)
    with pytest.raises(reader.LogReaderError, match="unsampled admission cycles"):
        reader.follow_ticket(state, "key", control, "T-1", None, _WORKFLOW,
                             markers=False, final_marker=True)
    assert capsys.readouterr().out == "initial\n"


def test_unsampled_cycles_ordered_by_distinct_committed_boundaries(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    _admit_log(state, "a" * 32).write_text("initial\n")
    store = SQLiteRuntimeStore(state, "key")
    clock = 0.0

    def advance(seconds):
        nonlocal clock
        clock = round(clock + seconds, 6)
        if clock == 1:
            for before, after in (("a", "f"), ("f", "b")):
                store.settle({"phase": "idle"}, (before * 32,),
                             expected_revision=store.observe()[1])
                _git(control, "commit", "--allow-empty", "-qm", "Cycle boundary")
                _admit_execution(state, after * 32, "T-1",
                                 admitted_control=_git(control, "rev-parse", "HEAD"))
                reader.execution_log_path(state, "key", after * 32).write_text(
                    after + "\n")
        if clock == 3:
            _move(control, "todo", "done")
        assert clock <= 4

    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance)
    assert reader.follow_ticket(state, "key", control, "T-1", None,
                                _WORKFLOW, markers=False) == 0
    assert capsys.readouterr().out == "initial\nf\nb\n"


@pytest.mark.parametrize("attached", ["before", "during"])
@pytest.mark.parametrize("straddle", [False, True])
def test_real_pre_worker_reset_without_log(
    tmp_path, monkeypatch, capsys, attached, straddle,
):
    from _control_support import Devlegate, control_fixture, invoke
    from runtime_helpers import run_test_iteration

    from devlegate.ticket_reset import admit, advance
    from devlegate.worker_egress import WorkerClaim, WorkerRunResult

    repo, config, state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    prepare = owner._prepare_execution_workspace
    clock = 0.0
    missing = None

    class BeforePreparation(Exception):
        pass

    def interrupt(_plan):
        prepare(_plan)
        raise BeforePreparation

    def admit_pending():
        nonlocal missing
        monkeypatch.setattr(owner, "_prepare_execution_workspace", interrupt)
        with pytest.raises(BeforePreparation):
            run_test_iteration(owner)
        assert owner._state["phase"] == "agent_pending"
        missing = owner._state["execution_id"]
        assert owner._state.get("execution_stage") is None
        assert not reader.execution_log_path(state, owner._state_key, missing).exists()
        monkeypatch.setattr(owner, "_prepare_execution_workspace", prepare)

    if attached == "during":
        admit_pending()

    def worker(workspace, _prompt, **kwargs):
        path = reader.execution_log_path(
            state, owner._state_key, kwargs["execution_id"],
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("later worker bytes\n")
        (workspace.path / "implementation.txt").write_text("implemented\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "implemented", (), ()),
                               None)

    monkeypatch.setattr(owner._workers, "run", worker)

    def produce():
        if attached == "before":
            admit_pending()
        admit(owner, "T-1")
        advance(owner)
        assert owner._runtime_store.open_cycle("T-1") is None
        assert run_test_iteration(owner) == 0
        assert owner._state["execution_id"] != missing

    observe = reader._TicketControlObservation.observe
    transitioned = False

    def sample(self):
        nonlocal transitioned
        if straddle and not transitioned and (attached == "during" or clock >= 2):
            transitioned = True
            produce()
            _move(owner.control_worktree, "review", "abandoned")
        return observe(self)

    monkeypatch.setattr(reader._TicketControlObservation, "observe", sample)

    def advance_clock(seconds):
        nonlocal clock
        clock = round(clock + seconds, 6)
        if clock == 1 and not straddle:
            produce()
        if clock == 13 and not straddle:
            captured = capsys.readouterr()
            output.append(captured.out)
            errors.append(captured.err)
            assert "later worker bytes\n" in captured.out
            assert owner._state["phase"] == "idle"
        if clock == 15 and not straddle:
            # Canonical operator workflow publication after the completed report.
            _move(owner.control_worktree, "review", "abandoned")
        assert clock <= 16

    output, errors = [], []
    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance_clock)
    assert reader.follow_ticket(state, owner._state_key, owner.control_worktree,
                                "T-1", None, owner._workflow_paths(),
                                final_marker=True) == 0
    captured = capsys.readouterr()
    text = "".join(output) + captured.out
    diagnostic = "".join(errors) + captured.err
    assert text.count("later worker bytes\n") == 1
    assert missing not in text
    assert "ticket T-1: abandoned" in text
    assert diagnostic.count("no log observed for departed reportless admission") == 1
    assert "without an execution conclusion" in diagnostic
    assert not reader.execution_log_path(state, owner._state_key, missing).exists()


@pytest.mark.parametrize("initial", [False, True])
def test_terminal_control_sample_revalidates_runtime(
    tmp_path, monkeypatch, capsys, initial,
):
    """The owner publishes after admissions, between follower SQL and control."""
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    _admit_log(state, "a" * 32).write_text("first\n")
    store = SQLiteRuntimeStore(state, "key")
    clock, transitioned = 0.0, False
    observe = reader._TicketControlObservation.observe

    def sample(self):
        nonlocal transitioned
        if not transitioned and (initial or clock >= 2):
            transitioned = True
            # Same-cycle producer order is admitted b, admitted c, then report
            # publication and settlement, before canonical workflow terminality.
            _admit_log(state, "b" * 32).write_text("intermediate reportless\n")
            _admit_log(state, "c" * 32).write_text("completed\n")
            _report(control, "c" * 32, "T-1")
            _commit_reports(control)
            store.settle({"phase": "idle"}, ("c" * 32,),
                         expected_revision=store.observe()[1])
            _move(control, "todo", "abandoned")
        return observe(self)

    def advance(seconds):
        nonlocal clock
        clock = round(clock + seconds, 6)
        assert clock <= 6

    monkeypatch.setattr(reader._TicketControlObservation, "observe", sample)
    monkeypatch.setattr(reader, "_monotonic", lambda: clock)
    monkeypatch.setattr(reader, "_sleep", advance)
    assert reader.follow_ticket(state, "key", control, "T-1", None, _WORKFLOW,
                                markers=False, final_marker=True) == 0
    assert capsys.readouterr().out == "first\nintermediate reportless\ncompleted\n"
