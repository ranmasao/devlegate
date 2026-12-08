# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Derived current committed workflow index, prepared before atomic publication.

This boundary is independent of operational runtime authority. Its caller owns
the connection and must serialize observations and verify the control identity.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path

from .change_explorer import ObservationExpired
from .git import GitObservationError
from .tickets import (
    TicketContent,
    TicketError,
    bind_ticket_content,
    is_canonical_ticket_name,
)
from .workflow_projection import (
    WorkflowDirectory,
    WorkflowProjectionCache,
    _ParsedBlob,
)

# Increment whenever intrinsic parsing semantics change.
PARSER_VERSION = 1


def initialize(connection: sqlite3.Connection) -> None:
    """Create the current-facts tables in a database owned by the caller."""
    # Atomic creation makes this table a witness for the complete schema. An
    # existing schema needs no write lock, including after an owner restart.
    if connection.execute(
        "SELECT 1 FROM sqlite_master "
        "WHERE type = 'table' AND name = 'workflow_observation'"
    ).fetchone():
        return
    # executescript otherwise commits each DDL statement independently, letting
    # concurrent readers see the observation table before its dependent tables.
    with connection:
        connection.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS workflow_observation (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            control_head TEXT, parser_version INTEGER NOT NULL,
            latest_status TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS workflow_directory (
            state TEXT PRIMARY KEY, path TEXT NOT NULL,
            mode TEXT, object_id TEXT
        );
        CREATE TABLE IF NOT EXISTS workflow_claim (
            state TEXT NOT NULL, name TEXT NOT NULL, mode TEXT NOT NULL,
            object_id TEXT NOT NULL, PRIMARY KEY (state, name)
        );
        CREATE TABLE IF NOT EXISTS workflow_blob (
            object_id TEXT PRIMARY KEY, digest TEXT NOT NULL, error TEXT,
            title TEXT, body TEXT, type TEXT, target TEXT, start_head TEXT,
            abandonment_reason TEXT
        );
        CREATE TABLE IF NOT EXISTS workflow_dependency (
            object_id TEXT NOT NULL, position INTEGER NOT NULL,
            dependency TEXT NOT NULL, PRIMARY KEY (object_id, position)
        );
        COMMIT;
        """)


def mark_unknown(
    connection: sqlite3.Connection, *, parser_version: int = PARSER_VERSION,
):
    """Record a failed latest observation without replacing last known facts."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "INSERT INTO workflow_observation VALUES (1, NULL, ?, 'unknown') "
            "ON CONFLICT(singleton) DO UPDATE SET latest_status = 'unknown' "
            "WHERE latest_status != 'unknown'", (parser_version,),
        )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def specification(
    connection: sqlite3.Connection, object_id: str,
) -> TicketContent | None:
    """Reuse a verified immutable blob, without consulting current placement.

    A cache miss is not evidence that an admitted document has disappeared;
    callers acquire that exact Git object instead.
    """
    connection.execute("BEGIN")
    try:
        present = connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'workflow_observation'"
        ).fetchone()
        if not present:
            return None
        version = connection.execute(
            "SELECT parser_version FROM workflow_observation WHERE singleton = 1"
        ).fetchone()
        if version != (PARSER_VERSION,):
            return None
        row = connection.execute(
            "SELECT error, title, body, type, target, start_head, abandonment_reason "
            "FROM workflow_blob WHERE object_id = ?", (object_id,),
        ).fetchone()
        if row is None:
            return None
        if row[0] is not None:
            raise TicketError(f"invalid admitted specification: {row[0]}")
        dependencies = tuple(value for (value,) in connection.execute(
            "SELECT dependency FROM workflow_dependency WHERE object_id = ? "
            "ORDER BY position", (object_id,),
        ))
        return TicketContent(row[1], dependencies, *row[2:])
    finally:
        connection.rollback()


