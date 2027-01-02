# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Read-only telemetry totals, bounded presentation and independent IPC."""

import json
import sqlite3
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from _control_support import invoke
from _ipc_support import UnixIPCServer, WorkerRunResult, make_engine, run_test_iteration
from test_runtime_store import admit

from devlegate._vendor import nanoyaml
from devlegate.cli import _render_telemetry_inspection, main
from devlegate.ipc_client import request
from devlegate.ipc_protocol import (
    MAX_PAYLOAD_BYTES,
    IPCProtocolError,
    IPCRequest,
    encode_success_response,
)
from devlegate.ipc_server import dispatch_request
from devlegate.output import render_machine
from devlegate.runtime_store import (
    AdmissionRequest,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)
from devlegate.telemetry_inspection import inspect_telemetry
from devlegate.worker_telemetry import TelemetryStore


def durable_files(*roots):
    # Read-only SQLite WAL snapshots may update transient shared-memory read marks.
    return {str(path): path.read_bytes() for root in roots for path in root.rglob("*")
            if path.is_file() and not path.name.endswith(".sqlite3-shm")}


def populate(state, project="project", *, execution="e1"):
    store = TelemetryStore(state / "telemetry/workers.sqlite3")
    connection = store.writer()
    for launch, ticket, identity, elapsed, partial, tokens, model in (
        ("l1", "T-1", execution, 2, 0, 0, "actual1"),
        ("l2", "T-1", execution, 3, 1, None, None),
        ("l3", "T-1", "e2", 5, 0, 13, "actual1"),
        ("l4", "T-1", "e3", 7, 1, 17, "actual2"),
        ("l5", "T-2", "e4", 11, 0, 19, "actual2"),
        ("foreign", "T-1", execution, 100, 0, 100, "foreign"),
    ):
        connection.execute(
            "INSERT INTO attempt (launch, project, ticket, execution, generation, "
            "session, configured_harness, configured_model, configured_provider, "
            "observed_model, "
            "observed_provider, started, ended, elapsed, partial, outcome, lost, "
            "write_failures, source) VALUES (?, ?, ?, ?, 'generation', 'same-session', "
            "'opencode', 'configured-only', 'configured-provider', "
            "?, ?, ?, ?, ?, ?, ?, 0, 0, "
            "'supervisor')",
            (launch, "elsewhere" if launch == "foreign" else project, ticket, identity,
             model, "actual-provider" if model else None, elapsed,
             None if partial else elapsed + 1, elapsed, partial,
             None if partial else "failed"),
        )
        connection.execute(
            "INSERT INTO step (launch, identity, input, output) "
            "VALUES (?, 'step', ?, 0)",
            (launch, tokens),
        )
        connection.execute(
            "INSERT INTO tool (launch, identity, name, status, duration_ms) "
            "VALUES (?, 'call', 'bash', ?, ?)",
            (launch, "running" if partial else "completed", None if partial else 100),
        )
    connection.commit()
    connection.execute("UPDATE step SET cost=0.25 WHERE launch='l1'")
    connection.commit()
    connection.close()
    return store


