# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from devlegate.log_reader import (
    LogReaderError,
    _LogCursor,
    execution_id,
    execution_log,
    follow_execution,
    follow_ticket,
    journal_command,
    service_unit,
    stream_journal,
    ticket_log,
)
from devlegate.operational_log import execution_log_path
from devlegate.runtime_store import (
    AdmissionRequest,
    ResourceAuthorization,
    SQLiteRuntimeStore,
)


@pytest.fixture(autouse=True)
def lifecycle_gates(monkeypatch):
    """Existing step-based tests gate lifecycle observations, not wall time.

    Byte/lifecycle cadence and elapsed-time costs are proved independently in
    test_log_follow_observation.py.
    """
    import itertools

    ticks = itertools.count(0, 3)
    monkeypatch.setattr("devlegate.log_reader._monotonic", lambda: next(ticks))


def _admit_execution(
    state, execution, ticket="ticket", key="key", *, admitted_control="a" * 40,
):
    store = SQLiteRuntimeStore(state, key)
    store.probe()
    cycle = store.open_cycle(ticket)
    _, revision = store.observe()
    import hashlib

    generation = hashlib.sha256(execution.encode()).hexdigest()
    current = [s for s in store.live_resources_for_ticket(ticket)
               if store.custody(s.authorization.generation)[0] == "current"]
    predecessor = (current[0].authorization.generation if current
                   and current[0].authorization.generation != generation else None)
    store.admit(
        {"phase": "agent_running", "execution_id": execution,
         "execution_resource_generation": generation},
        AdmissionRequest(
            execution, ticket, admitted_control, "b" * 40, "c" * 40,
            cycle_id=cycle.cycle_id if cycle is not None else None,
        ), expected_revision=revision,
        resource=ResourceAuthorization(
            generation, execution, ticket, "c" * 40, "/repo/.git", "/work/ticket",
            "refs/heads/work/ticket", "origin", "/remote.git", "refs/heads/work/ticket",
            None, None, False, predecessor_generation=predecessor,
        ),
    )
    # Model the completed native effect boundary; logs do not themselves grant
    # current custody, and chronology is independent of exclusive ownership.
    if store.custody(generation)[0] != "current":
        store.settle_custody(generation, "c" * 40, predecessor=predecessor,
                             expected_revision=store.observe()[1])


def _report(control: Path, execution: str, ticket: str = "ticket") -> None:
    payload = {
        "schema": "devlegate.execution-report.v1",
        "execution_id": execution,
        "ticket_id": ticket,
        "code_base_head": "a" * 40,
        "control_head": "b" * 40,
        "execution_branch": "devlegate/execution/ticket/" + execution,
        "execution_path": str(control / "worktrees" / ticket),
        "workspace_head": None,
        "process_returncode": 1,
        "transport_error": None,
        "transport_ok": True,
        "egress_error": None,
        "egress_ok": False,
        "worker_claim": None,
        "conclusion": "failed",
        "questions": [],
        "remaining": [],
        "reason": "worker exited with status 1",
    }
    root = control / "executions" / ticket
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{execution}.json").write_text(json.dumps(payload))


def _ticket(control: Path, ticket: str, state: str) -> None:
    path = control / "kanban" / state / f"{ticket}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ticket)
    _commit_ticket_state(control)


def _commit_ticket_state(control):
    if not (control / ".git").exists():
        _git(control, "init", "-q")
    _git(control, "add", "-A", "kanban")
    _git(control, "commit", "-qm", "Publish ticket state")


def _commit_reports(control: Path) -> None:
    if not (control / ".git").exists():
        subprocess.run(["git", "init", "-q", str(control)], check=True)
    subprocess.run(["git", "-C", str(control), "add", "executions"], check=True)
    subprocess.run(
        ["git", "-C", str(control), "-c", "user.name=Test", "-c",
         "user.email=test@example.com", "commit", "-qm", "Publish execution"],
        check=True,
    )


def _git(control, *args):
    return subprocess.run(
        ["git", "-C", str(control), "-c", "user.name=Test", "-c",
         "user.email=test@example.com", *args],
        check=True, text=True, capture_output=True,
    ).stdout.strip()


def test_execution_prefix_requires_unique_report(tmp_path):
    control = tmp_path / "control"
    _report(control, "a" * 32)
    assert execution_id(control, "a" * 8) == "a" * 32
    with pytest.raises(LogReaderError, match="not found"):
        execution_id(control, "b" * 8)


def test_execution_prefix_ignores_unrelated_malformed_report(tmp_path):
    control = tmp_path / "control"
    requested = "a" * 32
    _report(control, requested)
    unrelated = control / "executions" / "other-ticket"
    unrelated.mkdir(parents=True)
    (unrelated / ("b" * 32 + ".json")).write_text("not json")

    assert execution_id(control, "a" * 8) == requested


def test_execution_prefix_rejects_malformed_requested_report(tmp_path):
    control = tmp_path / "control"
    requested = "a" * 32
    path = control / "executions" / "ticket" / f"{requested}.json"
    path.parent.mkdir(parents=True)
    path.write_text("not json")

    with pytest.raises(LogReaderError, match="cannot read execution report"):
        execution_id(control, "a" * 8)


def test_execution_prefix_rejects_ambiguity(tmp_path):
    control = tmp_path / "control"
    _report(control, "a" * 31 + "1", ticket="one")
    _report(control, "a" * 31 + "2", ticket="two")
    with pytest.raises(LogReaderError, match="ambiguous") as error:
        execution_id(control, "a" * 31)
    assert "a" * 31 + "1" in str(error.value)
    assert "a" * 31 + "2" in str(error.value)


def test_active_execution_resolves_before_report(tmp_path):
    state = tmp_path / "state"
    control = tmp_path / "control"
    identifier = "a" * 32
    _admit_execution(state, identifier)
    path = execution_log_path(state, "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("active\n")

    resolved, content = execution_log(state, "key", control, "a" * 8, 10)

    assert resolved == identifier
    assert list(content) == ["active\n"]

    _report(control, identifier)
    SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})
    resolved, content = execution_log(state, "key", control, "a" * 8, 10)
    assert resolved == identifier
    assert list(content) == ["active\n"]


