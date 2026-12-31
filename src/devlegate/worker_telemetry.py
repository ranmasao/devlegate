# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Local, lossy observations. Nothing in this module grants workflow authority."""

import dataclasses
import queue
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from devlegate.operational_log import service_log


@dataclasses.dataclass(frozen=True)
class StepFact:
    kind: str
    identity: str | None
    message: str | None
    timestamp_ms: int | None
    input: int | None = None
    output: int | None = None
    reasoning: int | None = None
    cache_read: int | None = None
    cache_write: int | None = None
    cost: float | None = None
    step: str | None = None


@dataclasses.dataclass(frozen=True)
class ToolFact:
    identity: str | None
    name: str | None
    status: str
    start_ms: int | None
    end_ms: int | None
    step: str | None = None


MAX_OUTSTANDING_COLLECTORS = 4
_COLLECTOR_SLOTS = threading.BoundedSemaphore(MAX_OUTSTANDING_COLLECTORS)


class TelemetryCapacityError(RuntimeError):
    """Only observation admission was refused; worker admission is unaffected."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS attempt (
 launch TEXT PRIMARY KEY, project TEXT NOT NULL, ticket TEXT NOT NULL,
 execution TEXT NOT NULL, generation TEXT, session TEXT,
 configured_harness TEXT NOT NULL, configured_model TEXT, configured_provider TEXT,
 configured_variant TEXT, observed_harness TEXT, observed_model TEXT,
 observed_provider TEXT, observed_variant TEXT,
 started REAL NOT NULL, ended REAL, elapsed REAL NOT NULL CHECK(elapsed >= 0),
 partial INTEGER NOT NULL CHECK(partial IN (0,1)), returncode INTEGER,
 outcome TEXT, report_status TEXT, report_valid INTEGER,
 process_started INTEGER, return_observed INTEGER, transport_ok INTEGER,
 provider_kind TEXT, error_name TEXT, error_status INTEGER,
 lost INTEGER NOT NULL CHECK(lost >= 0), write_failures INTEGER NOT NULL,
 identity_missing INTEGER NOT NULL DEFAULT 0,
 source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS attempt_execution ON attempt(execution, started, launch);
CREATE INDEX IF NOT EXISTS attempt_ticket ON attempt(ticket, started, launch);
CREATE INDEX IF NOT EXISTS attempt_project ON attempt(project, started, launch);
CREATE TABLE IF NOT EXISTS step (
 launch TEXT NOT NULL REFERENCES attempt(launch), identity TEXT NOT NULL,
 message TEXT, finish_identity TEXT, start_ms INTEGER, end_ms INTEGER,
 input INTEGER CHECK(input >= 0), output INTEGER CHECK(output >= 0),
 reasoning INTEGER CHECK(reasoning >= 0), cache_read INTEGER CHECK(cache_read >= 0),
 cache_write INTEGER CHECK(cache_write >= 0), cost REAL CHECK(cost >= 0),
 source TEXT NOT NULL DEFAULT 'cli.step_finish',
 semantics TEXT NOT NULL DEFAULT 'per-step-total',
 PRIMARY KEY(launch, identity), UNIQUE(launch, finish_identity)
);
CREATE TABLE IF NOT EXISTS tool (
 launch TEXT NOT NULL REFERENCES attempt(launch), identity TEXT NOT NULL,
 step TEXT, name TEXT, status TEXT NOT NULL, start_ms INTEGER, end_ms INTEGER,
 duration_ms INTEGER CHECK(duration_ms >= 0),
 source TEXT NOT NULL DEFAULT 'cli.tool_use.state.time',
 PRIMARY KEY(launch, identity),
 FOREIGN KEY(launch, step) REFERENCES step(launch, identity)
);
"""


