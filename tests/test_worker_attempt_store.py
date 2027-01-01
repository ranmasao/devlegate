# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Native worker facts against production cycle/custody and SQLite boundaries."""

import ast
import json
import sqlite3
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, replace

import pytest

from devlegate.execution_containment import (
    LinuxCgroupContainmentProvider,
    probe_containment,
)
from devlegate.runtime_store import SQLiteRuntimeStore
from devlegate.worker_attempt import (
    NoStartDispatch,
    WorkerAttempt,
    WorkerAttemptError,
    WorkerAttemptState,
    WorkerInterruption,
    WorkerStall,
    advance_attempt,
    identify_attempt,
    read_attempt,
    read_interruption,
    read_stall,
    record_stall,
)
from devlegate.worker_attempt import admit_attempt as insert_attempt
from devlegate.worker_supervisor import (
    WorkerProcessIdentity,
    _capture_worker_identity,
    _run_opencode,
    observe_worker_identity,
)
from tests.test_resource_authorization_store import (
    admit,
    install,
    materialize,
    operation,
    reserve,
    resource,
)


@pytest.fixture
def native(tmp_path):
    store = SQLiteRuntimeStore(tmp_path, "project")
    subject = resource()
    admit(store, subject)
    materialize(store, subject)
    connection = store._connect(read_only=False)
    try:
        yield store, subject, connection
    finally:
        connection.close()


def admission(store, subject, *, attempt=1, **changes):
    launch_id = uuid.uuid4().hex
    return replace(WorkerAttempt(
        execution_id=subject.execution_id, attempt=attempt, launch_id=launch_id,
        generation=subject.generation, start=subject.effective_base,
        owner_revision=store.observe()[1], state=WorkerAttemptState.ADMITTED,
        containment_id=f"test-only:{launch_id}", launch_root="/root",
        root_device=1, root_inode=2, launch_boot="boot",
    ), **changes)


def admit_attempt(connection, worker):
    """Keep low-level SQL tests on the atomic aggregate/native launch contract."""
    insert_attempt(connection, worker)
    payload, revision = connection.execute(
        "SELECT payload, revision FROM runtime_state WHERE id = 1",
    ).fetchone()
    state = json.loads(payload)
    state.update(phase="agent_running", execution_stage="worker-launch",
                 transfer_progress=None, execution_start_head=worker.start,
                 worker_prompt_sha256="a" * 64, worker_prompt_directive="fresh")
    connection.execute(
        "UPDATE runtime_state SET payload = ?, revision = ? WHERE id = 1",
        (json.dumps(state), revision + 1),
    )


def transition(connection, before, state, revision, **changes):
    after = replace(before, state=state, **changes)
    advance_attempt(connection, before, after, expected_revision=revision)
    connection.commit()
    return after


def restarted_observation(store, execution_id):
    result = subprocess.run([
        sys.executable, "-I", "-S", "-c",
        "import sqlite3,sys; "
        "c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True); "
        "print(repr(c.execute('SELECT state, pid, start, returncode '"
        "'FROM worker_attempt WHERE execution_id = ? ORDER BY attempt DESC LIMIT 1', "
        "(sys.argv[2],)).fetchone())); c.close()",
        str(store.path), execution_id,
    ], check=True, capture_output=True, text=True, timeout=5)
    return ast.literal_eval(result.stdout)