def test_active_and_historical_prefixes_are_ambiguous(tmp_path):
    state = tmp_path / "state"
    control = tmp_path / "control"
    current = "a" * 31 + "1"
    historical = "a" * 31 + "2"
    _admit_execution(state, current)
    _report(control, historical, ticket="historical")

    with pytest.raises(LogReaderError, match="ambiguous"):
        execution_id(control, "a" * 31, state_dir=state, state_key="key")


def test_unproven_log_filename_does_not_resolve(tmp_path):
    state = tmp_path / "state"
    path = execution_log_path(state, "key", "a" * 32)
    path.parent.mkdir(parents=True)
    path.write_text("untrusted\n")

    with pytest.raises(LogReaderError, match="not found"):
        execution_log(state, "key", tmp_path / "control", "a" * 8, 10)


@pytest.mark.parametrize("selector", ["", "A" * 8, "../secret", "g" * 8])
def test_execution_prefix_rejects_invalid_selectors(tmp_path, selector):
    with pytest.raises(LogReaderError, match="lowercase hexadecimal"):
        execution_id(tmp_path / "control", selector)


def test_execution_log_returns_bounded_tail(tmp_path):
    state = tmp_path / "state"
    control = tmp_path / "control"
    identifier = "a" * 32
    _report(control, identifier)
    path = execution_log_path(state, "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("one\ntwo\nthree\n")
    resolved, content = execution_log(state, "key", control, identifier, 2)
    assert resolved == identifier
    assert list(content) == ["two\n", "three\n"]


def test_execution_log_accepts_zero_lines(tmp_path):
    identifier = "a" * 32
    control = tmp_path / "control"
    _report(control, identifier)
    path = execution_log_path(tmp_path / "state", "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("one\ntwo\n")
    resolved, content = execution_log(tmp_path / "state", "key", control, identifier, 0)
    assert resolved == identifier
    assert list(content) == []


def test_execution_log_rejects_negative_lines(tmp_path):
    identifier = "a" * 32
    control = tmp_path / "control"
    _report(control, identifier)
    with pytest.raises(LogReaderError, match="non-negative integer"):
        execution_log(tmp_path / "state", "key", control, identifier, -1)


def test_execution_log_tail_does_not_read_whole_file(tmp_path, monkeypatch):
    identifier = "a" * 32
    control = tmp_path / "control"
    _report(control, identifier)
    path = execution_log_path(tmp_path / "state", "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("old\n" * 100_000 + "last\n")
    original_read_text = Path.read_text

    def guarded_read_text(candidate, *args, **kwargs):
        if candidate == path:
            raise AssertionError("execution log must not use read_text")
        return original_read_text(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read_text)
    _, content = execution_log(tmp_path / "state", "key", control, identifier, 1)
    assert list(content) == ["last\n"]


def test_execution_log_tail_supports_missing_final_newline(tmp_path):
    identifier = "a" * 32
    control = tmp_path / "control"
    _report(control, identifier)
    path = execution_log_path(tmp_path / "state", "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("one\ntwo")
    _, content = execution_log(tmp_path / "state", "key", control, identifier, 1)
    assert list(content) == ["two"]


def test_log_cursor_reads_append_during_tail_assembly_once(tmp_path, monkeypatch):
    path = tmp_path / "execution.log"
    path.write_text("old\n")
    original_open = Path.open
    appended = False

    class ReadingHandle:
        def __init__(self, handle):
            self.handle = handle

        def read(self, *args, **kwargs):
            nonlocal appended
            content = self.handle.read(*args, **kwargs)
            if not appended and content:
                appended = True
                with original_open(path, "ab") as output:
                    output.write(b"new\n")
            return content

        def __getattr__(self, name):
            return getattr(self.handle, name)

    def open_with_append(candidate, *args, **kwargs):
        handle = original_open(candidate, *args, **kwargs)
        if candidate == path:
            return ReadingHandle(handle)
        return handle

    monkeypatch.setattr(Path, "open", open_with_append)
    cursor = _LogCursor(path, 1)
    try:
        assert cursor.initial == ("old\n",)
        assert cursor.read_available() == ("new\n",)
        assert cursor.read_available() == ()
    finally:
        cursor.close()


def test_execution_log_reports_missing_file(tmp_path):
    identifier = "a" * 32
    control = tmp_path / "control"
    _report(control, identifier)
    with pytest.raises(LogReaderError, match="execution log not found"):
        execution_log(tmp_path / "state", "key", control, identifier, 1)


def test_service_unit_uses_persisted_authority(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "key")
    store.establish_systemd_authority(
        unit_name="persisted.service",
        state_key="key",
        env_file=tmp_path / ".env",
        repository=tmp_path,
    )
    assert service_unit(tmp_path, "key") == "persisted.service"


def test_service_unit_requires_authority(tmp_path):
    with pytest.raises(LogReaderError, match="no persisted"):
        service_unit(tmp_path, "key")


def test_journal_command_is_source_specific():
    assert journal_command("devlegate-key.service", 7, False) == [
        "journalctl",
        "--user-unit",
        "devlegate-key.service",
        "--no-pager",
        "--lines",
        "7",
    ]


def test_journal_command_accepts_zero_lines():
    assert journal_command("persisted.service", 0, False)[-2:] == ["--lines", "0"]


def test_journal_command_rejects_negative_lines():
    with pytest.raises(LogReaderError, match="non-negative integer"):
        journal_command("persisted.service", -1, False)


def test_journal_command_binds_follow_and_lines():
    command = journal_command("persisted.service", 4, True)
    assert command[-3:] == ["--lines", "4", "--follow"]
    assert "--follow" in command
    assert "--lines" in command


def test_journal_failure_is_reported():
    def runner(*_args, **_kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="journal unavailable")

    with pytest.raises(LogReaderError, match="journal unavailable"):
        stream_journal("persisted.service", 10, False, runner=runner)


def test_journal_follow_binds_unit_and_lines(monkeypatch, capsys):
    calls = []

    class Process:
        stdout = iter(("record\n",))

        def wait(self):
            return 0

        def terminate(self):
            raise AssertionError("process should not be terminated")

    def popen(command, **_kwargs):
        calls.append(command)
        return Process()

    monkeypatch.setattr("devlegate.log_reader.subprocess.Popen", popen)
    assert stream_journal("persisted.service", 4, True) == 0
    assert calls == [journal_command("persisted.service", 4, True)]
    assert capsys.readouterr().out == "record\n"


def test_follow_remains_bound_to_resolved_execution(tmp_path, monkeypatch, capsys):
    identifier_a = "abc" + "1" * 29
    identifier_b = "abc" + "2" * 29
    control = tmp_path / "control"
    _report(control, identifier_a, ticket="one")
    state = tmp_path / "state"
    path_a = execution_log_path(state, "key", identifier_a)
    path_a.parent.mkdir(parents=True)
    path_a.write_text("a-before\n")
    selected = execution_id(control, "abc")

    _report(control, identifier_b, ticket="two")
    path_b = execution_log_path(state, "key", identifier_b)
    path_b.write_text("b-before\n")
    path_a.write_text("a-before\na-after\n")
    path_b.write_text("b-before\nb-after\n")

    monkeypatch.setattr("devlegate.log_reader.time.sleep", lambda _seconds: None)
    assert follow_execution(state, "key", control, selected, 1) == 0
    output = capsys.readouterr().out
    assert "a-after\n" in output
    assert "b-after\n" not in output


def test_execution_follow_drains_after_terminal_report(tmp_path, monkeypatch, capsys):
    identifier = "a" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _admit_execution(state, identifier)
    path = execution_log_path(state, "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("before\n")

    calls = 0

    def terminalize(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            path.write_text("before\nfinal\n")
            _report(control, identifier)
            SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})

    monkeypatch.setattr("devlegate.log_reader.time.sleep", terminalize)
    assert follow_execution(state, "key", control, identifier, 10) == 0
    assert capsys.readouterr().out == "before\nfinal\n"


def test_execution_follow_ignores_unrelated_invalid_report(
    tmp_path, monkeypatch, capsys
):
    identifier = "a" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _admit_execution(state, identifier)
    path = execution_log_path(state, "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("live\n")
    unrelated = control / "executions" / "old-ticket"
    unrelated.mkdir(parents=True)
    (unrelated / ("b" * 32 + ".json")).write_text("not json")

    def terminalize(_seconds):
        path.write_text("live\nfinished\n")
        _report(control, identifier, ticket="ticket")
        SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})
        monkeypatch.setattr("devlegate.log_reader.time.sleep", lambda _value: None)

    monkeypatch.setattr("devlegate.log_reader.time.sleep", terminalize)
    assert follow_execution(state, "key", control, identifier, 10) == 0
    assert capsys.readouterr().out == "live\nfinished\n"


def test_execution_follow_rejects_malformed_requested_report(tmp_path):
    identifier = "c" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    path = control / "executions" / "ticket" / f"{identifier}.json"
    path.parent.mkdir(parents=True)
    path.write_text("not json")
    log = execution_log_path(state, "key", identifier)
    log.parent.mkdir(parents=True)
    log.write_text("output\n")

    with pytest.raises(LogReaderError, match="cannot read execution report"):
        follow_execution(state, "key", control, identifier, 10)


def test_execution_follow_rejects_dangling_requested_report(tmp_path):
    identifier = "f" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    path = control / "executions" / "ticket" / f"{identifier}.json"
    path.parent.mkdir(parents=True)
    path.symlink_to(path.with_name("missing.json"))
    log = execution_log_path(state, "key", identifier)
    log.parent.mkdir(parents=True)
    log.write_text("output\n")

    with pytest.raises(LogReaderError, match="execution report path is a symlink"):
        follow_execution(state, "key", control, identifier, 10)


def test_execution_follow_rejects_dangling_report_root(tmp_path):
    identifier = "g" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    control.mkdir()
    (control / "executions").symlink_to(tmp_path / "missing-executions")
    log = execution_log_path(state, "key", identifier)
    log.parent.mkdir(parents=True)
    log.write_text("output\n")

    with pytest.raises(LogReaderError, match="execution report root is unsafe"):
        follow_execution(state, "key", control, identifier, 10)


def test_ticket_follow_ignores_unrelated_invalid_report(tmp_path, monkeypatch, capsys):
    identifier = "d" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _ticket(control, "T-1", "todo")
    _admit_execution(state, identifier, "T-1")
    log = execution_log_path(state, "key", identifier)
    log.parent.mkdir(parents=True)
    log.write_text("ticket\n")
    unrelated = control / "executions" / "old-ticket"
    unrelated.mkdir(parents=True)
    (unrelated / ("e" * 32 + ".json")).write_text("not json")
    calls = 0

    def advance(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            _report(control, identifier, ticket="T-1")
            _commit_reports(control)
            SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})
        elif calls == 2:
            _move(control, "todo", "done")

    (control / "kanban" / "done").mkdir(parents=True)
    monkeypatch.setattr("devlegate.log_reader._sleep", advance)
    assert (
        follow_ticket(
            state,
            "key",
            control,
            "T-1",
            10,
            {"todo": "kanban/todo", "done": "kanban/done"},
        )
        == 0
    )
    assert "ticket\n" in capsys.readouterr().out


def test_ticket_follow_does_not_replay_report_before_state_transition(
    tmp_path, monkeypatch, capsys
):
    first = "a" * 32
    second = "b" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _ticket(control, "T-1", "todo")
    _admit_execution(state, first, "T-1")
    first_path = execution_log_path(state, "key", first)
    first_path.parent.mkdir(parents=True)
    first_path.write_text("first\n")
    second_path = execution_log_path(state, "key", second)
    calls = 0

    def advance(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            first_path.write_text("first\nfinal\n")
            _report(control, first, ticket="T-1")
            _commit_reports(control)
        elif calls == 2:
            second_path.write_text("second\n")
            _admit_execution(state, second, "T-1")
        elif calls == 3:
            _report(control, second, ticket="T-1")
            _commit_reports(control)
        elif calls == 4:
            _move(control, "todo", "done")

    monkeypatch.setattr("devlegate.log_reader._sleep", advance)
    assert (
        follow_ticket(
            state,
            "key",
            control,
            "T-1",
            10,
            {"todo": "kanban/todo", "done": "kanban/done"},
        )
        == 0
    )
    output = capsys.readouterr().out
    assert output.count("first\n") == 1
    assert output.count("final\n") == 1
    assert output.count("second\n") == 1


def test_execution_follow_exits_for_already_terminal_execution(
    tmp_path, monkeypatch, capsys
):
    identifier = "d" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _report(control, identifier)
    path = execution_log_path(state, "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("complete\n")
    monkeypatch.setattr("devlegate.log_reader.time.sleep", lambda _seconds: None)

    assert follow_execution(state, "key", control, identifier, 10) == 0
    assert capsys.readouterr().out == "complete\n"


def test_execution_follow_ignores_leader_exit_before_terminal_report(
    tmp_path, monkeypatch, capsys
):
    identifier = "e" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _admit_execution(state, identifier)
    path = execution_log_path(state, "key", identifier)
    path.parent.mkdir(parents=True)
    path.write_text("leader\n")
    calls = 0

    def lifecycle(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})
        elif calls == 2:
            path.write_text("leader\nretired\n")
            _report(control, identifier)

    monkeypatch.setattr("devlegate.log_reader.time.sleep", lifecycle)
    assert follow_execution(state, "key", control, identifier, 10) == 0
    assert capsys.readouterr().out == "leader\nretired\n"


def test_execution_follow_does_not_switch_to_later_ticket_execution(
    tmp_path, monkeypatch, capsys
):
    first = "f" * 32
    second = "1" + "f" * 31
    state = tmp_path / "state"
    control = tmp_path / "control"
    _report(control, first, ticket="same-ticket")
    _report(control, second, ticket="same-ticket")
    first_path = execution_log_path(state, "key", first)
    second_path = execution_log_path(state, "key", second)
    first_path.parent.mkdir(parents=True)
    first_path.write_text("first\n")
    second_path.write_text("second\n")
    monkeypatch.setattr("devlegate.log_reader.time.sleep", lambda _seconds: None)

    assert follow_execution(state, "key", control, first, 10) == 0
    assert capsys.readouterr().out == "first\n"


def test_execution_follow_waits_for_delayed_log_creation(tmp_path, monkeypatch, capsys):
    identifier = "b" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _admit_execution(state, identifier)
    path = execution_log_path(state, "key", identifier)
    calls = 0

    def create_then_terminalize(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            path.parent.mkdir(parents=True)
            path.write_text("delayed\n")
        elif calls == 2:
            _report(control, identifier)
            SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})

    monkeypatch.setattr("devlegate.log_reader.time.sleep", create_then_terminalize)
    assert follow_execution(state, "key", control, identifier, 10) == 0
    assert capsys.readouterr().out == "delayed\n"


def test_execution_follow_zero_tail_includes_delayed_log(tmp_path, monkeypatch, capsys):
    identifier = "b" * 32
    state, control = tmp_path / "state", tmp_path / "control"
    _admit_execution(state, identifier)
    path = execution_log_path(state, "key", identifier)
    calls = 0

    def advance(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            path.parent.mkdir(parents=True)
            path.write_text("new\n")
        elif calls == 2:
            _report(control, identifier)

    monkeypatch.setattr("devlegate.log_reader.time.sleep", advance)
    assert follow_execution(state, "key", control, identifier, 0) == 0
    assert capsys.readouterr().out == "new\n"


def test_terminal_execution_without_log_fails_without_waiting(tmp_path, monkeypatch):
    identifier = "c" * 32
    state = tmp_path / "state"
    control = tmp_path / "control"
    _report(control, identifier)
    monkeypatch.setattr(
        "devlegate.log_reader.time.sleep",
        lambda _seconds: pytest.fail("terminal execution must not wait"),
    )

    with pytest.raises(LogReaderError, match="execution log not found"):
        follow_execution(state, "key", control, identifier, 10)


def test_ticket_log_without_history_is_empty(tmp_path):
    control = tmp_path / "control"
    state = tmp_path / "state"
    _ticket(control, "T-1", "todo")

    ticket, content = ticket_log(
        state, "key", control, "T-1", 10, {"todo": "kanban/todo"}
    )

    assert ticket == "T-1"
    assert tuple(content) == ()


def test_ticket_follow_waits_in_accepted_until_done(tmp_path, monkeypatch):
    control = tmp_path / "control"
    state = tmp_path / "state"
    _ticket(control, "T-1", "accepted")
    calls = 0

    def advance(_seconds):
        nonlocal calls
        calls += 1
        if calls == 2:
            _move(control, "accepted", "done")

    (control / "kanban" / "done").mkdir(parents=True)
    monkeypatch.setattr("devlegate.log_reader._sleep", advance)

    assert (
        follow_ticket(
            state,
            "key",
            control,
            "T-1",
            10,
            {"accepted": "kanban/accepted", "done": "kanban/done"},
        )
        == 0
    )
    assert calls == 2


def test_ticket_follow_idle_reuses_reports_and_detects_new_report(
    tmp_path, monkeypatch, capsys
):
    import devlegate.log_reader as reader

    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "accepted")
    first, second, new = "a" * 32, "b" * 32, "c" * 32
    for execution in (first, second):
        _report(control, execution, ticket="T-1")
        _commit_reports(control)
        path = execution_log_path(state, "key", execution)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(execution[0] + "\n")
    calls = {"reports": 0, "history": 0, "sleep": 0}
    original_blob, original_history = reader._blob, reader.history_changes

    def reports(*args):
        calls["reports"] += 1
        return original_blob(*args)

    def history(*args, **kwargs):
        calls["history"] += 1
        return original_history(*args, **kwargs)

    def advance(_seconds):
        calls["sleep"] += 1
        if calls["sleep"] == 4:
            assert calls["reports"] == 2
            assert calls["history"] == 1
            _report(control, new, ticket="T-1")
            _commit_reports(control)
            execution_log_path(state, "key", new).write_text("c\n")
        elif calls["sleep"] == 5:
            _move(control, "accepted", "done")

    monkeypatch.setattr(reader, "_blob", reports)
    monkeypatch.setattr(reader, "history_changes", history)
    monkeypatch.setattr(reader, "_sleep", advance)
    assert follow_ticket(state, "key", control, "T-1", 1,
                         {"accepted": "kanban/accepted", "done": "kanban/done"},
                         markers=False) == 0
    assert capsys.readouterr().out == "b\nc\n"
    assert calls["reports"] == 3
    assert calls["history"] == 2


@pytest.mark.parametrize("change", ["alter", "remove", "malformed", "inaccessible"])
def test_ticket_follow_rejects_changed_cached_evidence(tmp_path, monkeypatch, change):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "accepted")
    execution = "a" * 32
    _report(control, execution, ticket="T-1")
    _commit_reports(control)
    path = execution_log_path(state, "key", execution)
    path.parent.mkdir(parents=True)
    path.write_text("record\n")
    report = control / "executions" / "T-1" / f"{execution}.json"

    def advance():
        if change == "alter":
            report.write_text(report.read_text() + "\n")
        elif change == "remove":
            report.unlink()
        else:
            new = "b" * 32
            _report(control, new, ticket="T-1")
            new_report = report.with_name(f"{new}.json")
            if change == "malformed":
                new_report.write_text("not JSON")
            _commit_reports(control)
            if change == "inaccessible":
                oid = _git(control, "rev-parse", f"HEAD:executions/T-1/{new}.json")
                (control / ".git" / "objects" / oid[:2] / oid[2:]).unlink()
            return
        _git(control, "add", "-A", "executions")
        _git(control, "commit", "-qm", "Invalid history change")

    _poll_steps(monkeypatch, advance)
    message = (
        "evidence changed" if change in {"alter", "remove"}
        else "cannot read committed execution report"
    )
    with pytest.raises(LogReaderError, match=message):
        follow_ticket(state, "key", control, "T-1", 10,
                      {"accepted": "kanban/accepted"}, markers=False)


@pytest.mark.parametrize("history", ["ambiguous", "missing"])
def test_ticket_observation_revalidates_changed_git_history(tmp_path, history):
    from devlegate.log_reader import _TicketControlObservation

    control = tmp_path / "control"
    _ticket(control, "T-1", "todo")
    first, second = "a" * 32, "b" * 32
    _report(control, first, ticket="T-1")
    _commit_reports(control)
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(control), "-c", "user.name=Test", "-c",
             "user.email=test@example.com", *args],
            check=True, text=True, capture_output=True,
        ).stdout.strip()

    first_tree = git("rev-parse", "HEAD^{tree}")
    _report(control, second, ticket="T-1")
    _commit_reports(control)
    final_tree = git("rev-parse", "HEAD^{tree}")
    observation = _TicketControlObservation(control, "T-1", _WORKFLOW)
    assert [r.execution_id for r in observation.observe()[1]] == [first, second]
    tree = final_tree if history == "ambiguous" else first_tree
    new_head = git("commit-tree", tree, "-m", "rewritten history")
    git("update-ref", "HEAD", new_head)
    with pytest.raises(LogReaderError, match="execution chronology|evidence changed"):
        observation.observe()


