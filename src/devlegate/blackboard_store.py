# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Ticket note values, relational constraints and bounded tool rendering."""

from __future__ import annotations

import hmac
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from devlegate.runtime_store import SQLiteRuntimeStore

ENTRY_BYTES = 16 * 1024
TICKET_BYTES = 128 * 1024
ENTRY_COUNT = 32
PAGE_BYTES = 8 * 1024
_ID = re.compile(r"[0-9a-f]{32}")
FORMATS = {"text", "json", "diagnostic"}

SCHEMA = {
    "blackboard_note": (
        "CREATE TABLE blackboard_note ("
        "id TEXT PRIMARY KEY NOT NULL CHECK (length(id) = 32 "
        "AND id NOT GLOB '*[^0-9a-f]*'), "
        "ticket_id TEXT NOT NULL CHECK (length(ticket_id) > 0), "
        "title TEXT NOT NULL CHECK (length(CAST(title AS BLOB)) BETWEEN 1 AND 160), "
        "format TEXT NOT NULL CHECK (format IN ('text', 'json', 'diagnostic')), "
        "content TEXT NOT NULL CHECK (length(CAST(content AS BLOB)) <= 16384), "
        "byte_length INTEGER GENERATED ALWAYS AS "
        "(length(CAST(content AS BLOB))) VIRTUAL, "
        "sha256 TEXT NOT NULL CHECK (length(sha256) = 64 "
        "AND sha256 NOT GLOB '*[^0-9a-f]*'), "
        "creation_order INTEGER NOT NULL CHECK (typeof(creation_order) = 'integer' "
        "AND creation_order BETWEEN 1 AND 32), "
        "creator_execution TEXT NOT NULL REFERENCES execution(execution_id), "
        "cursor_key TEXT NOT NULL CHECK (length(cursor_key) = 32 "
        "AND cursor_key NOT GLOB '*[^0-9a-f]*'), UNIQUE(ticket_id, creation_order))"
    ),
    "blackboard_note_duplicate": (
        "CREATE INDEX blackboard_note_duplicate "
        "ON blackboard_note(ticket_id, sha256, title, format)"
    ),
    "blackboard_note_admission": (
        "CREATE TRIGGER blackboard_note_admission BEFORE INSERT ON blackboard_note "
        "WHEN EXISTS (SELECT 1 FROM blackboard_note WHERE id = NEW.id) "
        "OR EXISTS (SELECT 1 FROM blackboard_note WHERE ticket_id = NEW.ticket_id "
        "AND creation_order = NEW.creation_order) "
        "OR EXISTS (SELECT 1 FROM blackboard_note WHERE ticket_id = NEW.ticket_id "
        "AND title = NEW.title AND format = NEW.format AND content = NEW.content) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "WHERE e.execution_id = NEW.creator_execution AND c.ticket_id = NEW.ticket_id) "
        "OR NEW.creation_order != (SELECT COALESCE(max(creation_order), 0) + 1 "
        "FROM blackboard_note WHERE ticket_id = NEW.ticket_id) "
        "OR (SELECT COALESCE(sum(byte_length), 0) FROM blackboard_note "
        "WHERE ticket_id = NEW.ticket_id) + length(CAST(NEW.content AS BLOB)) > 131072 "
        "BEGIN SELECT RAISE(ABORT, 'invalid immutable blackboard note'); END"
    ),
    "blackboard_note_no_update": (
        "CREATE TRIGGER blackboard_note_no_update BEFORE UPDATE ON blackboard_note "
        "BEGIN SELECT RAISE(ABORT, 'blackboard note is immutable'); END"
    ),
    "blackboard_note_no_delete": (
        "CREATE TRIGGER blackboard_note_no_delete BEFORE DELETE ON blackboard_note "
        "BEGIN SELECT RAISE(ABORT, 'blackboard note is retained'); END"
    ),
}


class BlackboardError(RuntimeError):
    """A bounded public status, never an OS error or file path."""


def serialize(value: object) -> bytes:
    # Escape control characters and Unicode formatting controls in tool output.
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return "".join(
        json.dumps(char, ensure_ascii=True)[1:-1]
        if ord(char) >= 127 and unicodedata.category(char) in {"Cc", "Cf", "Zl", "Zp"}
        else char for char in text
    ).encode("utf-8")