def test_closed_admission_and_failed_launch_retry_have_distinct_immutable_keys(native):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    assert not first.settled
    closed = transition(connection, first, WorkerAttemptState.CLOSED,
                        store.observe()[1])
    second = admission(store, subject, attempt=2)
    admit_attempt(connection, second)
    connection.commit()
    failed = transition(connection, second, WorkerAttemptState.LAUNCH_FAILED,
                        store.observe()[1], returncode=-1)
    third = admission(store, subject, attempt=3)
    admit_attempt(connection, third)
    connection.commit()
    assert len({first.launch_id, second.launch_id, third.launch_id}) == 3
    assert read_attempt(connection, subject.execution_id, 1) == closed
    assert read_attempt(connection, subject.execution_id, 2) == failed
    assert read_attempt(connection, subject.execution_id) == third
    assert closed.settled and failed.settled and not third.settled
    # The nearest real-kernel retry witness is capability-gated. This native
    # transaction also proves CLOSED is not a rejection and the second actual
    # rejection prevents a third spawn admission, even after reopening SQLite.
    third_failed = transition(connection, third, WorkerAttemptState.LAUNCH_FAILED,
                              store.observe()[1], returncode=-1)
    reopened = SQLiteRuntimeStore(store.path.parent, "project")
    fourth = admission(reopened, subject, attempt=4)
    with reopened._connect(read_only=False) as fresh:
        with pytest.raises(WorkerAttemptError, match="two proved launch rejections"):
            admit_attempt(fresh, fourth)
        assert read_attempt(fresh, subject.execution_id) == third_failed
        assert fresh.execute("SELECT count(*) FROM worker_attempt").fetchone() == (3,)
    assert connection.execute(
        "SELECT count(*) FROM sqlite_master WHERE name = 'execution_worker_admission'",
    ).fetchone() == (0,)


@pytest.mark.parametrize("state", [WorkerAttemptState.ADMITTED,
                                  WorkerAttemptState.FAST_EXIT,
                                  WorkerAttemptState.RETIRED])
def test_unknown_or_completed_worker_never_grants_same_execution_launch_retry(
    native, state,
):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    if state == WorkerAttemptState.FAST_EXIT:
        transition(connection, first, state, store.observe()[1], returncode=0)
    elif state == WorkerAttemptState.RETIRED:
        identified = transition(
            connection, first, WorkerAttemptState.IDENTIFIED, store.observe()[1],
            pid=123, pgid=123, sid=123, process_start=42,
        )
        transition(connection, identified, state, store.observe()[1])
    with pytest.raises(sqlite3.IntegrityError, match="admission"):
        admit_attempt(connection, admission(store, subject, attempt=2))
    assert read_attempt(connection, subject.execution_id, 2) is None


@pytest.mark.parametrize("change", [
    {"attempt": 2}, {"generation": "f" * 64}, {"start": "not-a-commit"},
    {"root_device": -1}, {"root_inode": 0}, {"launch_id": "x" * 32},
    {"state": WorkerAttemptState.CLOSED}, {"pid": 1},
])
def test_invalid_admission_rolls_back_without_authority(native, change):
    store, subject, connection = native
    with pytest.raises(sqlite3.IntegrityError):
        admit_attempt(connection, admission(store, subject, **change))
    assert not connection.in_transaction
    assert read_attempt(connection, subject.execution_id) is None


def test_lost_admission_acknowledgement_and_precommit_cut_survive_sqlite_restart(
    native,
):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.rollback()
    reader = store._connect(read_only=True)
    try:
        assert read_attempt(reader, subject.execution_id) is None
        admit_attempt(connection, first)
        assert read_attempt(reader, subject.execution_id) is None
        connection.commit()  # Acknowledgement can now be lost.
        assert read_attempt(reader, subject.execution_id) == first
        with pytest.raises(WorkerAttemptError, match="revision changed"):
            admit_attempt(connection, first)
        assert read_attempt(reader, subject.execution_id) == first
    finally:
        reader.close()


def test_pending_with_admitted_worker_is_refused_without_projection(native):
    from native_worker_support import admit_native

    from devlegate.runtime_store import RuntimeStoreError

    store, subject, connection = native
    worker = admission(store, subject)
    admit_native(store, worker)
    state = store.load()
    state.update(phase="agent_pending", execution_stage=None)
    store.replace(state)  # Deliberately corrupt an otherwise atomic boundary.
    reopened = SQLiteRuntimeStore(store.path.parent, "project")
    with pytest.raises(RuntimeStoreError, match="pending execution has admitted"):
        reopened.load()
    assert read_attempt(connection, subject.execution_id) == worker
    assert json.loads(connection.execute(
        "SELECT payload FROM runtime_state WHERE id = 1",
    ).fetchone()[0]) == state