def _read(connection: sqlite3.Connection, *, required_head: str | None = None,
          include_bodies: bool = True):
    """Copy one coherent observation; no read transaction survives Git work."""
    own_transaction = not connection.in_transaction
    if own_transaction:
        connection.execute("BEGIN")
    try:
        observation = connection.execute(
            "SELECT control_head, parser_version, latest_status "
            "FROM workflow_observation"
        ).fetchone()
        if required_head is not None and (
            not observation or observation[0] != required_head
            or observation[1] != PARSER_VERSION or observation[2] != "current"
        ):
            if own_transaction:
                connection.commit()
            return observation, (), [], {}
        directories = tuple(WorkflowDirectory(*row) for row in connection.execute(
            "SELECT state, path, mode, object_id FROM workflow_directory ORDER BY rowid"
        ))
        claims = list(connection.execute(
            "SELECT state, name, mode, object_id FROM workflow_claim "
            "ORDER BY state, name"
        ))
        dependencies: dict[str, list[str]] = {}
        for oid, dependency in connection.execute(
            "SELECT object_id, dependency FROM workflow_dependency "
            "ORDER BY object_id, position"
        ):
            dependencies.setdefault(oid, []).append(dependency)
        blobs = {}
        body_column = "body" if include_bodies else "''"
        for row in connection.execute(
            f"SELECT object_id, digest, error, title, {body_column}, type, target, "
            "start_head, abandonment_reason FROM workflow_blob"
        ):
            oid, digest, error, title, body, kind, target, start_head, reason = row
            content = None if error is not None else TicketContent(
                title, tuple(dependencies.get(oid, ())), body, kind,
                target, start_head, reason,
            )
            blobs[oid] = _ParsedBlob(content, error, digest)
        if own_transaction:
            connection.commit()
        return observation, directories, claims, blobs
    except BaseException:
        if own_transaction:
            connection.rollback()
        raise


def current_graph(
    connection: sqlite3.Connection, repo: Path, paths: Mapping[str, str], head: str,
):
    """Return the graph only if the coherent current observation matches exactly."""
    observed_head, status, graph = observed_graph(
        connection, repo, paths, required_head=head,
    )
    return graph if observed_head == head and status == "current" else None


def observed_graph(
    connection: sqlite3.Connection, repo: Path, paths: Mapping[str, str],
    *, required_head: str | None = None, include_bodies: bool = True,
):
    """Return attribution and graph from the same read transaction, without Git."""
    observation, directories, claims, blobs = _read(
        connection, required_head=required_head, include_bodies=include_bodies,
    )
    if not observation or observation[0] is None:
        return None, "unknown" if observation else "initializing", None
    head, version, status = observation
    if required_head is not None and (
        head != required_head or version != PARSER_VERSION or status != "current"
    ):
        return head, status, None
    reader = WorkflowProjectionCache(repo, paths)
    if (version != PARSER_VERSION
            or {d.state: d.path for d in directories} != dict(reader._paths)):
        return head, "unknown", None
    by_state = {directory.state: directory for directory in directories}
    ordered = tuple(by_state[state] for state, _ in reader._paths)
    graph = reader._assemble(
        ordered,
        [(by_state[state], name, mode, oid) for state, name, mode, oid in claims],
        blobs,
    )
    return head, status, graph


