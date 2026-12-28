# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""The two scratch facts not supplied by installation or native Git evidence."""

import re
from dataclasses import dataclass
from enum import StrEnum


class ScratchDisposition(StrEnum):
    OPEN = "open"
    RETAIN = "retain"
    REMOVE = "remove"
    REMOVED = "removed"


@dataclass(frozen=True)
class TransferScratch:
    attempt: str
    storage: str | None
    disposition: ScratchDisposition = ScratchDisposition.OPEN

    def __post_init__(self):
        if not re.fullmatch(r"[0-9a-f]{64}", self.attempt):
            raise ValueError("invalid scratch attempt")
        if self.storage is not None and not re.fullmatch(
            rf"{self.attempt}-[a-z0-9_]+", self.storage,
        ):
            raise ValueError("invalid scratch storage")
        if not isinstance(self.disposition, ScratchDisposition):
            raise ValueError("invalid scratch disposition")


SCHEMA = {
    "transfer_scratch": (
        "CREATE TABLE transfer_scratch ("
        "attempt TEXT PRIMARY KEY NOT NULL REFERENCES workspace_installation(attempt), "
        "storage TEXT, disposition TEXT NOT NULL DEFAULT 'open' "
        "CHECK (disposition IN ('open', 'retain', 'remove', 'removed')), "
        "CHECK (storage IS NULL OR (substr(storage, 1, 65) = attempt || '-' "
        "AND length(storage) > 65 AND substr(storage, 66) NOT GLOB '*[^a-z0-9_]*')))"
    ),
    "transfer_scratch_no_delete": (
        "CREATE TRIGGER transfer_scratch_no_delete BEFORE DELETE ON transfer_scratch "
        "BEGIN SELECT RAISE(ABORT, 'scratch custody is retained'); END"
    ),
    "transfer_scratch_insert": (
        "CREATE TRIGGER transfer_scratch_insert BEFORE INSERT ON transfer_scratch "
        "WHEN NEW.disposition != 'open' OR EXISTS "
        "(SELECT 1 FROM transfer_scratch WHERE attempt = NEW.attempt) OR NOT EXISTS "
        "(SELECT 1 FROM workspace_installation WHERE attempt = NEW.attempt "
        "AND candidate IS NULL) BEGIN SELECT RAISE(ABORT, "
        "'scratch requires an untouched installation'); END"
    ),
    "transfer_scratch_update": (
        "CREATE TRIGGER transfer_scratch_update BEFORE UPDATE ON transfer_scratch "
        "WHEN NEW.attempt != OLD.attempt OR NEW.storage IS NOT OLD.storage "
        "OR (NEW.disposition != OLD.disposition AND NOT "
        "((OLD.disposition = 'open' AND NEW.disposition IN ('retain', 'remove')) "
        "OR (OLD.disposition = 'remove' AND NEW.disposition = 'removed'))) "
        "OR NOT EXISTS (SELECT 1 FROM workspace_installation "
        "WHERE attempt = NEW.attempt AND settled = 1) "
        "BEGIN SELECT RAISE(ABORT, 'scratch custody cannot be rewritten'); END"
    ),
}