def test_exact_scope_totals_and_nullable_coverage(tmp_path):
    """All retained attempts count once; scope totals must not be page totals.

    Collection tests prove facts, but do not prove inspection aggregation/filtering.
    """
    store = populate(tmp_path)
    before = store.path.read_bytes()
    execution = inspect_telemetry(tmp_path, "project", "execution", "e1")
    observation = execution["observation"]
    assert observation["state"] == "partial"
    assert observation["totals"] == {
        "attempts": 2, "executions": 1, "elapsed_ms": 5000,
        "partial_attempts": 1, "lost": 0, "write_failures": 0, "identity_missing": 0,
        "steps": 2, "input": 0, "input_observed": 1, "output": 0, "output_observed": 2,
        "reasoning": None, "reasoning_observed": 0,
        "cache_read": None, "cache_read_observed": 0,
        "cache_write": None, "cache_write_observed": 0,
        "cost_decimal": "0.25", "cost_observed": 1,
        "tools": 2, "tool_time_ms": 100, "tool_time_observed": 1,
    }
    assert [row["launch"] for row in observation["attempts"]] == ["l2", "l1"]
    assert observation["attempts"][0]["ended_unix_ms"] is None
    assert len(observation["models"]) == 2
    assert observation["models"][0]["observed_model"] is None
    assert execution["canonical_report"] == "not_loaded"
    assert not execution["coverage"]["complete_launch_history"]
    assert execution["coverage"]["unobserved_launches"] is None
    ticket = store.inspect(project="project", scope="ticket", identity="T-1", limit=1)
    assert ticket["totals"]["attempts"] == 4
    assert ticket["totals"]["elapsed_seconds"] == 17
    assert ticket["totals"]["input"] == 30
    assert {row["execution"] for row in ticket["executions"]} == {"e1", "e2", "e3"}
    assert ticket["page"] == {
        "limit": 1, "offset": 0, "next_offset": 1, "partial": True,
    }
    service = store.inspect(project="project", scope="service", identity=None)
    assert service["totals"]["attempts"] == 5
    assert service["totals"]["executions"] == 4
    assert service["totals"]["elapsed_seconds"] == 28
    assert service["totals"]["input"] == 49
    assert {row["observed_model"]: row["totals"]["input"]
            for row in service["models"]} == {
        None: None, "actual1": 13, "actual2": 36,
    }
    assert store.path.read_bytes() == before
    assert not (tmp_path / "project.sqlite3").exists()
    missing = inspect_telemetry(tmp_path, "project", "execution", "unknown")
    assert missing["observation"]["state"] == "missing"
    assert missing["observation"]["totals"]["attempts"] == 0
    assert missing["observation"]["totals"]["elapsed_ms"] is None
    (tmp_path / "project.sqlite3").write_bytes(b"invalid runtime database")
    independent = inspect_telemetry(tmp_path, "project", "service")
    assert independent["observation"]["totals"]["attempts"] == 5
    assert independent["local_execution_evidence"]["state"] == "unavailable"


