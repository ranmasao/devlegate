# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Native owner facts for one admitted worker launch, never liveness proof.

The launch key is distinct from the execution key: a closed admission or a
proved failed launch may be followed by another launch in the same execution.
Only the trusted owner records these observations. The worker does not receive
a database capability.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from devlegate.worker_supervisor import WorkerProcessIdentity


class WorkerAttemptState(StrEnum):
    ADMITTED = "admitted"
    IDENTIFIED = "identified"
    CLOSED = "closed"
    LAUNCH_FAILED = "launch-failed"
    FAST_EXIT = "fast-exit"
    RETIRED = "retired"


@dataclass(frozen=True)
class WorkerAttempt:
    execution_id: str
    attempt: int
    launch_id: str
    generation: str
    start: str
    owner_revision: str
    state: WorkerAttemptState
    containment_id: str
    launch_root: str
    root_device: int
    root_inode: int
    launch_boot: str
    pid: int | None = None
    pgid: int | None = None
    sid: int | None = None
    process_start: int | None = None
    returncode: int | None = None
    boundary_device: int | None = None
    boundary_inode: int | None = None

    @property
    def identity(self) -> dict[str, object] | None:
        if self.pid is None:
            return None
        return {"execution_id": self.execution_id, "pid": self.pid,
                "pgid": self.pgid, "sid": self.sid, "boot_id": self.launch_boot,
                "start_time": self.process_start, "containment_id": self.containment_id}

    @property
    def launch_evidence(self) -> dict[str, object]:
        return {"root": self.launch_root,
                "identity": [self.root_device, self.root_inode],
                "boot": self.launch_boot, "containment": self.containment_id}

    @property
    def settled(self) -> bool:
        return self.state in {
            WorkerAttemptState.CLOSED, WorkerAttemptState.LAUNCH_FAILED,
            WorkerAttemptState.FAST_EXIT, WorkerAttemptState.RETIRED,
        }


@dataclass(frozen=True)
class WorkerStall:
    execution_id: str
    attempt: int
    owner_revision: str
    idle_seconds: float
    boundary_device: int
    boundary_inode: int


@dataclass(frozen=True)
class WorkerInterruption:
    execution_id: str
    attempt: int
    session_id: str
    kind: str
    observed_at: float
    reset_at: float | None
    owner_revision: str


class WorkerAttemptError(ValueError):
    """The owner observation cannot advance the exact admitted attempt."""


@dataclass(frozen=True)
class NoStartDispatch:
    """Immutable evidence in an accepted retry receipt; launch_id consumes it."""

    execution_id: str
    cycle_id: str
    generation: str
    prior_attempt: int
    prior_launch_id: str
    start: str
    launch_id: str

    @classmethod
    def restore(cls, value):
        if (not isinstance(value, dict) or set(value) != set(cls.__dataclass_fields__)
                or type(value.get("prior_attempt")) is not int
                or value["prior_attempt"] < 1
                or any(not isinstance(value[k], str) or not value[k]
                       for k in cls.__dataclass_fields__ if k != "prior_attempt")):
            raise WorkerAttemptError("invalid no-start retry binding")
        return cls(**value)


NO_START_HOLD = (
    "worker did not start: two proved launch rejections; automatic retry "
    "allowance exhausted. Correct the local launch prerequisite, then run "
    "devlegate retry <ticket-id> to retry once with this execution and WIP"
)


@dataclass(frozen=True)
class NoStartEligibility:
    worker: WorkerAttempt | None = None
    reason: str | None = None
    grant: NoStartDispatch | None = None
    session_id: str | None = None
    due: float | None = None