@pytest.mark.parametrize(
    "lines, expected",
    [
        (3, "old-2\nold-3\nactive\n"),
        (0, ""),
        (None, "first\nold-1\nold-2\nold-3\nactive\n"),
    ],
)
def test_ticket_snapshot_follow_share_global_tail(
    tmp_path, monkeypatch, capsys, lines, expected
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    first, old, active = "f" * 32, "a" * 32, "b" * 32
    _report(control, first, ticket="T-1")
    _commit_reports(control)
    _report(control, old, ticket="T-1")
    _commit_reports(control)
    _admit_execution(state, active, "T-1")
    old_path = execution_log_path(state, "key", old)
    old_path.parent.mkdir(parents=True)
    first_path = execution_log_path(state, "key", first)
    first_path.write_text("first\n")
    old_path.write_text("old-1\nold-2\nold-3\n")
    os.utime(first_path, ns=(2_000_000_000, 2_000_000_000))
    os.utime(old_path, ns=(1_000_000_000, 1_000_000_000))
    active_path = execution_log_path(state, "key", active)
    active_path.write_text("active\n")
    paths = {"todo": "kanban/todo", "done": "kanban/done"}
    _, snapshot = ticket_log(state, "key", control, "T-1", lines, paths, markers=False)
    assert "".join(snapshot) == expected

    calls = 0
    def advance(_seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            active_path.write_text("active\nappend\n")
            _report(control, active, ticket="T-1")
        elif calls == 2:
            _move(control, "todo", "done")

    monkeypatch.setattr("devlegate.log_reader._sleep", advance)
    assert follow_ticket(state, "key", control, "T-1", lines, paths, markers=False) == 0
    assert capsys.readouterr().out == expected + "append\n"


def test_ticket_multiple_unpublished_reports_fail_closed(tmp_path):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    for execution in ("a" * 32, "b" * 32):
        _report(control, execution, ticket="T-1")
        path = execution_log_path(state, "key", execution)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("record\n")
    with pytest.raises(LogReaderError, match="execution chronology"):
        ticket_log(state, "key", control, "T-1", None, {"todo": "kanban/todo"})


@pytest.mark.parametrize("lines", [0, 2, None])
def test_execution_snapshot_follow_raw_parity(tmp_path, monkeypatch, capsys, lines):
    state, control = tmp_path / "state", tmp_path / "control"
    execution = "a" * 32
    _report(control, execution)
    path = execution_log_path(state, "key", execution)
    path.parent.mkdir(parents=True)
    path.write_text("one\ntwo\nthree\n")
    _, snapshot = execution_log(state, "key", control, execution, lines)
    monkeypatch.setattr("devlegate.log_reader.time.sleep", lambda _seconds: None)
    assert follow_execution(state, "key", control, execution, lines) == 0
    assert capsys.readouterr().out == "".join(snapshot)


@pytest.mark.parametrize(
    "source, identity", [("service", []), ("ticket", ["T-1"]), ("execution", ["a"])]
)
def test_log_parser_history_options(source, identity):
    from devlegate.cli import build_parser

    parser = build_parser()
    base = ["logs", source, *identity]
    assert parser.parse_args(base).lines is None
    assert parser.parse_args(base + ["--all", "-f"]).all
    assert parser.parse_args(base + ["-t", "0", "-f"]).lines == 0
    for options in (["--all", "--tail", "100"], ["--lines", "5"], ["-t", "-1"]):
        with pytest.raises(SystemExit):
            parser.parse_args(base + options)


def test_bound_execution_follow_does_not_enumerate_other_tickets(
    tmp_path, monkeypatch, capsys
):
    state, control = tmp_path / "state", tmp_path / "control"
    execution = "c" * 32
    _admit_execution(state, execution, "T-1")
    path = execution_log_path(state, "key", execution)
    path.parent.mkdir(parents=True)
    path.write_text("start\n")
    calls = 0

    def advance(_seconds):
        nonlocal calls
        calls += 1
        if calls == 3:
            _report(control, execution, ticket="T-1")

    monkeypatch.setattr("devlegate.log_reader.time.sleep", advance)
    monkeypatch.setattr(
        "devlegate.log_reader._report_candidates",
        lambda *_args: pytest.fail("bound follow must not enumerate tickets"),
    )
    assert follow_execution(state, "key", control, execution, 10, markers=True) == 0
    assert "failed" in capsys.readouterr().out


def test_resolved_follow_observation_is_bounded(tmp_path, monkeypatch, capsys):
    from devlegate import log_reader

    state, control = tmp_path / "state", tmp_path / "control"
    execution = "c" * 32
    _admit_execution(state, execution, "T-1")
    path = execution_log_path(state, "key", execution)
    path.parent.mkdir(parents=True)
    path.write_text("start\n")
    counts = {"loads": 0, "reports": 0, "scans": 0, "opens": 0}
    load, report = SQLiteRuntimeStore.observe_operation, log_reader._execution_report
    candidates, open_path = log_reader._report_candidates, Path.open

    def counted_load(store):
        counts["loads"] += 1
        return load(store)

    def counted_report(*args, **kwargs):
        counts["reports"] += 1
        return report(*args, **kwargs)

    def counted_candidates(*args, **kwargs):
        counts["scans"] += 1
        return candidates(*args, **kwargs)

    def counted_open(candidate, *args, **kwargs):
        if candidate == path:
            counts["opens"] += 1
        return open_path(candidate, *args, **kwargs)

    sleeps = 0

    def advance(_seconds):
        nonlocal sleeps
        sleeps += 1
        if sleeps == 3:
            _report(control, execution, ticket="T-1")

    monkeypatch.setattr(SQLiteRuntimeStore, "observe_operation", counted_load)
    monkeypatch.setattr(log_reader, "_execution_report", counted_report)
    monkeypatch.setattr(log_reader, "_report_candidates", counted_candidates)
    monkeypatch.setattr(Path, "open", counted_open)
    monkeypatch.setattr(log_reader.time, "sleep", advance)
    resolved, owner, _ = log_reader.resolve_execution(control, execution, state, "key")
    assert follow_execution(state, "key", control, resolved, 10, ticket_id=owner) == 0
    assert capsys.readouterr().out == "start\n"
    assert counts == {"loads": 4, "reports": 5, "scans": 0, "opens": 1}


def test_ticket_snapshot_marker_and_suppression(tmp_path):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "accepted")
    paths = {"accepted": "kanban/accepted"}
    _, marked = ticket_log(state, "key", control, "T-1", 0, paths, final_marker=True)
    assert "snapshot complete" in "".join(marked)
    assert "awaiting integration" in "".join(marked)
    _, raw = ticket_log(
        state, "key", control, "T-1", 0, paths, markers=False, final_marker=True
    )
    assert tuple(raw) == ()


@pytest.mark.parametrize(
    "state, detail",
    [("review", "awaiting review"), ("accepted", "awaiting integration"),
     ("done", "done (integrated)"), ("todo", "pending work or rework"),
     ("backlog", "backlog")],
)
def test_ticket_snapshot_marker_reports_workflow_state(tmp_path, state, detail):
    control = tmp_path / "control"
    _ticket(control, "T-1", state)
    _, content = ticket_log(
        tmp_path / "state", "key", control, "T-1", 0,
        {state: f"kanban/{state}"}, final_marker=True,
    )
    assert "snapshot complete" in "".join(content)
    assert detail in "".join(content)


def test_follow_interrupt_does_not_print_terminal_marker(tmp_path, monkeypatch, capsys):
    state, control = tmp_path / "state", tmp_path / "control"
    execution = "a" * 32
    _admit_execution(state, execution, "T-1")
    path = execution_log_path(state, "key", execution)
    path.parent.mkdir(parents=True)
    path.write_text("unfinished")

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr("devlegate.log_reader.time.sleep", interrupt)
    assert follow_execution(state, "key", control, execution, None, markers=True) == 130
    assert capsys.readouterr().out == "unfinished"


_WORKFLOW = {
    name: f"kanban/{name}"
    for name in ("backlog", "todo", "review", "accepted", "done", "abandoned")
}


def _move(control, before, after):
    destination = control / _WORKFLOW[after]
    destination.mkdir(parents=True, exist_ok=True)
    (control / _WORKFLOW[before] / "T-1.md").rename(destination / "T-1.md")
    _commit_ticket_state(control)


def _admit_log(state, execution, key="key"):
    _admit_execution(state, execution, "T-1", key)
    path = execution_log_path(state, key, execution)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _poll_steps(monkeypatch, *steps, execution=False):
    remaining = iter(steps)

    def advance(_seconds):
        step = next(remaining, None)
        if step is None:
            pytest.fail("follower kept waiting after the last lifecycle transition")
        step()

    target = "time.sleep" if execution else "_sleep"
    monkeypatch.setattr(f"devlegate.log_reader.{target}", advance)


def test_ticket_follow_retry_reset_and_rework_after_reportless_execution(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    first, retry, rework, last = (digit * 32 for digit in "abcd")
    log = _admit_log(state, first)
    log.write_text("before tail\ninitial\n")
    output = []

    def end_without_report():
        output.append(capsys.readouterr().out)
        with log.open("a") as stream:
            stream.write("old final\n")
        SQLiteRuntimeStore(state, "key").replace({"phase": "idle", "ticket_reset": {
            "status": "queued", "prior_execution": {"execution_id": first},
        }})

    def admit_retry():
        output.append(capsys.readouterr().out)
        assert output[-1] == "old final\n"
        # A fresh runtime-store instance represents the replacement owner.
        _admit_log(state, retry)

    def create_retry_log():
        execution_log_path(state, "key", retry).write_text("retry one\nretry two\n")

    def publish_review(execution):
        _report(control, execution, ticket="T-1")
        _commit_reports(control)
        _move(control, "todo", "review")
        SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})

    def admit_rework(execution, label):
        _move(control, "review", "todo")
        _admit_log(state, execution).write_text(f"{label} one\n{label} two\n")

    _poll_steps(
        monkeypatch, end_without_report, lambda: None, admit_retry, create_retry_log,
        lambda: publish_review(retry), lambda: admit_rework(rework, "rework"),
        lambda: publish_review(rework), lambda: admit_rework(last, "last"),
        lambda: publish_review(last), lambda: _move(control, "review", "accepted"),
        lambda: _move(control, "accepted", "done"),
    )
    assert follow_ticket(
        state, "key", control, "T-1", 1, _WORKFLOW, final_marker=True,
    ) == 0
    output.append(capsys.readouterr().out)
    assert "".join(output) == (
        f"\n===== execution {first} state=active =====\ninitial\nold final\n"
        f"\n===== execution {retry} state=active =====\nretry one\nretry two\n"
        f"\n===== execution {rework} state=active =====\nrework one\nrework two\n"
        f"\n===== execution {last} state=active =====\nlast one\nlast two\n"
        "\n===== ticket T-1: done (integrated) =====\n"
    )
    assert not (control / "executions" / "T-1" / f"{first}.json").exists()