def current_ticket(connection: sqlite3.Connection, repo: Path, name: str, *,
                   paths: Mapping[str, str] | None = None) -> dict:
    """Read a ticket and direct dependencies from one committed SQL snapshot.

    Graph-wide errors do not hide an individually valid ticket. A caller must
    validate the canonical identity before using this object-local boundary.
    """
    connection.execute("BEGIN")
    try:
        observation = connection.execute(
            "SELECT control_head, parser_version, latest_status "
            "FROM workflow_observation"
        ).fetchone()
        result = {"id": name, "control_head": None, "freshness": "initializing",
                  "resolution": "unknown", "entries": [], "dependencies": []}
        if not observation or observation[0] is None:
            if observation and observation[2] == "unknown":
                result["freshness"] = "unknown"
            connection.commit()
            return result
        head, version, status = observation
        result.update(control_head=head, freshness=(
            status if version == PARSER_VERSION else "unknown"
        ))
        if version != PARSER_VERSION or (paths is not None and dict(connection.execute(
            "SELECT state, path FROM workflow_directory"
        )) != dict(paths)):
            result["freshness"] = "unknown"
            connection.commit()
            return result
        rows = list(connection.execute(
            "SELECT c.name, c.state, d.path, c.mode, c.object_id, "
            "b.error, b.title, CASE WHEN c.name = ? THEN b.body END, "
            "b.type, b.target, b.start_head, "
            "b.abandonment_reason FROM workflow_claim c "
            "JOIN workflow_directory d ON d.state = c.state "
            "LEFT JOIN workflow_blob b ON b.object_id = c.object_id "
            "WHERE c.name = ? OR c.name IN ("
            "SELECT dependency || '.md' FROM workflow_dependency WHERE object_id IN ("
            "SELECT object_id FROM workflow_claim WHERE name = ?)) "
            "ORDER BY c.state, c.name", (name + ".md", name + ".md", name + ".md"),
        ))
        oids = {row[4] for row in rows}
        dependencies = {}
        # A join avoids both SQLite's variable limit and an N+1 query per blob.
        for oid, dependency in connection.execute(
            "SELECT object_id, dependency FROM workflow_dependency "
            "WHERE object_id IN (SELECT object_id FROM workflow_claim WHERE name = ? "
            "OR name IN (SELECT dependency || '.md' FROM workflow_dependency "
            "WHERE object_id IN (SELECT object_id FROM workflow_claim "
            "WHERE name = ?))) "
            "ORDER BY object_id, position", (name + ".md", name + ".md"),
        ):
            if oid in oids:
                dependencies.setdefault(oid, []).append(dependency)

        def resolve(ticket_name):
            matches = [row for row in rows if row[0] == ticket_name + ".md"]
            entries = [{"state": row[1], "path": f"{row[2]}/{row[0]}",
                        "blob": row[4], "mode": row[3]} for row in matches]
            value = {"id": ticket_name, "entries": entries}
            if len(matches) != 1:
                value["resolution"] = "ambiguous" if matches else "missing"
                return value
            row = matches[0]
            if (row[3] not in {"100644", "100755"} or row[5] is not None
                    or row[6] is None):
                value.update(resolution="malformed", diagnostic=row[5] or
                             "invalid managed ticket entry")
                return value
            content = TicketContent(row[6], tuple(dependencies.get(row[4], ())),
                                    row[7] or "", row[8], row[9], row[10], row[11])
            try:
                ticket = bind_ticket_content(repo / entries[0]["path"], row[1], content)
            except TicketError as error:
                value.update(resolution="malformed", diagnostic=str(error))
                return value
            value.update(resolution="resolved", state=ticket.state, title=ticket.title,
                         type=ticket.type, path=entries[0]["path"],
                         blob=row[4], depends_on=list(ticket.depends_on))
            if ticket_name == name:
                value["body"] = ticket.body
            return value

        ticket = resolve(name)
        result.update(ticket)
        result["dependencies"] = [resolve(dep) for dep in ticket.get("depends_on", ())]
        connection.commit()
        return result
    except BaseException:
        connection.rollback()
        raise