def test_known_return_and_report_commit_atomically_without_retry_permission(native):
    from devlegate.execution_result import build_execution_report
    from devlegate.runtime_store import RuntimeStoreError
    from devlegate.worker_egress import WorkerClaim, WorkerRunResult

    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    report = replace(build_execution_report(
        execution_id=first.execution_id, ticket_id=subject.ticket_id,
        code_base_head=subject.effective_base,
        control_head=store.execution(first.execution_id).admitted_control,
        execution_branch=subject.local_ref.removeprefix("refs/heads/"),
        execution_path=subject.worktree_path,
        workspace_head=None,
        run=WorkerRunResult(0, None, WorkerClaim("completed", "known", (), ()), None),
    ), resource_generation=subject.generation)
    state = {**store.load(), "phase": "agent_running",
             "execution_stage": "worker-launch",
             "execution_id": first.execution_id, "execution_start_head": first.start,
             "pending_execution_report": report.as_dict()}
    invalid = {**state, "pending_execution_report": replace(
        report, resource_generation="f" * 64,
    ).as_dict()}
    before = store.observe()
    with pytest.raises(RuntimeStoreError, match="differs from exact pending attempt"):
        store.record_worker_return(invalid, (first, 0, (1, 99)),
                                   expected_revision=before[1])
    assert store.observe() == before
    assert store.worker_attempt(first.execution_id) == first
    store.record_worker_return(state, (first, 0, (1, 99)),
                               expected_revision=before[1])
    known = store.worker_attempt(first.execution_id)
    assert known.returncode == 0 and not known.settled
    assert store.load()["pending_execution_report"] == report.as_dict()
    with pytest.raises(RuntimeStoreError, match="differs from exact pending attempt"):
        store.record_worker_return(state, (known, 7, (1, 99)),
                                   expected_revision=store.observe()[1])
    with pytest.raises(sqlite3.IntegrityError, match="admission"):
        admit_attempt(connection, admission(store, subject, attempt=2))
    assert store.worker_attempt(first.execution_id) == known