def test_bounded_details_and_all_row_totals(tmp_path, monkeypatch):
    """Bound details, not totals or identity; runtime context is one snapshot.

    The basic totals witness misses connection/schema amplification, actual
    runtime contention, and repetitive presentation on ordinary project history.
    """
    store = populate(tmp_path)
    with sqlite3.connect(store.path) as connection:
        for index in range(25):
            connection.execute(
                "INSERT INTO step (launch, identity, input) VALUES ('l1', ?, 1)",
                (str(index),),
            )
            connection.execute(
                "INSERT INTO tool (launch, identity, name, status) "
                "VALUES ('l1', ?, ?, 'error')",
                (str(index), str(index)),
            )
            connection.execute(
                "INSERT INTO attempt SELECT 'extra' || ?, project, ticket, "
                "'extra' || ?, generation, session, configured_harness, "
                "configured_model, configured_provider, configured_variant, "
                "observed_harness, 'model' || ?, observed_provider, observed_variant, "
                "started, ended, elapsed, partial, returncode, outcome, report_status, "
                "report_valid, process_started, return_observed, transport_ok, "
                "provider_kind, error_name, error_status, lost, write_failures, "
                "identity_missing, "
                "source FROM attempt WHERE launch='l1'", (index, index, index),
            )
    view = store.inspect(project="project", scope="service", identity=None,
                         limit=1, offset=29)
    assert len(view["attempts"]) == 1
    assert view["page"]["partial"] and view["page"]["next_offset"] is None
    assert len(view["models"]) == len(view["executions"]) == len(view["tools"]) == 20
    assert all(view[key] for key in
               ("models_partial", "executions_partial", "tools_partial"))
    exact = store.inspect(project="project", scope="execution", identity="e1")
    attempt = next(row for row in exact["attempts"] if row["launch"] == "l1")
    assert len(attempt["steps"]) == len(attempt["tools"]) == 10
    assert attempt["steps_partial"] and attempt["tools_partial"]
    assert attempt["totals"]["steps"] == attempt["totals"]["tools"] == 26
    assert exact["totals"]["input"] == 25
    assert len(json.dumps(view).encode()) < MAX_PAYLOAD_BYTES
    runtime = SQLiteRuntimeStore(tmp_path, "project")
    runtime.replace({"phase": "idle"})
    admit(runtime, AdmissionRequest("e1", "T-1", "a" * 40, "b" * 40, "c" * 40))
    connections, validations = [], []
    connect = SQLiteRuntimeStore._connect
    validate = SQLiteRuntimeStore._validate_schema

    def observed_connect(self, **kwargs):
        connection = connect(self, **kwargs)
        connections.append((connection, kwargs))
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 0
        return connection

    def observed_validate(connection):
        validations.append(connection)
        assert connection.in_transaction
        validate(connection)

    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", observed_connect)
    monkeypatch.setattr(SQLiteRuntimeStore, "_validate_schema",
                        staticmethod(observed_validate))
    inspected = inspect_telemetry(tmp_path, "project", "service", limit=1, offset=29)
    assert len(inspected["local_execution_evidence"]["executions"]) > 20
    assert len(connections) == 1 and validations == [connections[0][0]]
    assert connections[0][1] == {"read_only": True, "timeout": 0}

    # A real exclusive SQLite lock is unavailable immediately, while the good
    # independent telemetry sample and its complete totals survive.
    with sqlite3.connect(runtime.path) as connection:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("BEGIN EXCLUSIVE")
        busy = inspect_telemetry(tmp_path, "project", "service")
        assert busy["observation"]["totals"]["attempts"] == 30
        assert busy["local_execution_evidence"]["state"] == "unavailable"
        assert "locked" in busy["local_execution_evidence"]["reason"]

    from devlegate.change_explorer import observation_budget

    token = observation_budget.set((time.monotonic() - 1, lambda: True))
    try:
        with pytest.raises(RuntimeStoreError, match="cancelled or expired"):
            runtime.observe_telemetry_context(("e1",), scope="service")
    finally:
        observation_budget.reset(token)

    cancelled = False

    def cancel_after_schema(connection):
        nonlocal cancelled
        validate(connection)
        cancelled = True

    monkeypatch.setattr(SQLiteRuntimeStore, "_validate_schema",
                        staticmethod(cancel_after_schema))
    token = observation_budget.set((time.monotonic() + 10, lambda: cancelled))
    try:
        with pytest.raises(RuntimeStoreError, match="cancelled|interrupted"):
            runtime.observe_telemetry_context(("e1",), scope="service")
    finally:
        observation_budget.reset(token)
    monkeypatch.setattr(SQLiteRuntimeStore, "_validate_schema",
                        staticmethod(observed_validate))

    # Ordinary history: one actual route, many executions, no child detail.
    # Empty step/tool lists must not create dozens of empty tables.
    with sqlite3.connect(store.path) as connection:
        connection.execute("DELETE FROM tool")
        connection.execute("DELETE FROM step")
        connection.execute("UPDATE attempt SET observed_model='actual1', "
                           "observed_provider='actual-provider'")
    for scope, identity in (("service", None), ("ticket", "T-1")):
        history = inspect_telemetry(tmp_path, "project", scope, identity)
        for width in (48, 120):
            monkeypatch.setenv("COLUMNS", str(width))
            monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
            human = _render_telemetry_inspection(history)
            assert max(map(len, human.splitlines())) <= width
            assert "Native attempts" in human and "Observed executions" in human
            # One table per summary domain, regardless of history cardinality;
            # no empty child grids or full per-identity vertical tables.
            assert human.count("┌") == 5  # totals, models, executions, attempts, page
            assert "Attempt measurements" not in human and "Tool details" not in human
            assert "Observed tools" not in human and "Steps\n" not in human
            assert "Input: unavailable" in human
            assert "Cache read:" in human
            assert "actual1" in human
            for attempt in history["observation"]["attempts"]:
                assert attempt["launch"][:12] in human
                assert attempt["execution"][:12] in human
    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", connect)
    monkeypatch.setattr(SQLiteRuntimeStore, "_validate_schema", staticmethod(validate))
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE attempt SET session=? WHERE launch='l1'",
                           ("s" * MAX_PAYLOAD_BYTES,))
    oversized = inspect_telemetry(tmp_path, "project", "execution", "e1")
    assert oversized["observation"]["state"] == "unavailable"
    assert "IPC limit" in oversized["observation"]["reason"]