def _validate(title: str, content: str, format: str) -> bytes:
    if (not isinstance(title, str) or not title.strip()
            or any(unicodedata.category(c)[0] in "CZ" and c != " " for c in title)
            or not isinstance(content, str) or not isinstance(format, str)
            or format not in FORMATS):
        raise BlackboardError("INVALID_REQUEST")
    try:
        raw = content.encode("utf-8")
        title_bytes = title.encode("utf-8")
    except UnicodeError as error:
        raise BlackboardError("INVALID_REQUEST") from error
    if len(raw) > ENTRY_BYTES or len(title_bytes) > 160:
        raise BlackboardError("LIMIT_EXCEEDED")
    return raw


@dataclass(frozen=True)
class Note:
    id: str
    title: str
    format: str
    byte_length: int
    sha256: str
    creation_order: int
    creator_execution: str
    cursor_key: str
    content: str = ""

    def metadata(self) -> dict:
        return {key: getattr(self, key) for key in (
            "id", "title", "format", "byte_length", "sha256", "creation_order",
        )}

    def cursor(self, query: str, position: str = "") -> str:
        signature = hmac.digest(
            bytes.fromhex(self.cursor_key), f"{self.id}:{query}:{position}".encode(),
            "sha256",
        ).hex()
        # List cursors carry the exact anchor ID for an indexed lookup. They
        # remain opaque 64-hex tokens, authenticated within this ticket's row.
        return (self.id + signature[:32]) if query == "list" else position + signature


class BlackboardStore:
    """Owner-only renderer bound to the existing project store and ticket."""

    def __init__(self, runtime: SQLiteRuntimeStore, ticket: str) -> None:
        self._runtime = runtime
        self._ticket = ticket

    def save(self, title: str, content: str, format: str, *, execution: str) -> dict:
        return self._runtime.save_blackboard_note(
            self._ticket, execution, title, content, format,
        )

    @staticmethod
    def _page(cursor: str | None, **fields: object) -> dict:
        return {"status": "OK", "untrusted": True, "complete": cursor is None,
                "has_more": cursor is not None, "next_cursor": cursor, **fields}

    def list(self, cursor: str | None) -> dict:
        before = ENTRY_COUNT + 1
        if cursor is not None:
            if not re.fullmatch(r"[0-9a-f]{64}", cursor):
                raise BlackboardError("INVALID_CURSOR")
            note = self._runtime.blackboard_note(
                self._ticket, cursor[:32], metadata=True,
            )
            if note is None or not hmac.compare_digest(cursor, note.cursor("list")):
                raise BlackboardError("INVALID_CURSOR")
            before = note.creation_order
        notes = self._runtime.list_blackboard_notes(self._ticket, before=before)
        page = self._page(None, entries=[])
        entries: list[dict] = []
        for index, note in enumerate(notes):
            after = note.cursor("list") if index + 1 < len(notes) else None
            candidate = self._page(after, entries=[*entries, note.metadata()])
            if len(serialize(candidate)) > PAGE_BYTES:
                break
            page = candidate
            entries.append(note.metadata())
        return page

    def read(self, note_id: str, cursor: str | None) -> dict:
        if not _ID.fullmatch(note_id):
            raise BlackboardError("INVALID_REQUEST")
        note = self._runtime.blackboard_note(self._ticket, note_id)
        if note is None:
            raise BlackboardError("NOT_FOUND")
        start = 0
        if cursor is not None:
            if not re.fullmatch(r"[0-9a-f]{68}", cursor):
                raise BlackboardError("INVALID_CURSOR")
            start = int(cursor[:4], 16)
            expected = note.cursor("read", cursor[:4])
            if (not 0 < start < len(note.content)
                    or not hmac.compare_digest(cursor, expected)):
                raise BlackboardError("INVALID_CURSOR")

        def at(end: int) -> dict:
            after = None
            if end < len(note.content):
                after = note.cursor("read", f"{end:04x}")
            return self._page(
                after, id=note.id, format=note.format, content=note.content[start:end],
                byte_length=note.byte_length, full_sha256=note.sha256,
            )

        complete = at(len(note.content))
        if len(serialize(complete)) <= PAGE_BYTES:
            return complete
        low, high = start, len(note.content) - 1
        while low < high:
            mid = (low + high + 1) // 2
            if len(serialize(at(mid))) <= PAGE_BYTES:
                low = mid
            else:
                high = mid - 1
        return at(low)