def no_start_eligibility(connection, state) -> NoStartEligibility:
    """One derived dispatch decision, also checked inside native admission.

    This is not a resource, workflow, containment or lifecycle proof. Those gates
    remain with the serialized owner and the native admission constraints.
    """
    execution = state.get("execution_id")
    if not execution or state.get("phase") not in {"agent_pending", "agent_running"}:
        return NoStartEligibility()
    worker = read_attempt(connection, execution)
    if worker is None:
        return NoStartEligibility()
    interruptions = connection.execute(
        "SELECT i.session_id, i.observed_at, i.kind, i.reset_at "
        "FROM worker_attempt_interruption i "
        "JOIN worker_attempt a USING (execution_id, attempt) "
        "WHERE i.execution_id = ? ORDER BY i.attempt DESC", (execution,),
    ).fetchall()
    continued = bool(interruptions)
    if worker.state not in {
        WorkerAttemptState.CLOSED, WorkerAttemptState.LAUNCH_FAILED,
    } and not (continued and worker.settled and read_interruption(
        connection, execution, worker.attempt,
    ) is not None):
        return NoStartEligibility()
    if (state.get("execution_interruption_kind") is not None
            or state.get("manual_retry_required") is not None):
        return NoStartEligibility(worker, (
                                  "provider continuation requires explicit retry"
                                  if continued else "no-start execution was cancelled; "
                                  "inspect the cancellation before operator retry"),
                                  session_id=interruptions[0][0] if continued else None)
    reset = state.get("ticket_reset") or {}
    if reset and (reset.get("status") not in {"queued", "started"}
                  or reset.get("status") == "queued" and (
                      reset.get("fresh_execution_id") != execution
                      or reset.get("fresh_generation") != worker.generation
                  )):
        return NoStartEligibility(worker, "ticket reset takes priority over retry")
    rejected = connection.execute(
        "SELECT count(*) FROM worker_attempt WHERE execution_id = ? "
        "AND state = 'launch-failed'", (execution,),
    ).fetchone()[0]
    if rejected < 2 and not continued:
        return NoStartEligibility(worker)
    subject = connection.execute(
        "SELECT e.cycle_id, c.ticket_id FROM execution e JOIN cycle c USING (cycle_id) "
        "WHERE e.execution_id = ? AND c.closed = 0 AND c.latest_execution_id = ?",
        (execution, execution),
    ).fetchone()
    grants = []
    fingerprint = (hashlib.sha256(json.dumps(
        {"method": "retry", "payload": {"ticket_id": subject[1]}},
        sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest() if subject is not None else None)
    # Hosted retry binds its published subject before waiting. Direct owner
    # retry has no waiting interval; both consume this same exact native grant.
    bound_fingerprint = (hashlib.sha256(json.dumps({
        "method": "retry", "payload": {
            "ticket_id": subject[1], "expected_execution": execution,
            "expected_cycle": subject[0], "expected_generation": worker.generation,
        },
    }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if subject is not None else None)
    for receipt in state.get("mutable_receipts", {}).values():
        value = receipt.get("no_start_dispatch")
        if value is None:
            continue
        grant = NoStartDispatch.restore(value)
        if (subject is not None and receipt.get("method") == "retry"
                and receipt.get("accepted") is True
                and receipt.get("fingerprint") in {fingerprint, bound_fingerprint}
                and receipt.get("ticket_id") == subject[1]
                and receipt.get("execution_id") == execution
                and (grant.execution_id, grant.cycle_id, grant.generation,
                     grant.prior_attempt, grant.prior_launch_id, grant.start) == (
                         execution, subject[0], worker.generation, worker.attempt,
                         worker.launch_id, worker.start,
                     ) and not connection.execute(
                         "SELECT 1 FROM worker_attempt WHERE launch_id = ?",
                         (grant.launch_id,),
                     ).fetchone()):
            grants.append(grant)
    if len(grants) > 1:
        raise WorkerAttemptError("conflicting no-start retry receipts")
    if grants:
        return NoStartEligibility(worker, grant=grants[0],
                                  session_id=interruptions[0][0] if continued else None)
    if not continued:
        return NoStartEligibility(worker, NO_START_HOLD)
    session, observed, kind, reset_at = interruptions[0]
    if kind == "allowance-exhausted" and rejected < 2:
        if reset_at is None:
            return NoStartEligibility(
                worker, "provider allowance exhausted; restoration unknown; "
                "explicit scoped retry required", session_id=session,
            )
        due = max(observed + 60, reset_at)
        return NoStartEligibility(
            worker, (f"provider allowance exhausted; restoration known; "
                     f"continuation due at {due:.3f}" if time.time() < due else None),
            session_id=session, due=due,
        )
    # Charge a started continuation to the latest preceding interruption, not
    # to intervening CLOSED/no-start admissions or another policy's deadlines.
    # Derive the lifetime budget from immutable history, including manual retries.
    started = connection.execute(
        "SELECT count(*) FROM worker_attempt a WHERE a.execution_id = ? "
        "AND a.state IN ('identified', 'retired', 'fast-exit') AND 'transient' = "
        "(SELECT i.kind FROM worker_attempt_interruption i "
        "WHERE i.execution_id = a.execution_id AND i.attempt < a.attempt "
        "ORDER BY i.attempt DESC LIMIT 1)",
        (execution,),
    ).fetchone()[0]
    if kind != "transient" or started >= 3 or rejected >= 2:
        return NoStartEligibility(worker, "provider interruption held; automatic "
                                  "continuation allowance exhausted; retry explicitly "
                                  "to launch once with this execution and WIP",
                                  session_id=session)
    due = observed + (5, 15, 45)[started]
    return NoStartEligibility(
        worker, (f"transient provider interruption; continuation due at {due:.3f}"
                 if time.time() < due else None), session_id=session, due=due,
    )


_ATTEMPT_FIELDS = tuple(WorkerAttempt.__dataclass_fields__)


def read_attempt(
    connection: sqlite3.Connection, execution_id: str, attempt: int | None = None,
) -> WorkerAttempt | None:
    """Historical observation is permitted; it grants no mutation permission."""
    selection = "execution_id = ?"
    parameters: tuple = (execution_id,)
    if attempt is not None:
        selection += " AND attempt = ?"
        parameters += (attempt,)
    row = connection.execute(
        "SELECT " + ", ".join(_ATTEMPT_FIELDS)
        + " FROM worker_attempt WHERE " + selection
        + " ORDER BY attempt DESC LIMIT 1", parameters,
    ).fetchone()
    if row is None:
        return None
    values = dict(zip(_ATTEMPT_FIELDS, row, strict=True))
    values["state"] = WorkerAttemptState(values["state"])
    return WorkerAttempt(**values)


def _begin(connection: sqlite3.Connection, expected_revision: str) -> None:
    """Leave commit to the existing owner store, including its fault cuts."""
    if connection.in_transaction:
        raise WorkerAttemptError("worker effect requires its own admission transaction")
    connection.execute("BEGIN IMMEDIATE")
    try:
        revision = connection.execute(
            "SELECT revision FROM runtime_state WHERE id = 1",
        ).fetchone()
        if revision is None or expected_revision != f"sqlite:{revision[0]}":
            raise WorkerAttemptError("owner revision changed before worker effect")
    except Exception:
        connection.rollback()
        raise


def admit_attempt(connection: sqlite3.Connection, admission: WorkerAttempt) -> None:
    """Bind all pre-launch facts atomically; the caller must commit before spawn.

    A lost acknowledgement must be resolved by reading the launch key. Calling
    admission again is not a replay permission, even with identical arguments.
    """
    if not connection.in_transaction:
        _begin(connection, admission.owner_revision)
    else:
        revision = connection.execute(
            "SELECT revision FROM runtime_state WHERE id = 1",
        ).fetchone()
        if revision is None or admission.owner_revision != f"sqlite:{revision[0]}":
            raise WorkerAttemptError("owner revision changed before worker effect")
    try:
        row = connection.execute(
            "SELECT payload FROM runtime_state WHERE id = 1",
        ).fetchone()
        state = json.loads(row[0])
        eligibility = no_start_eligibility(connection, state)
        prior = read_attempt(connection, admission.execution_id)
        if (prior is not None and prior.state in {
            WorkerAttemptState.CLOSED, WorkerAttemptState.LAUNCH_FAILED,
        } and eligibility.worker != prior):
            raise WorkerAttemptError("no-start dispatch is not the current admission")
        if eligibility.worker is not None:
            if eligibility.reason is not None:
                raise WorkerAttemptError(eligibility.reason)
            if (admission.execution_id != eligibility.worker.execution_id
                    or admission.generation != eligibility.worker.generation
                    or admission.start != eligibility.worker.start
                    or eligibility.grant is not None
                    and admission.launch_id != eligibility.grant.launch_id):
                raise WorkerAttemptError(
                    "no-start dispatch differs from retry authority",
                )
        connection.execute(
            "INSERT INTO worker_attempt (" + ", ".join(_ATTEMPT_FIELDS)
            + ") VALUES (" + ", ".join("?" for _ in _ATTEMPT_FIELDS) + ")",
            tuple(getattr(admission, name) for name in _ATTEMPT_FIELDS),
        )
    except Exception:
        connection.rollback()
        raise


def advance_attempt(
    connection: sqlite3.Connection, before: WorkerAttempt, after: WorkerAttempt, *,
    expected_revision: str,
) -> None:
    """Record an exact owner's observation; SQL never substitutes for observing OS.

    This function does not authorize launch, signal, cleanup or attach. In
    particular, admitted -> fast-exit/launch-failed requires independent trusted
    supervisor retirement evidence, and identified -> retired requires exact
    containment plus leader absence or supervised return. Unknown stays admitted
    or identified. Operator disposition requires a separate authorized boundary.
    """
    _begin(connection, expected_revision)
    try:
        if (before.execution_id, before.attempt, before.launch_id) != (
            after.execution_id, after.attempt, after.launch_id,
        ) or read_attempt(connection, before.execution_id, before.attempt) != before:
            raise WorkerAttemptError("worker attempt observation is stale or foreign")
        changed = connection.execute(
            "UPDATE worker_attempt SET "
            + ", ".join(f"{name} = ?" for name in _ATTEMPT_FIELDS)
            + " WHERE execution_id = ? AND attempt = ? AND launch_id = ?",
            (*(getattr(after, name) for name in _ATTEMPT_FIELDS),
             before.execution_id, before.attempt, before.launch_id),
        )
        if changed.rowcount != 1:
            raise WorkerAttemptError("worker attempt no longer exists")
    except Exception:
        connection.rollback()
        raise


def identify_attempt(
    connection: sqlite3.Connection, admission: WorkerAttempt,
    identity: WorkerProcessIdentity, *, expected_revision: str,
) -> WorkerAttempt:
    """Bind the captured process to the exact precommitted launch boundary."""
    if (
        admission.state != WorkerAttemptState.ADMITTED
        or identity.execution_id != admission.execution_id
        or identity.containment_id != admission.containment_id
        or identity.boot_id != admission.launch_boot
    ):
        raise WorkerAttemptError("captured worker identity differs from admission")
    identified = replace(
        admission, state=WorkerAttemptState.IDENTIFIED, pid=identity.pid,
        pgid=identity.pgid, sid=identity.sid, process_start=identity.start_time,
    )
    advance_attempt(connection, admission, identified,
                    expected_revision=expected_revision)
    return identified


def record_stall(connection: sqlite3.Connection, stall: WorkerStall) -> None:
    """Keep the watchdog's unique evidence on the exact identified attempt."""
    if not math.isfinite(stall.idle_seconds):
        raise WorkerAttemptError("worker stall idle interval must be finite")
    _begin(connection, stall.owner_revision)
    try:
        connection.execute(
            "INSERT INTO worker_attempt_stall VALUES (?, ?, ?, ?, ?, ?)",
            (stall.execution_id, stall.attempt, stall.owner_revision,
             stall.idle_seconds, stall.boundary_device, stall.boundary_inode),
        )
    except Exception:
        connection.rollback()
        raise


def read_stall(
    connection: sqlite3.Connection, execution_id: str, attempt: int,
) -> WorkerStall | None:
    row = connection.execute(
        "SELECT execution_id, attempt, owner_revision, idle_seconds, "
        "boundary_device, boundary_inode FROM worker_attempt_stall "
        "WHERE execution_id = ? AND attempt = ?", (execution_id, attempt),
    ).fetchone()
    return None if row is None else WorkerStall(*row)


def record_interruption(connection, interruption: WorkerInterruption) -> None:
    """Only called inside the first actual-return transaction, never a later save."""
    if not connection.in_transaction:
        raise WorkerAttemptError("interruption requires the worker return transaction")
    connection.execute(
        "INSERT INTO worker_attempt_interruption VALUES (?, ?, ?, ?, ?, ?, ?)",
        tuple(getattr(interruption, name)
              for name in WorkerInterruption.__dataclass_fields__),
    )


def read_interruption(connection, execution_id, attempt=None):
    row = connection.execute(
        "SELECT execution_id, attempt, session_id, kind, observed_at, reset_at, "
        "owner_revision FROM worker_attempt_interruption "
        "WHERE execution_id = ? "
        + ("" if attempt is None else "AND attempt = ? ")
        + "ORDER BY attempt DESC LIMIT 1",
        (execution_id,) if attempt is None else (execution_id, attempt),
    ).fetchone()
    return None if row is None else WorkerInterruption(*row)


WORKER_ATTEMPT_SCHEMA = {
    "worker_attempt": (
        "CREATE TABLE worker_attempt ("
        "execution_id TEXT NOT NULL REFERENCES execution(execution_id), "
        "attempt INTEGER NOT NULL CHECK (typeof(attempt) = 'integer' AND attempt > 0), "
        "launch_id TEXT NOT NULL UNIQUE CHECK (length(launch_id) = 32 "
        "AND launch_id NOT GLOB '*[^0-9a-f]*'), "
        "generation TEXT NOT NULL REFERENCES resource_intent(generation), "
        "start TEXT NOT NULL CHECK (length(start) = 40 "
        "AND start NOT GLOB '*[^0-9a-f]*'), "
        "owner_revision TEXT NOT NULL CHECK (length(owner_revision) > 0), "
        "state TEXT NOT NULL CHECK (state IN "
        "('admitted', 'identified', 'closed', 'launch-failed', "
        "'fast-exit', 'retired')), "
        "containment_id TEXT NOT NULL UNIQUE CHECK (length(containment_id) > 0), "
        "launch_root TEXT NOT NULL CHECK (length(launch_root) > 0), "
        "root_device INTEGER NOT NULL CHECK (typeof(root_device) = 'integer' "
        "AND root_device >= 0), "
        "root_inode INTEGER NOT NULL CHECK (typeof(root_inode) = 'integer' "
        "AND root_inode > 0), "
        "launch_boot TEXT NOT NULL CHECK (length(launch_boot) > 0), "
        "pid INTEGER, pgid INTEGER, sid INTEGER, process_start INTEGER, "
        "returncode INTEGER, boundary_device INTEGER, boundary_inode INTEGER, "
        "PRIMARY KEY (execution_id, attempt), "
        "CHECK ((boundary_device IS NULL AND boundary_inode IS NULL) OR "
        "(typeof(boundary_device) = 'integer' AND boundary_device >= 0 "
        "AND typeof(boundary_inode) = 'integer' AND boundary_inode > 0 "
        "AND returncode IS NOT NULL "
        "AND state IN ('admitted', 'identified', 'retired', 'fast-exit'))), "
        "CHECK ((pid IS NULL AND pgid IS NULL AND sid IS NULL "
        "AND process_start IS NULL AND state NOT IN ('identified', 'retired')) OR "
        "(typeof(pid) = 'integer' AND pid > 0 "
        "AND typeof(pgid) = 'integer' AND pgid = pid "
        "AND typeof(sid) = 'integer' AND sid = pid "
        "AND typeof(process_start) = 'integer' AND process_start >= 0 "
        "AND state IN ('identified', 'retired'))), "
        "CHECK (returncode IS NULL OR (typeof(returncode) = 'integer' "
        "AND (state IN ('launch-failed', 'fast-exit', 'retired') OR "
        "(state IN ('admitted', 'identified') AND boundary_inode IS NOT NULL)))), "
        "CHECK (state != 'fast-exit' OR returncode IS NOT NULL))"
    ),
    "worker_attempt_admission": (
        "CREATE TRIGGER worker_attempt_admission BEFORE INSERT ON worker_attempt "
        "WHEN NEW.state != 'admitted' OR NEW.pid IS NOT NULL "
        "OR NEW.returncode IS NOT NULL OR NEW.boundary_inode IS NOT NULL "
        "OR NEW.attempt != COALESCE((SELECT max(attempt) + 1 FROM worker_attempt "
        "WHERE execution_id = NEW.execution_id), 1) "
        "OR EXISTS (SELECT 1 FROM worker_attempt a "
        "WHERE execution_id = NEW.execution_id "
        "AND (generation != NEW.generation OR start != NEW.start OR "
        "(state NOT IN ('closed', 'launch-failed') AND NOT "
        "(state IN ('retired', 'fast-exit') AND EXISTS "
        "(SELECT 1 FROM worker_attempt_interruption i WHERE "
        "i.execution_id = a.execution_id AND i.attempt = a.attempt "
        "AND i.kind IN ('transient', 'allowance-exhausted')))))) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "JOIN resource_intent w ON w.cycle_id = e.cycle_id "
        "JOIN resource_custody r ON r.generation = w.generation "
        "JOIN runtime_state o ON o.id = 1 "
        "WHERE e.execution_id = NEW.execution_id AND c.closed = 0 "
        "AND c.latest_execution_id = e.execution_id AND r.role = 'current' "
        "AND w.generation = NEW.generation "
        "AND NEW.owner_revision = 'sqlite:' || o.revision "
        "AND NOT EXISTS (SELECT 1 FROM workspace_installation i "
        "WHERE i.generation = r.generation AND (i.settled = 0 "
        "OR NOT EXISTS (SELECT 1 FROM execution t "
        "WHERE t.execution_id = i.execution_id AND t.cycle_id = e.cycle_id)) "
        "AND i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
        "WHERE n.generation = i.generation))) "
        "BEGIN SELECT RAISE(ABORT, 'invalid worker attempt admission'); END"
    ),
    "worker_attempt_transition": (
        "CREATE TRIGGER worker_attempt_transition BEFORE UPDATE ON worker_attempt "
        "WHEN NEW.execution_id != OLD.execution_id OR NEW.attempt != OLD.attempt "
        "OR NEW.launch_id != OLD.launch_id OR NEW.generation != OLD.generation "
        "OR NEW.start != OLD.start OR NEW.owner_revision != OLD.owner_revision "
        "OR NEW.containment_id != OLD.containment_id "
        "OR NEW.launch_root != OLD.launch_root OR NEW.root_device != OLD.root_device "
        "OR NEW.root_inode != OLD.root_inode OR NEW.launch_boot != OLD.launch_boot "
        "OR NOT ((OLD.state = 'admitted' AND NEW.state IN "
        "('identified', 'closed', 'launch-failed', 'fast-exit')) OR "
        "(OLD.state = 'identified' AND NEW.state = 'retired') OR "
        "(OLD.state IN ('admitted', 'identified') AND NEW.state = OLD.state "
        "AND OLD.returncode IS NULL AND NEW.returncode IS NOT NULL "
        "AND NEW.boundary_inode IS NOT NULL)) "
        "OR (OLD.pid IS NOT NULL AND (NEW.pid IS NOT OLD.pid "
        "OR NEW.pgid IS NOT OLD.pgid OR NEW.sid IS NOT OLD.sid "
        "OR NEW.process_start IS NOT OLD.process_start)) "
        "OR (OLD.returncode IS NOT NULL AND NEW.returncode IS NOT OLD.returncode) "
        "OR (OLD.boundary_inode IS NOT NULL AND "
        "(NEW.boundary_device IS NOT OLD.boundary_device "
        "OR NEW.boundary_inode IS NOT OLD.boundary_inode)) "
        "OR (OLD.boundary_inode IS NULL AND NEW.boundary_inode IS NOT NULL "
        "AND NEW.state != OLD.state) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "JOIN resource_intent w ON w.cycle_id = e.cycle_id "
        "JOIN resource_custody r ON r.generation = w.generation "
        "WHERE e.execution_id = NEW.execution_id "
        "AND c.latest_execution_id = e.execution_id AND c.closed = 0 "
        "AND r.generation = NEW.generation AND r.role = 'current') "
        "BEGIN SELECT RAISE(ABORT, 'invalid worker attempt transition'); END"
    ),
    "worker_attempt_no_delete": (
        "CREATE TRIGGER worker_attempt_no_delete BEFORE DELETE ON worker_attempt "
        "BEGIN SELECT RAISE(ABORT, 'worker attempts are retained'); END"
    ),
    "worker_attempt_no_replace": (
        "CREATE TRIGGER worker_attempt_no_replace BEFORE INSERT ON worker_attempt "
        "WHEN EXISTS (SELECT 1 FROM worker_attempt "
        "WHERE execution_id = NEW.execution_id AND attempt = NEW.attempt "
        "OR launch_id = NEW.launch_id OR containment_id = NEW.containment_id) "
        "BEGIN SELECT RAISE(ABORT, 'worker attempt identity is already assigned'); END"
    ),
    "worker_attempt_stall": (
        "CREATE TABLE worker_attempt_stall ("
        "execution_id TEXT NOT NULL, attempt INTEGER NOT NULL, "
        "owner_revision TEXT NOT NULL CHECK (length(owner_revision) > 0), "
        "idle_seconds REAL NOT NULL CHECK (typeof(idle_seconds) IN ('integer', 'real') "
        "AND idle_seconds >= 0 AND idle_seconds <= 1.7976931348623157e308), "
        "boundary_device INTEGER NOT NULL CHECK (typeof(boundary_device) = 'integer' "
        "AND boundary_device >= 0), "
        "boundary_inode INTEGER NOT NULL CHECK (typeof(boundary_inode) = 'integer' "
        "AND boundary_inode > 0), PRIMARY KEY (execution_id, attempt), "
        "FOREIGN KEY (execution_id, attempt) "
        "REFERENCES worker_attempt(execution_id, attempt))"
    ),
    "worker_attempt_stall_permission": (
        "CREATE TRIGGER worker_attempt_stall_permission BEFORE INSERT "
        "ON worker_attempt_stall WHEN NOT EXISTS ("
        "SELECT 1 FROM worker_attempt a JOIN execution e USING (execution_id) "
        "JOIN cycle c USING (cycle_id) "
        "JOIN resource_custody r ON r.generation = a.generation "
        "JOIN runtime_state o ON o.id = 1 "
        "WHERE a.execution_id = NEW.execution_id AND a.attempt = NEW.attempt "
        "AND a.state = 'identified' AND c.latest_execution_id = e.execution_id "
        "AND c.closed = 0 AND r.role = 'current' "
        "AND NEW.owner_revision = 'sqlite:' || o.revision) "
        "OR EXISTS (SELECT 1 FROM worker_attempt_stall "
        "WHERE execution_id = NEW.execution_id AND attempt = NEW.attempt) "
        "BEGIN SELECT RAISE(ABORT, 'invalid worker stall permission'); END"
    ),
}

WORKER_ATTEMPT_SCHEMA.update({
    "worker_attempt_interruption": (
        "CREATE TABLE worker_attempt_interruption ("
        "execution_id TEXT NOT NULL, attempt INTEGER NOT NULL, "
        "session_id TEXT NOT NULL CHECK (length(session_id) BETWEEN 1 AND 160), "
        "kind TEXT NOT NULL CHECK (kind IN ('transient', 'allowance-exhausted')), "
        "observed_at REAL NOT NULL CHECK (typeof(observed_at) IN ('integer', 'real') "
        "AND observed_at >= 0 AND observed_at <= 1.7976931348623157e308), "
        "reset_at REAL CHECK (reset_at IS NULL OR "
        "(typeof(reset_at) IN ('integer', 'real') "
        "AND reset_at >= 0 AND reset_at <= 1.7976931348623157e308)), "
        "owner_revision TEXT NOT NULL CHECK (length(owner_revision) > 0), "
        "PRIMARY KEY (execution_id, attempt), FOREIGN KEY (execution_id, attempt) "
        "REFERENCES worker_attempt(execution_id, attempt))"
    ),
    "worker_attempt_interruption_permission": (
        "CREATE TRIGGER worker_attempt_interruption_permission BEFORE INSERT "
        "ON worker_attempt_interruption WHEN NOT EXISTS ("
        "SELECT 1 FROM worker_attempt a JOIN execution e USING (execution_id) "
        "JOIN cycle c USING (cycle_id) "
        "JOIN resource_custody r ON r.generation = a.generation "
        "JOIN runtime_state o ON o.id = 1 "
        "WHERE a.execution_id = NEW.execution_id AND a.attempt = NEW.attempt "
        "AND a.state IN ('admitted', 'identified', 'retired', 'fast-exit') "
        "AND a.returncode IS NOT NULL AND c.latest_execution_id = e.execution_id "
        "AND c.closed = 0 AND r.role = 'current' "
        "AND NEW.owner_revision = 'sqlite:' || o.revision) "
        "OR EXISTS (SELECT 1 FROM worker_attempt_interruption "
        "WHERE execution_id = NEW.execution_id AND attempt = NEW.attempt) "
        "BEGIN SELECT RAISE(ABORT, 'invalid worker interruption permission'); END"
    ),
})

for _action in ("UPDATE", "DELETE"):
    _name = f"worker_attempt_interruption_no_{_action.lower()}"
    WORKER_ATTEMPT_SCHEMA[_name] = (
        f"CREATE TRIGGER {_name} BEFORE {_action} ON worker_attempt_interruption "
        "BEGIN SELECT RAISE(ABORT, 'worker interruption observation is immutable'); END"
    )

for _action in ("UPDATE", "DELETE"):
    _name = f"worker_attempt_stall_no_{_action.lower()}"
    WORKER_ATTEMPT_SCHEMA[_name] = (
        f"CREATE TRIGGER {_name} BEFORE {_action} ON worker_attempt_stall "
        "BEGIN SELECT RAISE(ABORT, 'worker stall observation is immutable'); END"
    )