def test_ticket_cycles_successors_and_stale_idle_binding(tmp_path):
    """Resumed launches, successor executions and reopened cycles are distinct.

    The aggregate witness lacks native cycle relations and a stale idle binding.
    """
    populate(tmp_path)
    store = SQLiteRuntimeStore(tmp_path, "project")
    store.replace({"phase": "idle"})
    for execution, cycle in (("e1", None), ("e2", "e1"), ("e3", None)):
        admit(store, AdmissionRequest(execution, "T-1", "a" * 40, "b" * 40,
                                      "c" * 40, cycle))
        if execution == "e2":
            with sqlite3.connect(store.path) as connection:
                connection.execute("UPDATE cycle SET closed=1 WHERE cycle_id='e1'")
    view = inspect_telemetry(tmp_path, "project", "ticket", "T-1")
    evidence = {row["execution"]: row for row in
                view["local_execution_evidence"]["executions"]}
    assert evidence["e1"]["cycle"] == evidence["e2"]["cycle"] == "e1"
    assert evidence["e2"]["predecessor"] == "e1"
    assert evidence["e3"]["cycle"] == "e3" and evidence["e3"]["predecessor"] is None
    assert [key for key, row in evidence.items() if row["active"]] == ["e3"]
    assert {row["execution"]: row["attempts"] for row in
            view["observation"]["executions"]} == {"e1": 2, "e2": 1, "e3": 1}
    store.replace({"phase": "idle", "execution_id": "e3"})
    idle = inspect_telemetry(tmp_path, "project", "ticket", "T-1")
    assert idle["local_execution_evidence"]["active_execution"] is None
    assert all(row["active"] is False for row in
               idle["local_execution_evidence"]["executions"])


@pytest.mark.parametrize("failure", [
    "missing", "busy", "malformed", "blob-session", "text-tokens",
    "infinite-time", "invalid-utf8",
])
def test_unavailable_never_initializes_or_means_zero(tmp_path, failure):
    """Unavailable storage cannot become an initialized empty observation."""
    state = tmp_path / "state"
    locked = None
    if failure != "missing":
        store = populate(state)
        if failure == "busy":
            locked = sqlite3.connect(store.path)
            locked.execute("BEGIN EXCLUSIVE")
        elif failure == "malformed":
            store.path.write_bytes(b"not sqlite")
        else:
            with sqlite3.connect(store.path) as connection:
                if failure == "blob-session":
                    connection.execute("UPDATE attempt SET session=? WHERE launch='l1'",
                                       (sqlite3.Binary(b"bad"),))
                elif failure == "text-tokens":
                    connection.execute("UPDATE step SET input='bad' WHERE launch='l1'")
                elif failure == "infinite-time":
                    connection.execute("UPDATE attempt SET started=? WHERE launch='l1'",
                                       (float("inf"),))
                else:
                    connection.execute("UPDATE attempt SET session=CAST(x'80' AS TEXT) "
                                       "WHERE launch='l1'")
    before = durable_files(tmp_path)
    try:
        view = inspect_telemetry(state, "project", "service")
        assert view["observation"]["state"] == "unavailable"
        assert "totals" not in view["observation"]
        encode_success_response("malformed", view)
        for output_format in ("json", "yaml"):
            render_machine(view, output_format).encode("utf-8")
        assert "unavailable" in _render_telemetry_inspection(view)
    finally:
        if locked:
            locked.close()
    assert durable_files(tmp_path) == before


@pytest.mark.parametrize("arguments", [
    ["telemetry"], ["telemetry", "execution"], ["telemetry", "ticket"],
    ["telemetry", "service", "T-1"], ["execution", "e1", "telemetry"],
    ["ticket", "T-1", "--telemetry"], ["service", "--telemetry"],
    ["telemetry", "e1", "execution"], ["telemetry", "execution", "../e1"],
    ["telemetry", "service", "--limit", "0"],
    ["telemetry", "service", "--offset", "100001"],
])
def test_cli_rejects_selectors_before_ipc(monkeypatch, arguments):
    import devlegate.cli as cli

    monkeypatch.setattr(cli, "_project_target", lambda **kw: SimpleNamespace(
        env_file="unused.env",
    ))
    monkeypatch.setattr(cli.RuntimeLocator, "from_env", lambda _: SimpleNamespace(
        socket_path="unused.sock",
    ))
    monkeypatch.setattr(cli, "request", lambda *a, **kw:
                        pytest.fail("invalid selector reached IPC"))
    monkeypatch.setattr(sys, "argv", ["devlegate", "inspect", *arguments])
    try:
        assert main() != 0
    except SystemExit as error:
        assert error.code != 0


@pytest.mark.parametrize("options", [
    {"scope": [], "identity": None}, {"scope": "service", "identity": "extra"},
    {"scope": "execution", "identity": "../e1"},
    {"scope": "ticket", "identity": None},
    {"scope": "service", "identity": None, "limit": True},
])
def test_ipc_rejects_malformed_telemetry(options):
    payload = {"object_type": "telemetry", "limit": 20, "offset": 0, **options}
    with pytest.raises(IPCProtocolError, match="telemetry"):
        dispatch_request(object(), IPCRequest(1, "invalid", "inspect", payload))