@pytest.mark.parametrize("kind,delays", [
    ("transient", (5, 15, 45, None, None, None)),
    ("allowance-exhausted", (120, 120, 60, None, 120, None)),
    ("mixed", (120, 120, 120, 5, 15, 45, None, 120, None, None)),
])
def test_interrupted_return_is_atomic_immutable_and_has_finite_native_budget(
    native, monkeypatch, kind, delays,
):
    """Ordinary-return refusal misses timed/unknown exact interruption grants.

    The transient budget cannot prove repeated allowance facts each buy one
    continuation, or that unknown restoration requires a consumed scoped grant.
    The mixed history proves quota starts neither spend nor reset that budget;
    a closed admission between fact and START must not hide the charged policy.
    """
    from devlegate.execution_result import build_execution_report
    from devlegate.runtime import _retry_request_fingerprint
    from devlegate.worker_egress import WorkerRunResult

    store, subject, connection = native
    clock = [1000.0]
    monkeypatch.setattr("devlegate.worker_attempt.time.time", lambda: clock[0])
    number = 0
    for index, delay in enumerate(delays):
        number += 1
        current_kind = ("allowance-exhausted" if index in {0, 1, 2, 7} else
                        "transient") if kind == "mixed" else kind
        ordinary = index == len(delays) - 1
        worker = admission(store, subject, attempt=number)
        if index and delays[index - 1] is None:
            previous = store.worker_attempt(worker.execution_id)
            grant = NoStartDispatch(
                worker.execution_id, store.execution(worker.execution_id).cycle_id,
                worker.generation, previous.attempt, previous.launch_id,
                worker.start, worker.launch_id,
            )
            state = {**store.load(), "mutable_receipts": {"one-launch": {
                "method": "retry", "fingerprint": _retry_request_fingerprint(
                    subject.ticket_id,
                ), "accepted": True, "ticket_id": subject.ticket_id,
                "execution_id": worker.execution_id, "no_start_dispatch": asdict(grant),
            }}}
            store.replace(state, expected_revision=store.observe()[1])
            worker = replace(worker, owner_revision=store.observe()[1])
            assert store.no_start_eligibility(store.load()).grant == grant
        admit_attempt(connection, worker)
        connection.commit()
        worker = transition(
            connection, worker, WorkerAttemptState.IDENTIFIED, store.observe()[1],
            pid=123, pgid=123, sid=123, process_start=42,
        )
        report = replace(build_execution_report(
            execution_id=worker.execution_id, ticket_id=subject.ticket_id,
            code_base_head=subject.effective_base,
            control_head=store.execution(worker.execution_id).admitted_control,
            execution_branch=subject.local_ref.removeprefix("refs/heads/"),
            execution_path=subject.worktree_path, workspace_head=None,
            run=WorkerRunResult(1, None, None, "no report"),
        ), resource_generation=subject.generation)
        state = {**store.load(), "pending_execution_report": report.as_dict()}
        fact = WorkerInterruption(worker.execution_id, worker.attempt,
                                  "ses_same", current_kind, clock[0],
                                  (clock[0] + delay if delay is not None
                                   and current_kind == "allowance-exhausted" else None),
                                  store.observe()[1])
        # A fact without a durable first return cannot buy admission.
        with pytest.raises(sqlite3.IntegrityError, match="permission"):
            connection.execute(
                "INSERT INTO worker_attempt_interruption VALUES (?, ?, ?, ?, ?, ?, ?)",
                tuple(getattr(fact, f) for f in fact.__dataclass_fields__),
            )
        connection.rollback()
        store.record_worker_return(state, (worker, 1, (1, 99)),
                                   expected_revision=fact.owner_revision,
                                   interruption=None if ordinary else fact)
        known = store.worker_attempt(worker.execution_id)
        assert read_interruption(connection, worker.execution_id, number) == (
            None if ordinary else fact
        )
        with pytest.raises(sqlite3.IntegrityError, match="admission"):
            admit_attempt(connection, admission(store, subject, attempt=number + 1))
        # Return is known but retirement remains an independent barrier.
        retired = transition(connection, known, WorkerAttemptState.RETIRED,
                             store.observe()[1])
        if ordinary:
            # Earlier interruption facts cannot authorize another launch after
            # a later ordinary return, even after an explicit one-shot retry.
            assert store.no_start_eligibility(store.load()).session_id is None
            with pytest.raises(sqlite3.IntegrityError, match="admission"):
                admit_attempt(connection, admission(store, subject, attempt=number + 1))
            connection.rollback()
            continue
        reopened = SQLiteRuntimeStore(store.path.parent, "project")
        pending = reopened.load()
        assert pending["phase"] == "agent_pending"
        assert pending["pending_execution_report"] is None
        eligibility = reopened.no_start_eligibility(pending)
        assert eligibility.session_id == "ses_same"
        assert eligibility.worker == retired
        if delay is None:
            assert "exhausted" in eligibility.reason
            with pytest.raises(WorkerAttemptError, match="exhausted"):
                admit_attempt(connection, admission(store, subject, attempt=number + 1))
        else:
            assert eligibility.due == clock[0] + delay
            with pytest.raises(WorkerAttemptError, match="due"):
                admit_attempt(connection, admission(store, subject, attempt=number + 1))
            clock[0] += delay
            assert reopened.no_start_eligibility(pending).reason is None
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute("DELETE FROM worker_attempt_interruption")
        connection.rollback()
        if kind == "mixed" and index == 3:
            # A due transient grant survives a no-start/closed receipt without
            # being charged until a later attempt actually reaches START.
            number += 1
            closed = admission(store, subject, attempt=number)
            admit_attempt(connection, closed)
            connection.commit()
            transition(connection, closed, WorkerAttemptState.CLOSED,
                       store.observe()[1])
    assert connection.execute(
        "SELECT count(*), count(DISTINCT session_id) FROM worker_attempt_interruption",
    ).fetchone() == (len(delays) - 1, 1)


