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

    def replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
    ) -> None: ...

    def admit(
        self, state: dict[str, object], admission: AdmissionRequest, *,
        expected_revision: str,
    ) -> None: ...

    def settle(
        self, state: dict[str, object], execution_ids: tuple[str, ...], *,
        expected_revision: str,
    ) -> None: ...


class SQLiteRuntimeStore:
    """Owner transactions for operational state and immutable admission facts.

    Admission is separate from ID reservation, resource intents and workflow
    observations. Only ``admit`` creates execution facts; ``replace`` cannot
    infer them from the remaining state payload.
    """

    schema_version = 3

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
    ) -> None:
        self._replace(state, expected_revision=expected_revision)

    def admit(
        self, state: dict[str, object], admission: AdmissionRequest, *,
        expected_revision: str,
    ) -> None:
        """Admit and bind in the same owner CAS transaction, before effects."""
        if not isinstance(expected_revision, str) or not expected_revision:
            raise RuntimeStoreError("admission requires an observed state revision")
        if state.get("execution_id") != admission.execution_id:
            raise RuntimeStoreError("admission does not match coordinator binding")
        self._replace(state, expected_revision=expected_revision, admission=admission)

    def settle(
        self, state: dict[str, object], execution_ids: tuple[str, ...], *,
        expected_revision: str,
    ) -> None:
        """Close exactly the operation's implementation cycles with settlement."""
        if not isinstance(expected_revision, str) or not expected_revision:
            raise RuntimeStoreError("settlement requires an observed state revision")
        if not all(isinstance(value, str) and value for value in execution_ids):
            raise RuntimeStoreError("settlement requires exact execution identities")
        self._replace(state, expected_revision=expected_revision, close=execution_ids)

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

    def _replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        admission: AdmissionRequest | None = None, close: tuple[str, ...] = (),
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
