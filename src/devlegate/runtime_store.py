# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Durable local operational state for the persistent runtime."""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# These declarations are also the fresh-schema boundary. No conversion of an
# older operational database is permitted, including a partially created schema.
_ADMISSION_SCHEMA = {
    "cycle": (
        "CREATE TABLE cycle ("
        "cycle_id TEXT PRIMARY KEY NOT NULL CHECK (length(cycle_id) > 0), "
        "ticket_id TEXT NOT NULL CHECK (length(ticket_id) > 0), "
        "latest_execution_id TEXT NOT NULL, "
        "closed INTEGER NOT NULL CHECK (closed IN (0, 1)), "
        "FOREIGN KEY (cycle_id, latest_execution_id) "
        "REFERENCES execution(cycle_id, execution_id) "
        "DEFERRABLE INITIALLY DEFERRED)"
    ),
    "one_open_cycle_per_ticket": (
        "CREATE UNIQUE INDEX one_open_cycle_per_ticket ON cycle(ticket_id) "
        "WHERE closed = 0"
    ),
    "execution": (
        "CREATE TABLE execution ("
        "execution_id TEXT PRIMARY KEY NOT NULL CHECK (length(execution_id) > 0), "
        "cycle_id TEXT NOT NULL REFERENCES cycle(cycle_id), "
        "admitted_control TEXT NOT NULL CHECK (length(admitted_control) > 0), "
        "admitted_spec_blob TEXT NOT NULL CHECK (length(admitted_spec_blob) > 0), "
        "admitted_base TEXT NOT NULL CHECK (length(admitted_base) > 0), "
        "predecessor_id TEXT, UNIQUE(cycle_id, execution_id), "
        "CHECK ((execution_id = cycle_id) = (predecessor_id IS NULL)), "
        "CHECK (predecessor_id IS NULL OR predecessor_id != execution_id), "
        "FOREIGN KEY (cycle_id, predecessor_id) "
        "REFERENCES execution(cycle_id, execution_id))"
    ),
    "execution_no_update": (
        "CREATE TRIGGER execution_no_update BEFORE UPDATE ON execution BEGIN "
        "SELECT RAISE(ABORT, 'execution admission is immutable'); END"
    ),
    "execution_no_delete": (
        "CREATE TRIGGER execution_no_delete BEFORE DELETE ON execution BEGIN "
        "SELECT RAISE(ABORT, 'execution admission is immutable'); END"
    ),
    "execution_requires_open_latest": (
        "CREATE TRIGGER execution_requires_open_latest BEFORE INSERT ON execution "
        "WHEN NOT EXISTS (SELECT 1 FROM cycle WHERE cycle_id = NEW.cycle_id "
        "AND closed = 0 AND latest_execution_id = "
        "COALESCE(NEW.predecessor_id, NEW.execution_id)) "
        "BEGIN SELECT RAISE(ABORT, 'execution requires open chronological cycle'); END"
    ),
    "cycle_identity_immutable": (
        "CREATE TRIGGER cycle_identity_immutable BEFORE UPDATE ON cycle "
        "WHEN NEW.cycle_id != OLD.cycle_id OR NEW.ticket_id != OLD.ticket_id "
        "OR (OLD.closed = 1 AND (NEW.closed != 1 "
        "OR NEW.latest_execution_id != OLD.latest_execution_id)) "
        "BEGIN SELECT RAISE(ABORT, 'cycle identity or closure is immutable'); END"
    ),
    "cycle_no_delete": (
        "CREATE TRIGGER cycle_no_delete BEFORE DELETE ON cycle BEGIN "
        "SELECT RAISE(ABORT, 'cycle admission is retained'); END"
    ),
    "report_publication": (
        "CREATE TABLE report_publication ("
        "execution_id TEXT PRIMARY KEY NOT NULL "
        "REFERENCES execution(execution_id), "
        "publication_commit TEXT NOT NULL CHECK (length(publication_commit) = 40), "
        "report_blob TEXT NOT NULL CHECK (length(report_blob) = 40), "
        "report_artifact TEXT, "
        "artifact_blob TEXT, "
        "publication_kind TEXT NOT NULL "
        "CHECK (publication_kind IN ('review', 'report-only')), "
        "reviewed_spec_blob TEXT, "
        "checkpoint TEXT, "
        "code_base_head TEXT NOT NULL, "
        "control_head TEXT NOT NULL, "
        "conclusion TEXT NOT NULL CHECK (conclusion IN "
        "('completed', 'incomplete', 'blocked', 'failed')), "
        "CHECK ((report_artifact IS NULL) = (artifact_blob IS NULL)), "
        "CHECK ((publication_kind = 'review') = (reviewed_spec_blob IS NOT NULL)))"
    ),
    "report_publication_no_update": (
        "CREATE TRIGGER report_publication_no_update BEFORE UPDATE ON "
        "report_publication BEGIN SELECT RAISE(ABORT, "
        "'report publication is immutable'); END"
    ),
    "report_publication_no_delete": (
        "CREATE TRIGGER report_publication_no_delete BEFORE DELETE ON "
        "report_publication BEGIN SELECT RAISE(ABORT, "
        "'report publication is retained'); END"
    ),
    "review_disposition": (
        "CREATE TABLE review_disposition ("
        "execution_id TEXT PRIMARY KEY NOT NULL "
        "REFERENCES report_publication(execution_id), "
        "disposition TEXT NOT NULL CHECK (disposition IN ('accept', 'rework')), "
        "decision_commit TEXT NOT NULL CHECK (length(decision_commit) = 40), "
        "reviewed_spec_blob TEXT NOT NULL CHECK (length(reviewed_spec_blob) = 40), "
        "current_spec_blob TEXT, "
        "artifact_publication TEXT, "
        "artifact_blob TEXT, "
        "transitions TEXT NOT NULL, "
        "applicability TEXT NOT NULL CHECK (applicability IN "
        "('applicable', 'deferred', 'promoted', 'amended')), "
        "verified_through TEXT NOT NULL CHECK (length(verified_through) = 40), "
        "CHECK ((artifact_publication IS NULL) = (artifact_blob IS NULL)))"
    ),
    "review_disposition_identity_immutable": (
        "CREATE TRIGGER review_disposition_identity_immutable BEFORE UPDATE ON "
        "review_disposition WHEN NEW.execution_id != OLD.execution_id "
        "OR NEW.disposition != OLD.disposition "
        "OR NEW.decision_commit != OLD.decision_commit "
        "OR NEW.reviewed_spec_blob != OLD.reviewed_spec_blob "
        "OR NEW.artifact_publication IS NOT OLD.artifact_publication "
        "OR NEW.artifact_blob IS NOT OLD.artifact_blob "
        "OR (NEW.transitions != OLD.transitions AND ("
        "length(NEW.transitions) <= length(OLD.transitions) "
        "OR substr(NEW.transitions, 1, length(OLD.transitions) - 1) "
        "!= substr(OLD.transitions, 1, length(OLD.transitions) - 1))) "
        "BEGIN SELECT RAISE(ABORT, "
        "'review disposition identity is immutable'); END"
    ),
    "review_disposition_no_delete": (
        "CREATE TRIGGER review_disposition_no_delete BEFORE DELETE ON "
        "review_disposition BEGIN SELECT RAISE(ABORT, "
        "'review disposition is retained'); END"
    ),
}