class TelemetryStore:
    """Independent SQLite storage; readers never create or migrate a database."""

    def __init__(self, path: Path):
        self.path = path

    def writer(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        connection = sqlite3.connect(self.path, timeout=0)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript(_SCHEMA)
        except Exception:
            connection.close()
            raise
        return connection

    def attempts(self, *, execution: str | None = None, ticket: str | None = None,
                 project: str | None = None, limit: int = 100,
                 offset: int = 0) -> tuple[dict, ...]:
        if not 1 <= limit <= 1000 or not 0 <= offset <= 100_000:
            raise ValueError("telemetry read bound exceeded")
        where, values = [], []
        for column, value in (("execution", execution), ("ticket", ticket),
                              ("project", project)):
            if value is not None:
                where.append(f"{column}=?")
                values.append(value)
        if not where:
            raise ValueError("telemetry reads require an attributed scope")
        return self._read("SELECT * FROM attempt WHERE " + " AND ".join(where)
                          + " ORDER BY started, launch LIMIT ? OFFSET ?",
                          (*values, limit, offset))

    def steps(self, launch: str, *, limit: int = 100,
              offset: int = 0) -> tuple[dict, ...]:
        return self._children("step", launch, limit, offset)

    def tools(self, launch: str, *, limit: int = 100,
              offset: int = 0) -> tuple[dict, ...]:
        return self._children("tool", launch, limit, offset)

    def _children(self, table, launch, limit, offset):
        if not 1 <= limit <= 1000 or not 0 <= offset <= 100_000:
            raise ValueError("telemetry read bound exceeded")
        return self._read(f"SELECT * FROM {table} WHERE launch=? "
                          "ORDER BY rowid LIMIT ? OFFSET ?", (launch, limit, offset))

    def _read(self, sql, values):
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as connection:
            connection.row_factory = sqlite3.Row
            return tuple(dict(row) for row in connection.execute(sql, values))


class AttemptTelemetry:
    """One bounded asynchronous sink. The supervisor never waits for this thread.

    SQLite busy/write errors drop observations, never retry worker effects. A
    final metadata write is attempted independently after draining. Process loss
    leaves the last committed elapsed lower bound and partial=1 intact.
    """

    def __init__(self, store: TelemetryStore, *, project: str, ticket: str,
                 execution: str, launch: str, generation: str | None,
                 model: str | None, capacity: int = 256):
        if not 1 <= capacity <= 1024:
            raise ValueError("telemetry buffer bound exceeded")
        self.store = store
        self.launch = launch
        self.started = time.time()
        self.clock = time.monotonic()
        self.metadata = (launch, project, ticket, execution, generation, model,
                         model.partition("/")[0] if model and "/" in model else None,
                         self.started)
        self.events: queue.Queue = queue.Queue(maxsize=capacity)
        self.closed = threading.Event()
        self._stats_lock = threading.Lock()
        self._lost = 0
        self.write_failures = 0
        self.identity_missing = 0
        self.session = None
        self.elapsed = 0.0
        self.terminal = None
        if not _COLLECTOR_SLOTS.acquire(blocking=False):
            raise TelemetryCapacityError(
                "outstanding telemetry collector bound reached"
            )
        try:
            self.thread = threading.Thread(target=self._run, daemon=True,
                                           name="worker-telemetry")
            self.thread.start()
        except Exception:
            _COLLECTOR_SLOTS.release()
            raise

    @property
    def lost(self) -> int:
        with self._stats_lock:
            return self._lost

    def drop(self, count: int = 1) -> None:
        # Never hold this lock across SQLite, queue operations or diagnostics.
        with self._stats_lock:
            self._lost += count

    def observe(self, session: str | None, fact: StepFact | ToolFact | None) -> None:
        if self.closed.is_set():
            return
        self.session = session or self.session
        self.elapsed = time.monotonic() - self.clock
        if fact is None:
            return
        if fact.identity is None:
            self.identity_missing += 1
            return
        try:
            self.events.put_nowait(fact)
        except queue.Full:
            self.drop()

    def finish(self, result) -> None:
        self.elapsed = time.monotonic() - self.clock
        inference = result.observation.inference
        error = result.observation.last_error
        outcome = (result.interruption_kind or
                   ("transport-error" if result.transport_error else
                    "process-error" if result.process_returncode else
                    "exited"))
        self.terminal = (time.time(), result.process_returncode, outcome,
                         result.claim.outcome if result.claim else None,
                         int(result.egress_ok), int(result.process_started),
                         int(result.return_observed), int(result.transport_ok),
                         inference.kind.value if inference else None,
                         error.name if error else None,
                         error.status_code if error else None,
                         self.elapsed)
        self.closed.set()
        # Wake an idle writer without joining it or waiting for a queue slot.
        try:
            self.events.put_nowait(None)
        except queue.Full:
            pass

    def _metadata(self, connection):
        if self.terminal is None and not self.closed.is_set():
            self.elapsed = max(self.elapsed, time.monotonic() - self.clock)
        connection.execute("""INSERT OR IGNORE INTO attempt
          (launch,project,ticket,execution,generation,configured_model,
           configured_provider,started,configured_harness,elapsed,partial,lost,
           write_failures,source) VALUES (?,?,?,?,?,?,?,?,'opencode',0,1,0,0,
           'native-launch/cli-jsonl')""", self.metadata)
        connection.execute("""UPDATE attempt SET session=?, elapsed=?, lost=?,
          write_failures=?, identity_missing=?, observed_harness=? WHERE launch=?""",
                           (self.session, self.elapsed, self.lost, self.write_failures,
                            self.identity_missing,
                            "opencode-cli" if self.session else None,
                            self.launch))

    def _fact(self, connection, fact):
        launch = self.launch
        if isinstance(fact, StepFact):
            if fact.kind == "step_start":
                connection.execute("""INSERT OR IGNORE INTO step
                  (launch,identity,message,start_ms,source)
                  VALUES (?,?,?,?,'cli.step_start')""",
                                   (launch, fact.identity, fact.message,
                                    fact.timestamp_ms))
                return
            existing = connection.execute(
                "SELECT identity FROM step WHERE launch=? AND finish_identity=?",
                (launch, fact.identity)).fetchone()
            identity = existing[0] if existing else fact.step or fact.identity
            connection.execute("""INSERT INTO step
              (launch,identity,message,finish_identity,end_ms,input,output,reasoning,
               cache_read,cache_write,cost) VALUES (?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(launch,identity) DO UPDATE SET
              finish_identity=excluded.finish_identity,end_ms=excluded.end_ms,
              input=coalesce(excluded.input,step.input),
              output=coalesce(excluded.output,step.output),
              reasoning=coalesce(excluded.reasoning,step.reasoning),
              cache_read=coalesce(excluded.cache_read,step.cache_read),
              cache_write=coalesce(excluded.cache_write,step.cache_write),
              cost=coalesce(excluded.cost,step.cost),source='cli.step_finish'""",
                               (launch, identity, fact.message, fact.identity,
                                fact.timestamp_ms, fact.input, fact.output,
                                fact.reasoning,
                                fact.cache_read, fact.cache_write, fact.cost))
        else:
            # Only decoded ordered identity evidence can establish a parent.
            # A dropped parent stays unknown, never the latest surviving row.
            current = connection.execute(
                "SELECT identity FROM step WHERE launch=? AND identity=?",
                (launch, fact.step)).fetchone()
            connection.execute("""INSERT INTO tool
              (launch,identity,step,name,status,start_ms,end_ms)
              VALUES (?,?,?,?,?,?,?) ON CONFLICT(launch,identity) DO UPDATE SET
              status=CASE WHEN tool.status IN ('completed','error') THEN tool.status
               ELSE excluded.status END,
               step=CASE WHEN tool.step IS excluded.step THEN tool.step ELSE NULL END,
              start_ms=coalesce(excluded.start_ms,tool.start_ms),
              end_ms=coalesce(excluded.end_ms,tool.end_ms)""",
                               (launch, fact.identity, current[0] if current else None,
                                fact.name, fact.status, fact.start_ms, fact.end_ms))
            connection.execute("""UPDATE tool SET duration_ms=
              CASE WHEN end_ms >= start_ms THEN end_ms-start_ms ELSE NULL END
              WHERE launch=? AND identity=?""",
                               (launch, fact.identity))

    def _write(self, connection, batch, *, final=False):
        try:
            if connection is None:
                connection = self.store.writer()
            with connection:
                self._metadata(connection)
                for fact in batch:
                    self._fact(connection, fact)
                if final and self.terminal is not None:
                    partial = int(bool(not self.terminal[6]
                                       or not self.terminal[7] or self.lost
                                       or self.write_failures or self.identity_missing))
                    connection.execute("""UPDATE attempt SET ended=?,returncode=?,
                      outcome=?,report_status=?,report_valid=?,process_started=?,
                      return_observed=?,transport_ok=?,provider_kind=?,error_name=?,
                      error_status=?,elapsed=?,partial=? WHERE launch=?""",
                                       (*self.terminal, partial, self.launch))
        except Exception:
            # Diagnostics contain no database path, payload, or exception text.
            self.write_failures += 1
            self.drop(len(batch))
            if connection is not None:
                connection.close()
            return None
        return connection

    def _run(self):
        connection = None
        try:
            while True:
                batch = []
                try:
                    batch.append(self.events.get(timeout=1))
                except queue.Empty:
                    pass
                for _ in range(127):
                    try:
                        batch.append(self.events.get_nowait())
                    except queue.Empty:
                        break
                batch = [fact for fact in batch if fact is not None]
                final = self.closed.is_set() and self.events.empty()
                if batch or not final:
                    connection = self._write(connection, batch)
                if final:
                    # A refused child-row batch must not poison terminal metadata.
                    connection = self._write(connection, (), final=True)
                    if self.lost or self.write_failures or self.identity_missing:
                        service_log(
                            "worker telemetry partial: "
                            f"launch={self.launch} lost={self.lost} "
                            f"write_failures={self.write_failures} "
                            f"identity_missing={self.identity_missing}"
                        )
                    break
        finally:
            try:
                if connection is not None:
                    connection.close()
            finally:
                _COLLECTOR_SLOTS.release()