def observe(
    connection: sqlite3.Connection, repo: Path, paths: Mapping[str, str], head: str,
    *, parser_version: int = PARSER_VERSION, assemble_graph: bool = True,
):
    """Acquire an exact commit and atomically replace only changed current facts.

    The caller must independently verify that head is the intended canonical
    control observation. Acquisition errors mark latest status unknown without
    replacing the last successful observation.
    """
    previous, old_directories, old_claims, old_blobs = _read(
        connection, include_bodies=assemble_graph,
    )
    # This temporary helper supplies the existing verified Git decoders and graph
    # assembly only; its process-local caches are neither populated nor retained.
    try:
        reader = WorkflowProjectionCache(repo, paths)
        from .workflow_projection import _OID

        if not _OID.fullmatch(head) or reader._git(
            "rev-parse", "--verify", f"{head}^{{commit}}",
        ) != head.encode("ascii") + b"\n":
            raise GitObservationError(f"not an exact control commit: {head}")
        tree = reader._tree(head, *dict.fromkeys(paths.values()))
        directories = tuple(
            WorkflowDirectory(state, path, *tree.get(path, (None, None)))
            for state, path in reader._paths
        )
        old_by_state = {directory.state: directory for directory in old_directories}
        claims = []
        listings = {}
        for directory in directories:
            if old_by_state.get(directory.state) == directory:
                claims.extend(row for row in old_claims if row[0] == directory.state)
            elif directory.mode == "040000" and directory.object_id is not None:
                oid = directory.object_id
                if oid not in listings:
                    listings[oid] = reader._tree(oid, recursive=True)
                claims.extend(
                    (directory.state, name, mode, obj)
                    for name, (mode, obj) in sorted(listings[oid].items())
                    if "/" not in name and is_canonical_ticket_name(name)
                )
        required = {obj for _, _, mode, obj in claims if mode in {"100644", "100755"}}
        reusable = old_blobs if previous and previous[1] == parser_version else {}
        blobs = {oid: reusable[oid] for oid in required if oid in reusable}
        blobs.update(reader._read_blobs(sorted(required - blobs.keys())))
        graph = None
        if assemble_graph:
            by_state = {directory.state: directory for directory in directories}
            graph = reader._assemble(
                directories,
                [(by_state[state], name, mode, oid)
                 for state, name, mode, oid in claims],
                blobs,
            )
    except (GitObservationError, ObservationExpired, OSError, TicketError):
        mark_unknown(connection, parser_version=parser_version)
        raise

    if (previous == (head, parser_version, "current")
            and old_directories == directories and set(old_claims) == set(claims)
            and required == old_blobs.keys()):
        return graph

    connection.execute("BEGIN IMMEDIATE")
    try:
        old_d = {
            d.state: (d.state, d.path, d.mode, d.object_id) for d in old_directories
        }
        new_d = {d.state: (d.state, d.path, d.mode, d.object_id) for d in directories}
        for state in old_d.keys() - new_d.keys():
            connection.execute(
                "DELETE FROM workflow_directory WHERE state = ?", (state,),
            )
        for state, row in new_d.items():
            if old_d.get(state) != row:
                connection.execute(
                    "INSERT OR REPLACE INTO workflow_directory VALUES (?, ?, ?, ?)",
                    row,
                )
        for row in set(old_claims) - set(claims):
            connection.execute(
                "DELETE FROM workflow_claim WHERE state = ? AND name = ?", row[:2],
            )
        for row in set(claims) - set(old_claims):
            connection.execute("INSERT INTO workflow_claim VALUES (?, ?, ?, ?)", row)
        for oid in old_blobs.keys() - required:
            connection.execute(
                "DELETE FROM workflow_dependency WHERE object_id = ?", (oid,),
            )
            connection.execute("DELETE FROM workflow_blob WHERE object_id = ?", (oid,))
        for oid in required - reusable.keys():
            parsed = blobs[oid]
            content = parsed.content
            connection.execute(
                "DELETE FROM workflow_dependency WHERE object_id = ?", (oid,),
            )
            connection.execute(
                "INSERT OR REPLACE INTO workflow_blob "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (oid, parsed.digest, parsed.error, content.title if content else None,
                 content.body if content else None, content.type if content else None,
                 content.target if content else None,
                 content.start_head if content else None,
                 content.abandonment_reason if content else None),
            )
            if content:
                connection.executemany(
                    "INSERT INTO workflow_dependency VALUES (?, ?, ?)",
                    [(oid, index, dep) for index, dep in enumerate(content.depends_on)],
                )
        if previous != (head, parser_version, "current"):
            connection.execute(
                "INSERT OR REPLACE INTO workflow_observation "
                "VALUES (1, ?, ?, 'current')",
                (head, parser_version),
            )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return graph
