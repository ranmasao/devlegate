# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Unique preservation intent and settlement; never current Git proof.

Attribution references either an execution or its reserved installation. Resource,
cycle, endpoint and generation are derived through that subject, not copied.
"""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Pin:
    ref: str
    execution: str | None
    installation: str | None
    head: str
    local_created: bool = False
    remote_stage: int = 0


class PinError(ValueError):
    """The exact admitted preservation effect cannot be proved or advanced."""


class PinFacts:
    """One bounded owner call's connection, not a cache or Git authority."""

    def __init__(self, connection, commit, subject):
        self.connection = connection
        self.commit = commit
        self.subject = subject
        self.revision = connection.execute(
            "SELECT revision FROM runtime_state WHERE id = 1",
        ).fetchone()[0]

    def read(self, ref: str) -> Pin | None:
        row = self.connection.execute(
            "SELECT ref, execution, installation, head, local_created, remote_stage "
            "FROM preservation_pin WHERE ref = ?", (ref,),
        ).fetchone()
        return Pin(*row) if row is not None else None

    def authorize(self, execution: str, generation: str, *, retiring=False) -> None:
        """Historical subjects remain readable, but cannot grant mutation rights."""
        row = self.connection.execute(
            "SELECT 1 FROM resource_intent r "
            "JOIN resource_custody s USING (generation) "
            "JOIN cycle c USING (cycle_id) "
            "WHERE r.generation = ? "
            "AND (s.role = 'current' OR (? AND s.role = 'retiring')) "
            "AND c.closed = 0 "
            "AND (EXISTS (SELECT 1 FROM execution e WHERE e.execution_id = ? "
            "AND e.cycle_id = c.cycle_id AND c.latest_execution_id = e.execution_id) "
            "OR EXISTS (SELECT 1 FROM workspace_installation i "
            "WHERE i.generation = r.generation "
            "AND ? IN (i.source_execution, i.execution_id) "
            "AND (c.latest_execution_id = i.source_execution OR "
            "(c.latest_execution_id = i.execution_id "
            "AND (? = i.execution_id OR i.settled = 0))) "
            "AND i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
            "WHERE n.generation = r.generation)))",
            (generation, retiring, execution, execution, execution),
        ).fetchone()
        revision = self.connection.execute(
            "SELECT revision FROM runtime_state WHERE id = 1",
        ).fetchone()
        if row is None or revision is None or revision[0] != self.revision:
            raise PinError("pin mutation has no current exact owner permission")

    def write(self, before: Pin | None, after: Pin, *, execution, generation,
              retiring=False):
        connection = self.connection
        connection.execute("BEGIN IMMEDIATE")
        try:
            self.authorize(execution, generation, retiring=retiring)
            if after.execution != execution and not (
                after.execution is None and connection.execute(
                    "SELECT 1 FROM workspace_installation WHERE attempt = ? "
                    "AND execution_id = ? AND generation = ?",
                    (after.installation, execution, generation),
                ).fetchone() is not None
            ):
                raise PinError("pin subject differs from the authorized execution")
            if self.read(after.ref) != before:
                raise PinError("pin intent changed before settlement")
            if before is not None and replace(
                after, local_created=before.local_created,
                remote_stage=before.remote_stage,
            ) != before:
                raise PinError("pin immutable identity differs")
            if before is None:
                connection.execute(
                    "INSERT INTO preservation_pin VALUES (?, ?, ?, ?, ?, ?)",
                    (after.ref, after.execution, after.installation, after.head,
                     after.local_created, after.remote_stage),
                )
            else:
                connection.execute(
                    "UPDATE preservation_pin SET local_created = ?, remote_stage = ? "
                    "WHERE ref = ?",
                    (after.local_created, after.remote_stage, after.ref),
                )
            self.commit(connection)
        except Exception:
            connection.rollback()
            raise


PIN_SCHEMA = {
    "workspace_installation_generation": (
        "CREATE INDEX workspace_installation_generation "
        "ON workspace_installation(generation)"
    ),
    "preservation_pin": (
        "CREATE TABLE preservation_pin ("
        "ref TEXT PRIMARY KEY NOT NULL CHECK (ref LIKE 'refs/devlegate/%'), "
        "execution TEXT REFERENCES execution(execution_id), "
        "installation TEXT REFERENCES workspace_installation(attempt), "
        "head TEXT NOT NULL CHECK (length(head) = 40 "
        "AND head NOT GLOB '*[^0-9a-f]*'), "
        "local_created INTEGER NOT NULL CHECK (local_created IN (0, 1)), "
        "remote_stage INTEGER NOT NULL CHECK (remote_stage IN (0, 1, 2)), "
        "CHECK ((execution IS NULL) != (installation IS NULL)), "
        "CHECK (remote_stage = 0 OR local_created = 1))"
    ),
    "preservation_pin_update": (
        "CREATE TRIGGER preservation_pin_update BEFORE UPDATE ON preservation_pin "
        "WHEN NEW.ref != OLD.ref OR NEW.execution IS NOT OLD.execution "
        "OR NEW.installation IS NOT OLD.installation OR NEW.head != OLD.head "
        "OR NOT ((NEW.local_created = 1 AND OLD.local_created = 0 "
        "AND NEW.remote_stage = OLD.remote_stage) OR "
        "(NEW.local_created = OLD.local_created "
        "AND NEW.remote_stage = OLD.remote_stage + 1)) "
        "BEGIN SELECT RAISE(ABORT, 'pin identity or transition differs'); END"
    ),
    "preservation_pin_insert": (
        "CREATE TRIGGER preservation_pin_insert BEFORE INSERT ON preservation_pin "
        "WHEN EXISTS (SELECT 1 FROM preservation_pin WHERE ref = NEW.ref) "
        "OR NEW.local_created != 0 OR NEW.remote_stage != 0 OR NOT EXISTS ("
        "SELECT 1 FROM resource_intent r JOIN cycle c USING (cycle_id) "
        "LEFT JOIN execution e ON e.execution_id = NEW.execution "
        "LEFT JOIN workspace_installation i ON i.attempt = NEW.installation "
        "WHERE (e.cycle_id = c.cycle_id OR i.generation = r.generation) "
        "AND NEW.ref IN ("
        "'refs/devlegate/executions/' || c.ticket_id || '/' || "
        "coalesce(e.execution_id, i.execution_id), "
        "'refs/devlegate/reconciliation/' || c.ticket_id || '/' || "
        "coalesce(e.execution_id, i.execution_id), "
        "'refs/devlegate/reconciliation/' || c.ticket_id || '/' || "
        "coalesce(e.execution_id, i.execution_id) || '-rewritten', "
        "'refs/devlegate/recovery/workspace/' || c.ticket_id || '/' || "
        "coalesce(e.execution_id, i.execution_id), "
        "'refs/devlegate/recovery/force-retry/' || c.ticket_id || '/' || "
        "coalesce(e.execution_id, i.execution_id), "
        "'refs/devlegate/recovery/installation/' || c.ticket_id || '/' || "
        "coalesce(e.execution_id, i.execution_id))) "
        "BEGIN SELECT RAISE(ABORT, 'pin has no exact canonical subject'); END"
    ),
    "preservation_pin_no_delete": (
        "CREATE TRIGGER preservation_pin_no_delete BEFORE DELETE ON preservation_pin "
        "BEGIN SELECT RAISE(ABORT, 'pin attribution is retained'); END"
    ),
}