def test_revision_read_failure_rolls_back_the_admission_transaction(native):
    store, subject, connection = native
    first = admission(store, subject)

    def deny_revision(action, table, column, _database, _source):
        if action == sqlite3.SQLITE_READ and (table, column) == (
            "runtime_state", "revision",
        ):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    connection.set_authorizer(deny_revision)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="prohibited"):
            admit_attempt(connection, first)
        assert not connection.in_transaction
    finally:
        connection.set_authorizer(None)
    assert read_attempt(connection, subject.execution_id) is None


def test_revision_latest_execution_and_custody_gate_mutations_but_not_history(native):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    store.replace({"phase": "agent_pending"}, expected_revision=store.observe()[1])
    with pytest.raises(WorkerAttemptError, match="revision changed"):
        advance_attempt(connection, first,
                        replace(first, state=WorkerAttemptState.CLOSED),
                        expected_revision=first.owner_revision)
    closed = transition(connection, first, WorkerAttemptState.CLOSED,
                        store.observe()[1])
    successor = replace(subject, execution_id="second")
    admit(store, successor, cycle=subject.execution_id)
    with pytest.raises(WorkerAttemptError, match="not the current admission"):
        admit_attempt(connection, admission(store, subject, attempt=2))
    store.retire_custody(subject.generation, settled=False,
                        execution_id=successor.execution_id,
                        expected_revision=store.observe()[1])
    with pytest.raises(sqlite3.IntegrityError, match="admission"):
        admit_attempt(connection, admission(store, successor))
    assert read_attempt(connection, subject.execution_id) == closed


def test_advanced_installation_requires_linked_settled_execution_before_admission(
    native,
):
    store, subject, connection = native
    target = operation(subject)
    reserve(store, subject, target)
    with pytest.raises(sqlite3.IntegrityError, match="admission"):
        admit_attempt(connection, admission(store, target))
    assert read_attempt(connection, target.execution_id) is None
    assert read_attempt(connection, subject.execution_id) is None
    install(store, target, applied=True, settled=True)
    with pytest.raises(sqlite3.IntegrityError, match="admission"):
        admit_attempt(connection, admission(store, target))
    admit(store, target, cycle=subject.execution_id)
    first = admission(store, target, start="f" * 40)
    admit_attempt(connection, first)
    connection.rollback()
    assert read_attempt(connection, target.execution_id) is None
    admit_attempt(connection, first)
    connection.commit()
    closed = transition(connection, first, WorkerAttemptState.CLOSED,
                        store.observe()[1])
    # Closed is an admitted attempt, not an unlaunched installation. Historical
    # START is the installed checkpoint, not the execution's admitted code base.
    assert read_attempt(connection, target.execution_id) == closed
    assert closed.start == "f" * 40 != target.effective_base
    assert read_attempt(connection, subject.execution_id) is None


def test_historical_identified_fact_has_no_mutation_permission(native):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    identified = transition(
        connection, first, WorkerAttemptState.IDENTIFIED, store.observe()[1],
        pid=123, pgid=123, sid=123, process_start=42,
    )
    successor = replace(subject, execution_id="second")
    admit(store, successor, cycle=subject.execution_id)
    with pytest.raises(sqlite3.IntegrityError, match="transition"):
        advance_attempt(connection, identified,
                        replace(identified, state=WorkerAttemptState.RETIRED),
                        expected_revision=store.observe()[1])
    assert read_attempt(connection, subject.execution_id) == identified


@pytest.mark.parametrize("change", [
    {"start": "f" * 40}, {"generation": "f" * 64},
    {"launch_root": "/foreign"}, {"containment_id": "foreign"},
    {"root_inode": 999}, {"owner_revision": "sqlite:999"},
    {"launch_boot": "foreign"}, {"pid": 124}, {"process_start": 99},
])
def test_identity_and_admission_are_append_only(native, change):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    identified = transition(
        connection, first, WorkerAttemptState.IDENTIFIED, store.observe()[1],
        pid=123, pgid=123, sid=123, process_start=42,
    )
    with pytest.raises(sqlite3.IntegrityError):
        advance_attempt(
            connection, identified,
            replace(identified, state=WorkerAttemptState.RETIRED, **change),
            expected_revision=store.observe()[1],
        )
    assert read_attempt(connection, subject.execution_id) == identified
    with pytest.raises(sqlite3.IntegrityError, match="already assigned|admission"):
        connection.execute(
            "INSERT OR REPLACE INTO worker_attempt SELECT * FROM worker_attempt",
        )
    connection.rollback()
    with pytest.raises(sqlite3.IntegrityError, match="retained"):
        connection.execute("DELETE FROM worker_attempt")
    connection.rollback()


