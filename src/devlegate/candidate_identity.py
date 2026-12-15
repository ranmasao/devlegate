# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Native immutable review-source identities, separate from workspace custody.

These relations do not adapt old publication WALs or historical reports.
"""

from dataclasses import dataclass

CANDIDATE_SCHEMA = {
    "cycle_discard": (
        "CREATE TABLE cycle_discard ("
        "cycle_id TEXT PRIMARY KEY NOT NULL REFERENCES cycle(cycle_id), "
        "execution_id TEXT UNIQUE NOT NULL REFERENCES execution(execution_id), "
        "kind TEXT NOT NULL CHECK (kind IN ('reset', 'drop', 'abandonment')), "
        "authority TEXT NOT NULL CHECK (length(authority) = 40 "
        "AND authority NOT GLOB '*[^0-9a-f]*'))"
    ),
    "cycle_discard_admission": (
        "CREATE TRIGGER cycle_discard_admission BEFORE INSERT ON cycle_discard WHEN "
        "EXISTS (SELECT 1 FROM cycle_discard WHERE cycle_id = NEW.cycle_id) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "WHERE e.execution_id = NEW.execution_id AND e.cycle_id = NEW.cycle_id "
        "AND c.latest_execution_id = e.execution_id AND c.closed = 0) "
        "BEGIN SELECT RAISE(ABORT, 'discard requires exact open cycle'); END"
    ),
    "cycle_discard_no_update": (
        "CREATE TRIGGER cycle_discard_no_update BEFORE UPDATE ON cycle_discard "
        "BEGIN SELECT RAISE(ABORT, 'cycle discard is immutable'); END"
    ),
    "cycle_discard_no_delete": (
        "CREATE TRIGGER cycle_discard_no_delete BEFORE DELETE ON cycle_discard "
        "BEGIN SELECT RAISE(ABORT, 'cycle discard is retained'); END"
    ),
    "candidate": (
        "CREATE TABLE candidate ("
        "creating_execution TEXT PRIMARY KEY NOT NULL "
        "REFERENCES execution(execution_id), "
        "checkpoint TEXT NOT NULL CHECK (length(checkpoint) = 40 "
        "AND checkpoint NOT GLOB '*[^0-9a-f]*'), "
        "ref TEXT UNIQUE NOT NULL, "
        "absent_before_create INTEGER NOT NULL CHECK (absent_before_create = 1), "
        "confirmed INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1)), "
        "retirement_kind TEXT CHECK (retirement_kind IN "
        "('done', 'reset', 'drop', 'abandonment')), "
        "retirement_control TEXT CHECK (length(retirement_control) = 40 "
        "AND retirement_control NOT GLOB '*[^0-9a-f]*'), "
        "absent INTEGER NOT NULL DEFAULT 0 CHECK (absent IN (0, 1)), "
        "source_execution TEXT GENERATED ALWAYS AS (creating_execution) VIRTUAL, "
        "FOREIGN KEY (source_execution, creating_execution, checkpoint) "
        "REFERENCES execution_source(execution_id, candidate_execution, checkpoint) "
        "DEFERRABLE INITIALLY DEFERRED, "
        "UNIQUE (creating_execution, checkpoint), "
        "CHECK ((retirement_kind IS NULL) = (retirement_control IS NULL)), "
        "CHECK (absent = 0 OR retirement_kind IS NOT NULL))"
    ),
    "candidate_admission": (
        "CREATE TRIGGER candidate_admission BEFORE INSERT ON candidate WHEN "
        "EXISTS (SELECT 1 FROM candidate WHERE "
        "creating_execution = NEW.creating_execution OR ref = NEW.ref) "
        "OR EXISTS (SELECT 1 FROM execution_source "
        "WHERE execution_id = NEW.creating_execution) "
        "OR NEW.absent_before_create != 1 OR NEW.confirmed != 0 "
        "OR NEW.retirement_kind IS NOT NULL OR NEW.absent != 0 "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "WHERE e.execution_id = NEW.creating_execution AND c.closed = 0 "
        "AND c.latest_execution_id = e.execution_id AND NEW.ref = "
        "'refs/heads/devlegate/candidate/' || c.ticket_id || '/' || e.execution_id) "
        "BEGIN SELECT RAISE(ABORT, "
        "'candidate requires unique current create intent'); END"
    ),
    "candidate_monotonic": (
        "CREATE TRIGGER candidate_monotonic BEFORE UPDATE ON candidate WHEN "
        "NEW.creating_execution != OLD.creating_execution "
        "OR NEW.checkpoint != OLD.checkpoint OR NEW.ref != OLD.ref "
        "OR NEW.absent_before_create != OLD.absent_before_create "
        "OR NEW.confirmed < OLD.confirmed OR NEW.absent < OLD.absent "
        "OR (OLD.retirement_kind IS NOT NULL AND "
        "(NEW.retirement_kind IS NOT OLD.retirement_kind "
        "OR NEW.retirement_control IS NOT OLD.retirement_control)) "
        "OR (OLD.retirement_kind IS NOT NULL AND NEW.confirmed != OLD.confirmed) "
        "OR (OLD.retirement_kind IS NULL AND NEW.absent != 0) "
        "BEGIN SELECT RAISE(ABORT, "
        "'candidate identity and settlement are monotonic'); END"
    ),
    "candidate_retirement_consumers": (
        "CREATE TRIGGER candidate_retirement_consumers BEFORE UPDATE ON candidate "
        "WHEN OLD.retirement_kind IS NULL AND NEW.retirement_kind IS NOT NULL "
        "AND (EXISTS (SELECT 1 FROM execution_source s JOIN execution e "
        "ON e.execution_id = s.execution_id JOIN cycle c USING (cycle_id) "
        "WHERE s.candidate_execution = OLD.creating_execution AND c.closed = 0) "
        "OR EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "WHERE e.execution_id = OLD.creating_execution AND c.closed = 0)) "
        "BEGIN SELECT RAISE(ABORT, 'candidate still has an open-cycle consumer'); END"
    ),
    "candidate_no_delete": (
        "CREATE TRIGGER candidate_no_delete BEFORE DELETE ON candidate "
        "BEGIN SELECT RAISE(ABORT, 'candidate identity is retained'); END"
    ),
    "candidate_settled_retirement": (
        "CREATE TRIGGER candidate_settled_retirement BEFORE UPDATE ON candidate "
        "WHEN OLD.retirement_kind IS NULL AND NEW.retirement_kind IS NOT NULL "
        "AND EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) WHERE "
        "(e.execution_id = OLD.creating_execution OR EXISTS ("
        "SELECT 1 FROM execution_source s WHERE s.execution_id = e.execution_id "
        "AND s.candidate_execution = OLD.creating_execution)) "
        "AND c.closed = 1 AND NOT EXISTS (SELECT 1 FROM delivery d "
        "WHERE d.cycle_id = e.cycle_id AND d.completed = 1) "
        "AND NOT EXISTS (SELECT 1 FROM cycle_discard x "
        "WHERE x.cycle_id = e.cycle_id)) "
        "BEGIN SELECT RAISE(ABORT, "
        "'candidate retirement requires settled consumer cycles'); END"
    ),
    "candidate_retirement_authority": (
        "CREATE TRIGGER candidate_retirement_authority BEFORE UPDATE ON candidate "
        "WHEN OLD.retirement_kind IS NULL AND NEW.retirement_kind IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "WHERE c.closed = 1 AND (e.execution_id = OLD.creating_execution "
        "OR EXISTS (SELECT 1 FROM execution_source s "
        "WHERE s.execution_id = e.execution_id "
        "AND s.candidate_execution = OLD.creating_execution)) AND ("
        "(NEW.retirement_kind = 'done' AND EXISTS (SELECT 1 FROM delivery d "
        "WHERE d.cycle_id = c.cycle_id AND d.completed = 1 "
        "AND d.done_commit = NEW.retirement_control)) OR EXISTS ("
        "SELECT 1 FROM cycle_discard x WHERE x.cycle_id = c.cycle_id "
        "AND x.kind = NEW.retirement_kind "
        "AND x.authority = NEW.retirement_control))) "
        "BEGIN SELECT RAISE(ABORT, "
        "'candidate retirement requires exact cycle disposition'); END"
    ),
    "execution_source": (
        "CREATE TABLE execution_source ("
        "execution_id TEXT PRIMARY KEY NOT NULL REFERENCES execution(execution_id), "
        "checkpoint TEXT NOT NULL CHECK (length(checkpoint) = 40 "
        "AND checkpoint NOT GLOB '*[^0-9a-f]*'), "
        "effective_base TEXT NOT NULL CHECK (length(effective_base) = 40 "
        "AND effective_base NOT GLOB '*[^0-9a-f]*'), "
        "candidate_execution TEXT, product_ref TEXT, "
        "product_tip TEXT CHECK (length(product_tip) = 40 "
        "AND product_tip NOT GLOB '*[^0-9a-f]*'), "
        "validation_execution TEXT REFERENCES report_publication(execution_id), "
        "UNIQUE (execution_id, candidate_execution, checkpoint), "
        "FOREIGN KEY (candidate_execution, checkpoint) "
        "REFERENCES candidate(creating_execution, checkpoint), "
        "CHECK ((candidate_execution IS NULL) = (product_ref IS NOT NULL)), "
        "CHECK ((product_ref IS NULL) = (product_tip IS NULL)), "
        "CHECK (product_ref IS NULL OR product_ref GLOB 'refs/heads/*'))"
    ),
    "execution_source_candidate": (
        "CREATE INDEX execution_source_candidate "
        "ON execution_source(candidate_execution)"
    ),
    "execution_source_admission": (
        "CREATE TRIGGER execution_source_admission BEFORE INSERT ON execution_source "
        "WHEN EXISTS (SELECT 1 FROM execution_source "
        "WHERE execution_id = NEW.execution_id) "
        "OR (EXISTS (SELECT 1 FROM candidate "
        "WHERE creating_execution = NEW.execution_id) "
        "AND NEW.candidate_execution IS NOT NEW.execution_id) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "JOIN resource_intent r ON r.cycle_id = e.cycle_id "
        "WHERE e.execution_id = NEW.execution_id AND c.closed = 0 "
        "AND c.latest_execution_id = e.execution_id "
        "AND e.admitted_base = NEW.effective_base) "
        "OR (NEW.candidate_execution IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM candidate k JOIN execution source "
        "ON source.execution_id = k.creating_execution "
        "JOIN resource_intent origin ON origin.cycle_id = source.cycle_id "
        "JOIN execution recipient ON recipient.execution_id = NEW.execution_id "
        "JOIN resource_intent target ON target.cycle_id = recipient.cycle_id "
        "WHERE k.creating_execution = NEW.candidate_execution "
        "AND k.checkpoint = NEW.checkpoint AND k.retirement_kind IS NULL "
        "AND origin.remote_endpoint = target.remote_endpoint "
        "AND (k.creating_execution = NEW.execution_id OR "
        "(k.confirmed = 1 AND NEW.validation_execution IS NOT NULL)))) "
        "OR (NEW.validation_execution IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM report_publication p JOIN execution_source s "
        "ON s.execution_id = p.execution_id "
        "WHERE p.execution_id = NEW.validation_execution "
        "AND p.publication_kind = 'review' AND p.checkpoint = NEW.checkpoint "
        "AND p.code_base_head = NEW.effective_base "
        "AND s.candidate_execution IS NEW.candidate_execution "
        "AND s.checkpoint = NEW.checkpoint)) "
        "BEGIN SELECT RAISE(ABORT, 'execution source attribution differs'); END"
    ),
    "execution_source_no_update": (
        "CREATE TRIGGER execution_source_no_update BEFORE UPDATE ON execution_source "
        "BEGIN SELECT RAISE(ABORT, 'execution source is immutable'); END"
    ),
    "execution_source_no_delete": (
        "CREATE TRIGGER execution_source_no_delete BEFORE DELETE ON execution_source "
        "BEGIN SELECT RAISE(ABORT, 'execution source attribution is retained'); END"
    ),
}


@dataclass(frozen=True)
class Candidate:
    creating_execution: str
    checkpoint: str
    ref: str
    confirmed: bool = False
    retirement_kind: str | None = None
    retirement_control: str | None = None
    absent: bool = False


@dataclass(frozen=True)
class ExecutionSource:
    execution_id: str
    checkpoint: str
    effective_base: str
    candidate_execution: str | None = None
    product_ref: str | None = None
    product_tip: str | None = None
    validation_execution: str | None = None


@dataclass(frozen=True)
class CandidateUpdate:
    """One native effect boundary; not a replay document or workspace identity."""

    creating_execution: str
    boundary: str
    checkpoint: str | None = None
    ref: str | None = None
    retirement_kind: str | None = None
    retirement_control: str | None = None