class RuntimeStoreError(Exception):
    """The local runtime state could not be accessed."""


@dataclass(frozen=True)
class ExecutionAdmission:
    """Original implementation admission; resource custody is independent."""

    execution_id: str
    cycle_id: str
    ticket_id: str
    admitted_control: str
    admitted_spec_blob: str
    admitted_base: str
    predecessor_id: str | None


@dataclass(frozen=True)
class ReportPublication:
    """One immutable final control publication of an execution report.

    The row is keyed by the admission identity and retains only compact
    coordinates: the exact lifecycle commit, the committed report/artifact
    blobs and the specification blob reviewed by that publication. Report and
    review text stay in Git.
    """

    execution_id: str
    publication_commit: str
    report_blob: str
    report_artifact: str | None
    artifact_blob: str | None
    publication_kind: str
    reviewed_spec_blob: str | None
    checkpoint: str | None
    code_base_head: str
    control_head: str
    conclusion: str

    def columns(self) -> tuple[object, ...]:
        return (
            self.execution_id, self.publication_commit, self.report_blob,
            self.report_artifact, self.artifact_blob, self.publication_kind,
            self.reviewed_spec_blob, self.checkpoint, self.code_base_head,
            self.control_head, self.conclusion,
        )


@dataclass(frozen=True)
class ReviewDisposition:
    """One immutable review decision with its smallest applicability state."""

    execution_id: str
    disposition: str
    decision_commit: str
    reviewed_spec_blob: str
    current_spec_blob: str | None
    artifact_publication: str | None
    artifact_blob: str | None
    transitions: tuple[str, ...]
    applicability: str
    verified_through: str

    def identity(self) -> tuple[object, ...]:
        return (
            self.execution_id, self.disposition, self.decision_commit,
            self.reviewed_spec_blob, self.artifact_publication,
            self.artifact_blob, self.transitions,
        )

    def columns(self) -> tuple[object, ...]:
        return (
            self.execution_id, self.disposition, self.decision_commit,
            self.reviewed_spec_blob, self.current_spec_blob,
            self.artifact_publication, self.artifact_blob,
            json.dumps(list(self.transitions)),
            self.applicability, self.verified_through,
        )