def test_active_local_evidence_real_cli_and_busy_owner(
    tmp_path, monkeypatch, short_state_dir, capsys,
):
    """A held actual worker boundary has no report; independent IPC/CLI still reads.

    Store-only witnesses cannot prove the owner lock or machine/human CLI route.
    """
    owner, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    entered, release = threading.Event(), threading.Event()
    results = []

    def worker(*args, **kwargs):
        populate(owner.state_dir, owner._state_key, execution=kwargs["execution_id"])
        entered.set()
        assert release.wait(30)
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(owner._workers, "run", worker)
    thread = threading.Thread(target=lambda: results.append(run_test_iteration(owner)))
    server = UnixIPCServer(owner, owner.ipc_socket_path)
    server.start()
    thread.start()
    try:
        assert entered.wait(10)
        identity = owner._state["execution_id"]
        before = owner._runtime_store.observe()
        files = durable_files(tmp_path, owner.state_dir)
        with owner._operator_command_lock:
            result = request(owner.ipc_socket_path, "inspect", {
                "object_type": "telemetry", "scope": "execution", "identity": identity,
                "limit": 20, "offset": 0,
            })
            context = result["local_execution_evidence"]
            assert context["active_execution"] == identity
            assert context["executions"] == [{
                "execution": identity, "ticket": "T-1", "cycle": identity,
                "predecessor": None, "active": True, "admission": "observed",
                "local_report_publication": "missing",
            }]
            for scope, arguments in (("execution", [identity]),
                                     ("ticket", ["T-1"]), ("service", [])):
                machine = []
                for flag in ("--json", "--yaml"):
                    output = invoke(owner.repo, "inspect", "telemetry", scope,
                                    *arguments, flag, config=owner.env_file)
                    assert output.returncode == 0, output.stderr
                    data = (json.loads(output.stdout) if flag == "--json"
                            else nanoyaml.loads(output.stdout))
                    machine.append(data)
                    assert data["observation"]["totals"]["attempts"] == {
                        "execution": 2, "ticket": 4, "service": 5,
                    }[scope]
                    assert data["canonical_report"] == "not_loaded"
                assert machine[0] == machine[1]
            for width in (48, 120):
                monkeypatch.setenv("COLUMNS", str(width))
                monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
                monkeypatch.setattr(sys, "argv", [
                    "devlegate", "--env", str(owner.env_file), "inspect", "telemetry",
                    "execution", identity,
                ])
                capsys.readouterr()
                assert main() == 0
                human = capsys.readouterr().out
                assert "Native attempt l2" in human
                assert "unavailable" in human and "Configured route" in human
                assert "'" not in human and "{\"" not in human
                assert max(map(len, human.splitlines())) <= width
        assert owner._runtime_store.observe() == before
        assert durable_files(tmp_path, owner.state_dir) == files
        # Valid SQLite can retain a BLOB in a TEXT-affinity column. It must
        # degrade explicitly across actual IPC/CLI encoders, never fail framing.
        path = owner.state_dir / "telemetry/workers.sqlite3"
        with sqlite3.connect(path) as connection:
            connection.execute("UPDATE attempt SET session=? WHERE launch='l1'",
                               (sqlite3.Binary(b"bad"),))
        malformed = request(owner.ipc_socket_path, "inspect", {
            "object_type": "telemetry", "scope": "execution", "identity": identity,
            "limit": 20, "offset": 0,
        })
        assert malformed["observation"]["state"] == "unavailable"
        for flags in (["--json"], ["--yaml"], []):
            output = invoke(owner.repo, "inspect", "telemetry", "execution", identity,
                            *flags, config=owner.env_file)
            assert output.returncode == 0, output.stderr
            assert "unavailable" in output.stdout
    finally:
        release.set()
        thread.join(10)
        server.stop()
    assert not thread.is_alive() and results == [1]
    unavailable = invoke(owner.repo, "inspect", "telemetry", "service", "--json",
                         config=owner.env_file)
    assert unavailable.returncode == 0, unavailable.stderr
    assert json.loads(unavailable.stdout)["observation"]["state"] == "unavailable"
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE attempt SET session='same-session' "
                           "WHERE launch='l1'")
    standalone = invoke(owner.repo, "inspect", "telemetry", "service", "--json",
                        config=owner.env_file)
    assert standalone.returncode == 0, standalone.stderr
    assert json.loads(standalone.stdout)["observation"]["totals"]["attempts"] == 5