def test_stall_is_exact_immutable_typed_evidence_and_never_retirement(native):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    observed = WorkerStall(subject.execution_id, 1, store.observe()[1], 60.5, 1, 2)
    with pytest.raises(sqlite3.IntegrityError, match="permission"):
        record_stall(connection, observed)
    identified = transition(
        connection, first, WorkerAttemptState.IDENTIFIED, store.observe()[1],
        pid=123, pgid=123, sid=123, process_start=42,
    )
    record_stall(connection, observed)
    connection.commit()
    assert read_stall(connection, subject.execution_id, 1) == observed
    assert read_stall(connection, subject.execution_id, 2) is None
    assert not read_attempt(connection, subject.execution_id).settled
    with pytest.raises(sqlite3.IntegrityError, match="permission"):
        record_stall(connection, observed)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        connection.execute("UPDATE worker_attempt_stall SET idle_seconds = 0")
    connection.rollback()
    retired = transition(connection, identified, WorkerAttemptState.RETIRED,
                         store.observe()[1])
    assert retired.settled
    assert read_stall(connection, subject.execution_id, 1) == observed


@pytest.mark.parametrize("change", [
    {"execution_id": "foreign"}, {"boot_id": "foreign"},
    {"containment_id": "foreign"}, {"containment_id": None},
    {"pgid": 124}, {"sid": 124}, {"start_time": -1},
])
def test_capture_rejects_foreign_or_invalid_process_identity(native, change):
    store, subject, connection = native
    first = admission(store, subject)
    admit_attempt(connection, first)
    connection.commit()
    identity = replace(WorkerProcessIdentity(
        first.execution_id, 123, 123, 123, first.launch_boot, 42,
        first.containment_id,
    ), **change)
    with pytest.raises((WorkerAttemptError, sqlite3.IntegrityError)):
        identify_attempt(connection, first, identity,
                         expected_revision=store.observe()[1])
    assert read_attempt(connection, subject.execution_id) == first
    assert not connection.in_transaction


def test_real_spawn_failure_is_retired_before_distinct_same_execution_retry(
    native, tmp_path,
):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    store, subject, connection = native
    provider = LinuxCgroupContainmentProvider()
    previous_launch = None
    for number in (1, 2):
        launch_id = uuid.uuid4().hex
        launch = provider.launch_evidence(launch_id)
        current = admission(
            store, subject, attempt=number, launch_id=launch_id,
            containment_id=launch["containment"], launch_root=launch["root"],
            root_device=launch["identity"][0], root_inode=launch["identity"][1],
            launch_boot=launch["boot"],
        )
        assert current.launch_id != previous_launch
        admit_attempt(connection, current)
        connection.commit()
        boundary = provider.create(launch_id)
        process = None
        try:
            command = [sys.executable, "-c", "pass"]
            if number == 1:
                result = _run_opencode(
                    command, "", cwd=tmp_path / "absent", containment=boundary,
                    execution_id=subject.execution_id, show_worker_output=False,
                )
                assert not result.process_started
                assert result.worker_group_retired
                assert result.transport_error
                assert provider.observe(launch["containment"]) == "absent"
                failed = transition(
                    connection, current, WorkerAttemptState.LAUNCH_FAILED,
                    store.observe()[1],
                )
                assert failed.settled and failed.pid is None
            else:
                process = boundary.spawn(command, start_new_session=True)
                assert process.wait(timeout=5) == 0
                assert boundary.wait_empty(5)
                # This fast command has no captured identity. Known exit and
                # exact independent containment retirement, not matching HEAD,
                # permit the terminal fast-exit fact.
                fast = transition(connection, current, WorkerAttemptState.FAST_EXIT,
                                  store.observe()[1], returncode=0)
                assert fast.settled
                assert read_attempt(connection, subject.execution_id, 1) == failed
                assert read_attempt(connection, subject.execution_id, 2) == fast
        finally:
            if provider.observe(launch["containment"]) != "absent":
                boundary.force_terminate()
            if process is not None:
                process.wait(timeout=5)
            if boundary.path.exists():
                assert boundary.wait_empty(5)
                boundary.destroy()
        previous_launch = launch_id