def test_ticket_follow_late_report_between_replacement_and_log_creation(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    first, replacement, historical = (digit * 32 for digit in "abf")
    _report(control, historical, ticket="T-1")
    _commit_reports(control)
    old = _admit_log(state, first)
    execution_log_path(state, "key", historical).write_text("historical\n")
    old.write_text("omitted by tail\n")

    def replace():
        with old.open("a") as stream:
            stream.write("final first\n")
        _admit_log(state, replacement)

    def publish_json():
        assert capsys.readouterr().out == (
            f"\n===== execution {historical} conclusion=failed =====\n"
            f"\n===== execution {first} state=active =====\nfinal first\n"
        )
        _report(control, first, ticket="T-1")

    def create_log():
        execution_log_path(state, "key", replacement).write_text("new one\nnew two\n")

    def commit_late_report():
        assert capsys.readouterr().out == (
            f"\n===== execution {replacement} state=active =====\nnew one\nnew two\n"
        )
        _commit_reports(control)

    _poll_steps(
        monkeypatch, replace, publish_json, create_log,
        commit_late_report,
        lambda: _move(control, "todo", "abandoned"),
    )
    assert follow_ticket(
        state, "key", control, "T-1", 0, _WORKFLOW, final_marker=True,
    ) == 0
    assert capsys.readouterr().out == "\n===== ticket T-1: abandoned =====\n"


def test_ticket_follow_waits_for_log_of_newly_published_report(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    first, second = "a" * 32, "b" * 32
    delayed = _admit_log(state, first)

    def replace_and_publish():
        _report(control, first, ticket="T-1")
        _commit_reports(control)
        _admit_log(state, second)

    _poll_steps(
        monkeypatch, replace_and_publish,
        lambda: delayed.write_text("published but delayed\n"),
        lambda: execution_log_path(state, "key", second).write_text("subsequent\n"),
        lambda: _move(control, "todo", "done"),
    )
    assert follow_ticket(state, "key", control, "T-1", 0, _WORKFLOW) == 0
    assert capsys.readouterr().out == (
        f"\n===== execution {first} conclusion=failed =====\npublished but delayed\n"
        f"\n===== execution {second} state=active =====\nsubsequent\n"
    )


@pytest.mark.parametrize("terminal", ["done", "abandoned"])
@pytest.mark.parametrize("prior_report", [True, False])
def test_ticket_follow_drains_on_terminal_transition(
    tmp_path, monkeypatch, capsys, terminal, prior_report,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    first, last = "a" * 32, "b" * 32
    old = _admit_log(state, first)
    old.write_text("old\n")

    def replace():
        if prior_report:
            _report(control, first, ticket="T-1")
            _commit_reports(control)
        _admit_log(state, last).write_text("last\n")

    def finish():
        with execution_log_path(state, "key", last).open("a") as stream:
            stream.write("drained\n")
        # The terminal ticket may be observed before a stale runtime slot clears.
        _move(control, "todo", terminal)

    _poll_steps(monkeypatch, replace, finish)
    assert follow_ticket(
        state, "key", control, "T-1", 10, _WORKFLOW, markers=False,
    ) == 0
    assert capsys.readouterr().out == "old\nlast\ndrained\n"


def test_execution_follow_ends_reportless_without_switching(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    first, replacement = "a" * 32, "b" * 32
    old = _admit_log(state, first)
    old.write_text("old\n")

    def depart():
        with old.open("a") as stream:
            stream.write("drained\n")
        _admit_log(state, replacement).write_text("not selected\n")

    _poll_steps(monkeypatch, depart, lambda: None, execution=True)
    with pytest.raises(LogReaderError, match="no longer active and has no report"):
        follow_execution(
            state, "key", control, first, 10, markers=True, ticket_id="T-1",
        )
    assert capsys.readouterr().out == "old\ndrained\n"


def test_ticket_follow_survives_zero_and_double_location_scans(
    tmp_path, monkeypatch, capsys,
):
    from devlegate import log_reader as reader

    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "review")
    armed = None
    interleaved = []
    lstat = Path.lstat

    def scan_path(path, *args, **kwargs):
        nonlocal armed
        if armed is None or path != control / _WORKFLOW[armed[0]] / "T-1.md":
            return lstat(path, *args, **kwargs)
        _, before, after = armed
        armed = None
        try:
            return lstat(path, *args, **kwargs)
        finally:
            _move(control, before, after)
            interleaved.append((before, after))

    def miss():
        nonlocal armed
        # The reader observes backlog missing, then review missing after the move.
        armed = ("backlog", "review", "backlog")

    def start():
        _move(control, "backlog", "todo")
        _admit_log(state, "a" * 32).write_text("before move\n")

    def double():
        nonlocal armed
        # The reader observes todo present, then review present after the move.
        armed = ("todo", "todo", "review")
        with execution_log_path(state, "key", "a" * 32).open("a") as stream:
            stream.write("during move\n")
        SQLiteRuntimeStore(state, "key").replace({"phase": "idle"})

    def retry():
        _move(control, "review", "todo")
        _admit_log(state, "b" * 32).write_text("after move\n")

    tree = reader._tree

    def interleave(repo, revision, *paths):
        if armed is not None:
            error = "not found" if armed[0] == "backlog" else "ambiguous"
            with monkeypatch.context() as patch:
                patch.setattr(Path, "lstat", scan_path)
                with pytest.raises(LogReaderError, match=error):
                    reader._ticket_observation(control, "T-1", _WORKFLOW)
        return tree(repo, revision, *paths)

    def arm_on_new_head(step):
        _git(control, "commit", "--allow-empty", "-qm", "Advance control generation")
        step()

    monkeypatch.setattr(reader, "_tree", interleave)
    _poll_steps(
        monkeypatch, lambda: arm_on_new_head(miss), start,
        lambda: arm_on_new_head(double), retry, lambda: _move(control, "todo", "done"),
    )
    assert follow_ticket(state, "key", control, "T-1", 0, _WORKFLOW, markers=False) == 0
    assert interleaved == [("review", "backlog"), ("todo", "review")]
    assert capsys.readouterr().out == "before move\nduring move\nafter move\n"


def test_ticket_follow_reports_initial_unknown_ticket(tmp_path, monkeypatch):
    _poll_steps(monkeypatch)
    _ticket(tmp_path / "control", "T-2", "todo")
    with pytest.raises(LogReaderError, match="ticket not found: T-1"):
        follow_ticket(
            tmp_path / "state", "key", tmp_path / "control", "T-1", 0, _WORKFLOW,
        )


@pytest.mark.parametrize("invalid", ["missing", "ambiguous", "unsafe"])
def test_ticket_follow_diagnoses_persistent_invalid_state(
    tmp_path, monkeypatch, invalid,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    ticket = control / _WORKFLOW["todo"] / "T-1.md"
    calls = 0

    def invalidate(_seconds):
        nonlocal calls
        calls += 1
        if calls > 1:
            pytest.fail("persistent invalid state was not diagnosed")
        if calls == 1:
            if invalid == "ambiguous":
                _ticket(control, "T-1", "review")
            else:
                ticket.unlink()
                if invalid == "unsafe":
                    ticket.symlink_to(tmp_path / "missing")
                _commit_ticket_state(control)

    monkeypatch.setattr("devlegate.log_reader._sleep", invalidate)
    expected = {"missing": "not found", "unsafe": "non-regular"}.get(invalid, invalid)
    with pytest.raises(LogReaderError, match=expected):
        follow_ticket(state, "key", control, "T-1", 0, _WORKFLOW)
    assert calls == 1


def test_ticket_follow_interrupt_keeps_output_and_runtime_revision(
    tmp_path, monkeypatch, capsys,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    execution = "a" * 32
    path = _admit_log(state, execution)
    path.write_text("live\n")
    store = SQLiteRuntimeStore(state, "key")
    before = store.observe()

    def interrupt():
        raise KeyboardInterrupt

    _poll_steps(monkeypatch, interrupt)
    assert follow_ticket(
        state, "key", control, "T-1", 1, _WORKFLOW, final_marker=True,
    ) == 130
    assert capsys.readouterr().out == (
        f"\n===== execution {execution} state=active =====\nlive\n"
    )
    assert store.observe() == before
    assert path.read_text() == "live\n"
    assert not (control / "executions").exists()


@pytest.mark.parametrize("replace_directory", [False, True])
def test_ticket_follow_survives_report_checkout_materialization(
    tmp_path, monkeypatch, capsys, replace_directory,
):
    state, control = tmp_path / "state", tmp_path / "control"
    _ticket(control, "T-1", "todo")
    prior, older, running, replacement = (digit * 32 for digit in "fedc")
    for execution in (prior, older):
        _report(control, execution, ticket="T-1")
        _commit_reports(control)
    running_log = _admit_log(state, running)
    running_log.write_text("live\n")
    for execution, content in ((prior, "prior\n"), (older, "older\n")):
        execution_log_path(state, "key", execution).write_text(content)

    publisher = tmp_path / "publisher"
    _git(tmp_path, "clone", str(control), str(publisher))
    _report(publisher, running, ticket="T-1")
    _commit_reports(publisher)
    _git(control, "fetch", str(publisher), "HEAD")
    directory = control / "executions" / "T-1"
    cached = directory / f"{prior}.json"
    before = cached.stat()
    content = cached.read_bytes()

    def synchronize():
        with running_log.open("a") as stream:
            stream.write("old final\n")
        if replace_directory:
            directory.rename(tmp_path / "prior-materialization")
        else:
            cached.rename(tmp_path / "prior-report")
        _git(control, "checkout-index", "--force", "--all")
        after = cached.stat()
        assert (after.st_ino, after.st_ctime_ns) != (before.st_ino, before.st_ctime_ns)
        assert cached.read_bytes() == content
        _git(control, "merge", "--ff-only", "FETCH_HEAD")
        _admit_log(state, replacement).write_text("replacement\n")

    _poll_steps(monkeypatch, synchronize, lambda: _move(control, "todo", "done"))
    assert follow_ticket(state, "key", control, "T-1", None, _WORKFLOW) == 0
    assert capsys.readouterr().out == (
        f"\n===== execution {prior} conclusion=failed =====\nprior\n"
        f"\n===== execution {older} conclusion=failed =====\nolder\n"
        f"\n===== execution {running} state=active =====\nlive\nold final\n"
        f"\n===== execution {replacement} state=active =====\nreplacement\n"
    )