@dataclass(frozen=True)
class AdmissionRequest:
    execution_id: str
    ticket_id: str
    admitted_control: str
    admitted_spec_blob: str
    admitted_base: str
    # None means first actual admission, never discovery or ID reservation.
    cycle_id: str | None = None


@dataclass(frozen=True)
class OperationalObservation:
    """One coherent local read, without projecting an old assignment dictionary."""

    state: dict[str, object]
    revision: str
    admission: ExecutionAdmission | None
    cycle_closed: bool | None


class RuntimeStore(Protocol):
    """The narrow persistence boundary used by runtime orchestration."""

    @property
    def path(self) -> Path: ...

    def probe(self) -> None: ...

    def load(self) -> object: ...

    def observe(self) -> tuple[object, str]: ...

    def observe_operation(self) -> OperationalObservation: ...

    def execution(self, execution_id: str) -> ExecutionAdmission: ...

    def open_cycle(self, ticket_id: str) -> ExecutionAdmission | None: ...

    def publication(self, execution_id: str) -> ReportPublication | None: ...

    def latest_publication(self, ticket_id: str) -> ReportPublication | None: ...

    def publications(self, ticket_id: str) -> tuple[ReportPublication, ...]: ...

    def live_publications(self, ticket_id: str) -> tuple[ReportPublication, ...]: ...

    def disposition(self, execution_id: str) -> ReviewDisposition | None: ...

    def latest_disposition(
        self, ticket_id: str, disposition: str | None = None, *,
        cycle_id: str | None = None,
    ) -> ReviewDisposition | None: ...

    def record_disposition(self, disposition: ReviewDisposition) -> None: ...

    def live_review_subjects(
        self,
    ) -> tuple[tuple[str, ReportPublication, ReviewDisposition | None], ...]: ...

    def replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None: ...

    def admit(
        self, state: dict[str, object], admission: AdmissionRequest, *,
        expected_revision: str,
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None: ...

    def settle(
        self, state: dict[str, object], execution_ids: tuple[str, ...], *,
        expected_revision: str,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None: ...


class SQLiteRuntimeStore:
    """Owner transactions for operational state and immutable admission facts.

    Admission is separate from ID reservation, resource intents and workflow
    observations. Only ``admit`` creates execution facts; ``replace`` cannot
    infer them from the remaining state payload.
    """

    schema_version = 5

    def __init__(self, state_dir: Path, state_key: str) -> None:
        self.state_dir = state_dir
        self._path = state_dir / f"{state_key}.sqlite3"
        self._state_key = state_key

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self, *, read_only: bool) -> sqlite3.Connection:
        try:
            if read_only:
                connection = sqlite3.connect(
                    f"file:{self._path}?mode=ro", uri=True, timeout=5
                )
            else:
                self.state_dir.mkdir(parents=True, exist_ok=True)
                connection = sqlite3.connect(self._path, timeout=5)
                os.chmod(self._path, 0o600)
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot open runtime database {self._path}: {error}"
            ) from error
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA foreign_keys = ON")
        if not read_only:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = FULL")
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{self._path}{suffix}")
                if sidecar.exists():
                    os.chmod(sidecar, 0o600)
        return connection

    @staticmethod
    def _validate_schema(connection: sqlite3.Connection) -> None:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version != SQLiteRuntimeStore.schema_version:
            raise RuntimeStoreError(
                f"unsupported runtime database schema version: {version}"
            )
        table = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = 'runtime_state'"
        ).fetchone()
        if table is None:
            raise RuntimeStoreError("runtime database schema is incomplete")
        authority = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = 'supervision_authority'"
        ).fetchone()
        if authority is None:
            raise RuntimeStoreError("runtime database authority schema is incomplete")
        for name, declaration in _ADMISSION_SCHEMA.items():
            if connection.execute(
                "SELECT sql FROM sqlite_master WHERE name = ?",
                (name,),
            ).fetchone() != (declaration,):
                raise RuntimeStoreError(
                    "runtime database admission schema is incomplete"
                )

    @staticmethod
    def _initialize_schema(connection: sqlite3.Connection) -> None:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, SQLiteRuntimeStore.schema_version):
            raise RuntimeStoreError(
                f"unsupported runtime database schema version: {version}"
            )
        if version == 0:
            if connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchone() is not None:
                raise RuntimeStoreError(
                    "refusing partially initialized runtime database"
                )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS runtime_state ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), "
                "payload TEXT NOT NULL, "
                "revision INTEGER NOT NULL"
                ")"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS supervision_authority ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), "
                "authority TEXT NOT NULL CHECK (authority = 'systemd'), "
                "unit_name TEXT NOT NULL, "
                "state_key TEXT NOT NULL, "
                "env_file TEXT NOT NULL, "
                "repository TEXT NOT NULL"
                ")"
            )
            for declaration in _ADMISSION_SCHEMA.values():
                connection.execute(declaration)
        if version != SQLiteRuntimeStore.schema_version:
            connection.execute(
                f"PRAGMA user_version = {SQLiteRuntimeStore.schema_version}"
            )
        SQLiteRuntimeStore._validate_schema(connection)

    def probe(self) -> None:
        connection = None
        try:
            connection = self._connect(read_only=False)
            self._initialize_schema(connection)
            connection.commit()
        except (OSError, sqlite3.Error, RuntimeStoreError) as error:
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot initialize runtime database {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def _read(self) -> OperationalObservation:
        if not self._path.exists():
            return OperationalObservation({"phase": "idle"}, "missing", None, None)
        connection = None
        try:
            connection = self._connect(read_only=True)
            self._validate_schema(connection)
            connection.execute("BEGIN")
            row = connection.execute(
                "SELECT payload, revision FROM runtime_state WHERE id = 1"
            ).fetchone()
            if row is None:
                return OperationalObservation({"phase": "idle"}, "missing", None, None)
            payload, revision = row
            if (
                not isinstance(payload, str)
                or not isinstance(revision, int)
                or revision < 1
            ):
                raise RuntimeStoreError("runtime database state row is invalid")
            try:
                state = json.loads(payload)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise RuntimeStoreError(
                    f"cannot decode runtime state payload: {error}"
                ) from error
            if not isinstance(state, dict):
                raise RuntimeStoreError("runtime state payload is not an object")
            execution_id = state.get("execution_id")
            admission = closed = None
            if execution_id is not None:
                admission = self._admission(connection, execution_id)
                if admission is not None:
                    closed = bool(connection.execute(
                        "SELECT closed FROM cycle WHERE cycle_id = ?",
                        (admission.cycle_id,),
                    ).fetchone()[0])
            return OperationalObservation(
                state, f"sqlite:{revision}", admission, closed,
            )
        except RuntimeStoreError:
            raise
        except (OSError, sqlite3.Error) as error:
            raise RuntimeStoreError(
                f"cannot read runtime database {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def load(self) -> object:
        return self._read().state

    def observe(self) -> tuple[object, str]:
        result = self._read()
        return result.state, result.revision

    def observe_operation(self) -> OperationalObservation:
        return self._read()

    def _commit(self, connection: sqlite3.Connection) -> None:
        connection.commit()

    def replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None:
        self._replace(
            state, expected_revision=expected_revision,
            publications=publications, dispositions=dispositions,
        )

    def admit(
        self, state: dict[str, object], admission: AdmissionRequest, *,
        expected_revision: str,
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None:
        """Admit and bind in the same owner CAS transaction, before effects."""
        if not isinstance(expected_revision, str) or not expected_revision:
            raise RuntimeStoreError("admission requires an observed state revision")
        if state.get("execution_id") != admission.execution_id:
            raise RuntimeStoreError("admission does not match coordinator binding")
        self._replace(
            state, expected_revision=expected_revision, admission=admission,
            dispositions=dispositions,
        )

    def settle(
        self, state: dict[str, object], execution_ids: tuple[str, ...], *,
        expected_revision: str,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None:
        """Close exactly the operation's implementation cycles with settlement."""
        if not isinstance(expected_revision, str) or not expected_revision:
            raise RuntimeStoreError("settlement requires an observed state revision")
        if not all(isinstance(value, str) and value for value in execution_ids):
            raise RuntimeStoreError("settlement requires exact execution identities")
        self._replace(
            state, expected_revision=expected_revision, close=execution_ids,
            publications=publications, dispositions=dispositions,
        )

    @staticmethod
    def _admission(
        connection: sqlite3.Connection, execution_id: str,
    ) -> ExecutionAdmission | None:
        row = connection.execute(
            "SELECT e.execution_id, e.cycle_id, c.ticket_id, e.admitted_control, "
            "e.admitted_spec_blob, e.admitted_base, e.predecessor_id "
            "FROM execution e JOIN cycle c USING (cycle_id) WHERE e.execution_id = ?",
            (execution_id,),
        ).fetchone()
        return None if row is None else ExecutionAdmission(*row)

    def execution(self, execution_id: str) -> ExecutionAdmission:
        connection = None
        try:
            connection = self._connect(read_only=True)
            self._validate_schema(connection)
            admission = self._admission(connection, execution_id)
            if admission is None:
                raise RuntimeStoreError(f"missing execution admission: {execution_id}")
            return admission
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read execution admission: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def open_cycle(self, ticket_id: str) -> ExecutionAdmission | None:
        """Pin a target's current cycle for an independently authorized disposition.

        This observation does not authorize implementation continuation or effects.
        """
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            connection.execute("BEGIN")
            row = connection.execute(
                "SELECT latest_execution_id FROM cycle WHERE ticket_id = ? "
                "AND closed = 0", (ticket_id,),
            ).fetchone()
            return self._admission(connection, row[0]) if row else None
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read implementation cycle: {error}"
            ) from error
        finally:
            connection.close()

    @staticmethod
    def _admit(connection: sqlite3.Connection, request: AdmissionRequest) -> None:
        values = (request.execution_id, request.ticket_id, request.admitted_control,
                  request.admitted_spec_blob, request.admitted_base)
        if not all(isinstance(value, str) and value for value in values):
            raise RuntimeStoreError("execution admission identities are incomplete")
        if request.cycle_id is not None and (
            not isinstance(request.cycle_id, str) or not request.cycle_id
        ):
            raise RuntimeStoreError("continuation cycle identity is incomplete")
        existing = SQLiteRuntimeStore._admission(connection, request.execution_id)
        cycle_id = request.cycle_id or request.execution_id
        if existing is not None:
            if (existing.cycle_id, existing.ticket_id, existing.admitted_control,
                existing.admitted_spec_blob, existing.admitted_base) != (
                    cycle_id, *values[1:]):
                raise RuntimeStoreError("conflicting execution admission replay")
            latest, closed = connection.execute(
                "SELECT latest_execution_id, closed FROM cycle WHERE cycle_id = ?",
                (cycle_id,),
            ).fetchone()
            if closed:
                raise RuntimeStoreError("cannot admit into a closed cycle")
            row = connection.execute(
                "SELECT payload FROM runtime_state WHERE id = 1",
            ).fetchone()
            state = {} if row is None else json.loads(row[0])
            if (
                latest != request.execution_id
                or state.get("execution_id") != request.execution_id
                or state.get("phase") != "agent_pending"
            ):
                raise RuntimeStoreError(
                    "stale execution admission replay cannot rebind"
                )
            # Only the still-bound latest admission is a pending replay. Exact
            # historical reads and settlement do not pass through this grant.
            return
        predecessor = None
        if request.cycle_id is None:
            connection.execute(
                "INSERT INTO cycle VALUES (?, ?, ?, 0)",
                (cycle_id, request.ticket_id, request.execution_id),
            )
        else:
            cycle = connection.execute(
                "SELECT ticket_id, latest_execution_id, closed FROM cycle "
                "WHERE cycle_id = ?",
                (cycle_id,),
            ).fetchone()
            if cycle is None or cycle[0] != request.ticket_id or cycle[2]:
                raise RuntimeStoreError("continuation requires the exact open cycle")
            predecessor = cycle[1]
        connection.execute(
            "INSERT INTO execution VALUES (?, ?, ?, ?, ?, ?)",
            (request.execution_id, cycle_id, request.admitted_control,
             request.admitted_spec_blob, request.admitted_base, predecessor),
        )
        connection.execute(
            "UPDATE cycle SET latest_execution_id = ? WHERE cycle_id = ?",
            (request.execution_id, cycle_id),
        )

    _PUBLICATION_COLUMNS = (
        "execution_id, publication_commit, report_blob, report_artifact, "
        "artifact_blob, publication_kind, reviewed_spec_blob, checkpoint, "
        "code_base_head, control_head, conclusion"
    )
    _DISPOSITION_COLUMNS = (
        "execution_id, disposition, decision_commit, reviewed_spec_blob, "
        "current_spec_blob, artifact_publication, artifact_blob, transitions, "
        "applicability, verified_through"
    )

    @staticmethod
    def _record_publication(
        connection: sqlite3.Connection, publication: ReportPublication,
    ) -> None:
        admission = SQLiteRuntimeStore._admission(
            connection, publication.execution_id,
        )
        if admission is None:
            raise RuntimeStoreError(
                "report publication has no execution admission: "
                f"{publication.execution_id}"
            )
        if publication.control_head != admission.admitted_control:
            raise RuntimeStoreError(
                "report publication control differs from its admission"
            )
        existing = connection.execute(
            f"SELECT {SQLiteRuntimeStore._PUBLICATION_COLUMNS} "
            "FROM report_publication WHERE execution_id = ?",
            (publication.execution_id,),
        ).fetchone()
        if existing is not None:
            if existing != publication.columns():
                raise RuntimeStoreError("conflicting report publication replay")
            return
        connection.execute(
            "INSERT INTO report_publication "
            f"({SQLiteRuntimeStore._PUBLICATION_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            publication.columns(),
        )

    @staticmethod
    def _record_disposition(
        connection: sqlite3.Connection, disposition: ReviewDisposition,
    ) -> None:
        publication = connection.execute(
            "SELECT publication_kind, reviewed_spec_blob FROM report_publication "
            "WHERE execution_id = ?", (disposition.execution_id,),
        ).fetchone()
        if publication is None:
            raise RuntimeStoreError(
                "review disposition has no report publication: "
                f"{disposition.execution_id}"
            )
        if publication[0] != "review":
            raise RuntimeStoreError(
                "a report-only publication cannot admit a review disposition"
            )
        if publication[1] != disposition.reviewed_spec_blob:
            raise RuntimeStoreError(
                "review disposition differs from its reviewed specification"
            )
        existing = connection.execute(
            f"SELECT {SQLiteRuntimeStore._DISPOSITION_COLUMNS} "
            "FROM review_disposition WHERE execution_id = ?",
            (disposition.execution_id,),
        ).fetchone()
        if existing is None:
            connection.execute(
                "INSERT INTO review_disposition "
                f"({SQLiteRuntimeStore._DISPOSITION_COLUMNS}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                disposition.columns(),
            )
            return
        stored = SQLiteRuntimeStore._decode_disposition(existing)
        if stored.identity()[:-1] != disposition.identity()[:-1]:
            raise RuntimeStoreError("conflicting review disposition replay")
        if stored.applicability != disposition.applicability:
            allowed = {
                "applicable": {"deferred", "amended"},
                "deferred": {"promoted", "amended"},
                "promoted": {"deferred", "amended"},
                "amended": {"promoted"},
            }
            if disposition.applicability not in allowed[stored.applicability]:
                raise RuntimeStoreError("review disposition applicability regressed")
        elif (
            stored.current_spec_blob != disposition.current_spec_blob
            # An amended specification may be amended again while the
            # original decision remains the same reviewed input.
            and stored.applicability != "amended"
        ):
            raise RuntimeStoreError("review disposition replay changed its spec")
        if (
            stored.current_spec_blob == disposition.current_spec_blob
            and stored.applicability == disposition.applicability
            and stored.verified_through == disposition.verified_through
            and stored.transitions == disposition.transitions
        ):
            return
        # The caller proves the new boundary descends from the stored one
        # through exact legal moves.  The trigger independently enforces that
        # transition identities are only extended, never rewritten.
        connection.execute(
            "UPDATE review_disposition SET current_spec_blob = ?, "
            "applicability = ?, verified_through = ?, transitions = ? "
            "WHERE execution_id = ?",
            (
                disposition.current_spec_blob, disposition.applicability,
                disposition.verified_through,
                json.dumps(list(disposition.transitions)),
                disposition.execution_id,
            ),
        )

    @staticmethod
    def _decode_disposition(row: tuple[object, ...]) -> ReviewDisposition:
        (
            execution_id, disposition, decision_commit, reviewed_spec_blob,
            current_spec_blob, artifact_publication, artifact_blob, transitions,
            applicability, verified_through,
        ) = row
        if not isinstance(transitions, str):
            raise RuntimeStoreError("review disposition transitions are invalid")
        try:
            decoded = tuple(json.loads(transitions))
        except (TypeError, json.JSONDecodeError) as error:
            raise RuntimeStoreError(
                "review disposition transitions are invalid"
            ) from error
        if not all(
            isinstance(item, str) and len(item) == 40 for item in decoded
        ):
            raise RuntimeStoreError("review disposition transitions are invalid")
        return ReviewDisposition(
            execution_id, disposition, decision_commit, reviewed_spec_blob,
            current_spec_blob, artifact_publication, artifact_blob, decoded,
            applicability, verified_through,
        )

    def _read_publication(
        self, execution_id: str,
    ) -> ReportPublication | None:
        if not self._path.exists():
            return None
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            row = connection.execute(
                f"SELECT {self._PUBLICATION_COLUMNS} FROM report_publication "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            return None if row is None else ReportPublication(*row)
        finally:
            connection.close()

    def publication(self, execution_id: str) -> ReportPublication | None:
        return self._read_publication(execution_id)

    def latest_publication(self, ticket_id: str) -> ReportPublication | None:
        """Select by chronological admission, never by ID, time or checkpoint."""
        rows = self.publications(ticket_id)
        return rows[0] if rows else None

    def publications(self, ticket_id: str) -> tuple[ReportPublication, ...]:
        if not self._path.exists():
            return ()
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            rows = connection.execute(
                f"SELECT {self._PUBLICATION_COLUMNS} FROM report_publication p "
                "JOIN execution e USING (execution_id) "
                "JOIN cycle c ON c.cycle_id = e.cycle_id "
                "WHERE c.ticket_id = ? ORDER BY e.rowid DESC", (ticket_id,),
            ).fetchall()
            return tuple(ReportPublication(*row) for row in rows)
        finally:
            connection.close()

    @staticmethod
    def _cycle_executions(
        connection: sqlite3.Connection, latest_execution_id: str,
    ) -> tuple[str, ...]:
        """Return one cycle's admitted executions newest first.

        Chronology comes from the durable predecessor links, never from
        implicit row order, timestamps or report filenames.
        """
        chain: list[str] = []
        seen: set[str] = set()
        current: str | None = latest_execution_id
        while current is not None:
            if current in seen:
                raise RuntimeStoreError("execution predecessor chain is cyclic")
            seen.add(current)
            chain.append(current)
            row = connection.execute(
                "SELECT predecessor_id FROM execution WHERE execution_id = ?",
                (current,),
            ).fetchone()
            if row is None:
                raise RuntimeStoreError(
                    f"missing execution admission: {current}"
                )
            current = row[0]
        return tuple(chain)

    def live_publications(self, ticket_id: str) -> tuple[ReportPublication, ...]:
        """Publications of the open cycle in exact admission order."""
        if not self._path.exists():
            return ()
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            connection.execute("BEGIN")
            cycle = connection.execute(
                "SELECT latest_execution_id FROM cycle WHERE ticket_id = ? "
                "AND closed = 0", (ticket_id,),
            ).fetchone()
            if cycle is None:
                return ()
            rows: list[ReportPublication] = []
            for execution_id in self._cycle_executions(connection, cycle[0]):
                row = connection.execute(
                    f"SELECT {self._PUBLICATION_COLUMNS} FROM report_publication "
                    "WHERE execution_id = ?", (execution_id,),
                ).fetchone()
                if row is not None:
                    rows.append(ReportPublication(*row))
            return tuple(rows)
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read live report publications: {error}"
            ) from error
        finally:
            connection.close()

    def disposition(self, execution_id: str) -> ReviewDisposition | None:
        if not self._path.exists():
            return None
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            row = connection.execute(
                f"SELECT {self._DISPOSITION_COLUMNS} FROM review_disposition "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            return None if row is None else self._decode_disposition(row)
        finally:
            connection.close()

    def latest_disposition(
        self, ticket_id: str, disposition: str | None = None, *,
        cycle_id: str | None = None,
    ) -> ReviewDisposition | None:
        """Historical inspection: newest admission, then its actual decision.

        A disposition filter is applied after selecting the newest execution,
        so an older successful decision can never answer for a newer one.
        Live authority uses :meth:`live_review_subjects` instead.
        """
        if not self._path.exists():
            return None
        clauses = ["c.ticket_id = ?"]
        values: list[object] = [ticket_id]
        if cycle_id is not None:
            clauses.append("e.cycle_id = ?")
            values.append(cycle_id)
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            selected = ", ".join(
                "d." + name.strip()
                for name in self._DISPOSITION_COLUMNS.split(",")
            )
            row = connection.execute(
                f"SELECT {selected} "
                "FROM review_disposition d "
                "JOIN report_publication p USING (execution_id) "
                "JOIN execution e USING (execution_id) "
                "JOIN cycle c ON c.cycle_id = e.cycle_id "
                f"WHERE {' AND '.join(clauses)} ORDER BY e.rowid DESC LIMIT 1",
                values,
            ).fetchone()
            if row is None:
                return None
            stored = self._decode_disposition(row)
            return (
                stored
                if disposition is None or stored.disposition == disposition
                else None
            )
        finally:
            connection.close()

    def live_review_subjects(
        self,
    ) -> tuple[tuple[str, ReportPublication, ReviewDisposition | None], ...]:
        """Return each open cycle's newest publication and actual decision.

        Only the newest admitted execution can be the live review subject; an
        older successful disposition is never presented as current authority.
        """
        if not self._path.exists():
            return ()
        connection = self._connect(read_only=True)
        try:
            self._validate_schema(connection)
            connection.execute("BEGIN")
            cycles = connection.execute(
                "SELECT ticket_id, latest_execution_id FROM cycle "
                "WHERE closed = 0 ORDER BY rowid"
            ).fetchall()
            subjects = []
            for ticket_id, latest in cycles:
                publication = None
                for execution_id in self._cycle_executions(connection, latest):
                    row = connection.execute(
                        f"SELECT {self._PUBLICATION_COLUMNS} FROM report_publication "
                        "WHERE execution_id = ?", (execution_id,),
                    ).fetchone()
                    if row is not None:
                        publication = ReportPublication(*row)
                        break
                if publication is None:
                    continue
                row = connection.execute(
                    f"SELECT {self._DISPOSITION_COLUMNS} FROM review_disposition "
                    "WHERE execution_id = ?", (publication.execution_id,),
                ).fetchone()
                subjects.append((
                    ticket_id,
                    publication,
                    None if row is None else self._decode_disposition(row),
                ))
            return tuple(subjects)
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read live review subjects: {error}"
            ) from error
        finally:
            connection.close()

    def record_disposition(self, disposition: ReviewDisposition) -> None:
        connection = None
        try:
            connection = self._connect(read_only=False)
            self._initialize_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            self._record_disposition(connection, disposition)
            connection.commit()
        except Exception as error:
            if connection is not None:
                connection.rollback()
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot record review disposition in {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def _replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        admission: AdmissionRequest | None = None, close: tuple[str, ...] = (),
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
    ) -> None:
        payload = json.dumps(state, sort_keys=True)
        connection = None
        try:
            connection = self._connect(read_only=False)
            self._initialize_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT revision FROM runtime_state WHERE id = 1"
            ).fetchone()
            observed_revision = "missing" if row is None else f"sqlite:{row[0]}"
            if expected_revision is not None and expected_revision != observed_revision:
                raise RuntimeStoreError(
                    "runtime state generation changed before intent commit"
                )
            revision = 1 if row is None else row[0] + 1
            if admission is not None:
                self._admit(connection, admission)
            for execution_id in close:
                admitted = self._admission(connection, execution_id)
                if admitted is None:
                    raise RuntimeStoreError(
                        f"missing settlement admission: {execution_id}"
                    )
                connection.execute(
                    "UPDATE cycle SET closed = 1 WHERE cycle_id = ?",
                    (admitted.cycle_id,),
                )
            for publication in publications:
                self._record_publication(connection, publication)
            for disposition in dispositions:
                self._record_disposition(connection, disposition)
            if state.get("phase") in {"agent_pending", "agent_running"} and (
                connection.execute(
                    "SELECT c.closed FROM cycle c JOIN execution e USING (cycle_id) "
                    "WHERE e.execution_id = ?", (state.get("execution_id"),),
                ).fetchone() == (1,)
            ):
                raise RuntimeStoreError("active execution cannot use a closed cycle")
            if row is None:
                connection.execute(
                    "INSERT INTO runtime_state (id, payload, revision) "
                    "VALUES (1, ?, ?)",
                    (payload, revision),
                )
            else:
                connection.execute(
                    "UPDATE runtime_state SET payload = ?, revision = ? WHERE id = 1",
                    (payload, revision),
                )
            self._commit(connection)
        except Exception as error:
            if connection is not None:
                connection.rollback()
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot write runtime database {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def supervision_authority(self) -> dict[str, str] | None:
        result = self._read_authority()
        return result

    def establish_systemd_authority(
        self,
        *,
        unit_name: str,
        state_key: str,
        env_file: Path,
        repository: Path,
    ) -> None:
        connection = None
        try:
            connection = self._connect(read_only=False)
            self._initialize_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "INSERT INTO supervision_authority "
                "(id, authority, unit_name, state_key, env_file, repository) "
                "VALUES (1, 'systemd', ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET authority='systemd', "
                "unit_name=excluded.unit_name, state_key=excluded.state_key, "
                "env_file=excluded.env_file, repository=excluded.repository",
                (unit_name, state_key, str(env_file), str(repository)),
            )
            connection.commit()
        except Exception as error:
            if connection is not None:
                connection.rollback()
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot establish systemd authority in {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def clear_systemd_authority(self) -> None:
        connection = None
        try:
            connection = self._connect(read_only=False)
            self._initialize_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM supervision_authority WHERE id = 1")
            connection.commit()
        except Exception as error:
            if connection is not None:
                connection.rollback()
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot clear systemd authority in {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def _read_authority(self) -> dict[str, str] | None:
        if not self._path.exists():
            return None
        connection = None
        try:
            connection = self._connect(read_only=True)
            self._validate_schema(connection)
            row = connection.execute(
                "SELECT authority, unit_name, state_key, env_file, repository "
                "FROM supervision_authority WHERE id = 1"
            ).fetchone()
            if row is None:
                return None
            keys = ("authority", "unit_name", "state_key", "env_file", "repository")
            if not all(isinstance(value, str) and value for value in row):
                raise RuntimeStoreError("runtime supervision authority is invalid")
            return dict(zip(keys, row, strict=True))
        except RuntimeStoreError:
            raise
        except (OSError, sqlite3.Error) as error:
            raise RuntimeStoreError(
                f"cannot read runtime authority {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()