def test_real_contained_process_and_native_identity_result_acknowledgement_cuts(
    native, tmp_path,
):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    store, subject, connection = native
    provider = LinuxCgroupContainmentProvider()
    launch_id = uuid.uuid4().hex
    launch = provider.launch_evidence(launch_id)
    first = admission(
        store, subject, launch_id=launch_id, containment_id=launch["containment"],
        launch_root=launch["root"], root_device=launch["identity"][0],
        root_inode=launch["identity"][1], launch_boot=launch["boot"],
    )
    admit_attempt(connection, first)
    connection.commit()
    boundary = provider.create(launch_id)
    ready, finish = tmp_path / "ready", tmp_path / "finish"
    process = None
    reader = store._connect(read_only=True)
    try:
        process = boundary.spawn([
            sys.executable, "-c",
            "import pathlib,sys,time; pathlib.Path(sys.argv[1]).touch(); "
            "exec('while not pathlib.Path(sys.argv[2]).exists(): time.sleep(0.01)')",
            str(ready), str(finish),
        ], start_new_session=True)
        deadline = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.exists()
        identity = _capture_worker_identity(process, subject.execution_id,
                                            boundary.identity)
        assert identity.boot_id == first.launch_boot
        identified = identify_attempt(connection, first, identity,
                                      expected_revision=store.observe()[1])
        connection.rollback()  # Owner loss before identity commit.
        assert read_attempt(reader, subject.execution_id) == first
        assert restarted_observation(store, subject.execution_id) == (
            "admitted", None, first.start, None,
        )
        assert provider.observe(first.containment_id) == "matching-live"
        assert observe_worker_identity(identity, exact_leader=True) == "matching-live"
        assert identify_attempt(connection, first, identity,
                                expected_revision=store.observe()[1]) == identified
        connection.commit()  # Identity commit, lost owner acknowledgement.
        assert read_attempt(reader, subject.execution_id) == identified
        assert restarted_observation(store, subject.execution_id) == (
            "identified", identity.pid, first.start, None,
        )
        with pytest.raises(sqlite3.IntegrityError, match="admission"):
            admit_attempt(connection, admission(store, subject, attempt=2))
        finish.touch()
        assert process.wait(timeout=5) == 0
        assert boundary.wait_empty(5)
        assert observe_worker_identity(identity, exact_leader=True) == "absent"
        assert provider.observe_bound(launch, boundary.directory_identity) == "empty"
        boundary.destroy()
        retired = replace(identified, state=WorkerAttemptState.RETIRED, returncode=0)
        advance_attempt(connection, identified, retired,
                        expected_revision=store.observe()[1])
        connection.rollback()  # Retirement before durable result commit.
        assert read_attempt(reader, subject.execution_id) == identified
        assert provider.observe_bound(launch, boundary.directory_identity) == "absent"
        advance_attempt(connection, identified, retired,
                        expected_revision=store.observe()[1])
        connection.commit()  # Result commit, lost acknowledgement.
        assert read_attempt(reader, subject.execution_id) == retired
        assert restarted_observation(store, subject.execution_id) == (
            "retired", identity.pid, first.start, 0,
        )
        with pytest.raises(WorkerAttemptError, match="stale or foreign"):
            advance_attempt(connection, identified, retired,
                            expected_revision=store.observe()[1])
    finally:
        reader.close()
        finish.touch()
        if boundary.path.exists():
            boundary.force_terminate()
        if process is not None:
            process.wait(timeout=5)
        if boundary.path.exists():
            assert boundary.wait_empty(5)
        boundary.destroy()
