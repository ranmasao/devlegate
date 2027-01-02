# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Durable local operational state for the persistent runtime."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from devlegate.blackboard_store import (
    ENTRY_BYTES,
    ENTRY_COUNT,
    TICKET_BYTES,
    BlackboardError,
    Note,
    _validate,
)
from devlegate.blackboard_store import SCHEMA as BLACKBOARD_SCHEMA
from devlegate.candidate_identity import (
    CANDIDATE_SCHEMA,
    Candidate,
    CandidateUpdate,
    ExecutionSource,
)
from devlegate.checkpoint_formation import Formation
from devlegate.pin_identity import PIN_SCHEMA, PinError, PinFacts
from devlegate.transfer_scratch import SCHEMA as SCRATCH_SCHEMA
from devlegate.transfer_scratch import ScratchDisposition, TransferScratch
from devlegate.worker_attempt import (
    WORKER_ATTEMPT_SCHEMA,
    WorkerAttempt,
    WorkerAttemptError,
    WorkerAttemptState,
    WorkerInterruption,
    WorkerStall,
    admit_attempt,
    advance_attempt,
    identify_attempt,
    read_attempt,
    read_interruption,
    read_stall,
    record_interruption,
    record_stall,
)

if TYPE_CHECKING:
    from devlegate.workflow_projection import CommittedWorkflowGraph


@dataclass(frozen=True)
class PendingApplication:
    attempt: str
    source_execution: str
    checkpoint: str
    candidate: str
    execution_id: str


# These declarations are also the fresh-schema boundary. No conversion of an
# older operational database is permitted, including a partially created schema.
_ADMISSION_SCHEMA = {
    **SCRATCH_SCHEMA,
    **BLACKBOARD_SCHEMA,
    "blackboard_budget": (
        "CREATE TABLE blackboard_budget ("
        "execution_id TEXT PRIMARY KEY NOT NULL REFERENCES execution(execution_id))"
    ),
    "blackboard_budget_no_update": (
        "CREATE TRIGGER blackboard_budget_no_update BEFORE UPDATE ON blackboard_budget "
        "BEGIN SELECT RAISE(ABORT, 'blackboard reservation is immutable'); END"
    ),
    "blackboard_budget_no_delete": (
        "CREATE TRIGGER blackboard_budget_no_delete BEFORE DELETE ON blackboard_budget "
        "BEGIN SELECT RAISE(ABORT, 'blackboard reservation is retained'); END"
    ),
    "blackboard_budget_no_replace": (
        "CREATE TRIGGER blackboard_budget_no_replace BEFORE INSERT "
        "ON blackboard_budget "
        "WHEN EXISTS (SELECT 1 FROM blackboard_budget "
        "WHERE execution_id = NEW.execution_id) "
        "BEGIN SELECT RAISE(ABORT, 'blackboard reservation is immutable'); END"
    ),
    "checkpoint_formation": (
        "CREATE TABLE checkpoint_formation ("
        "execution_id TEXT PRIMARY KEY NOT NULL REFERENCES execution(execution_id), "
        "start TEXT NOT NULL CHECK (length(start) = 40), "
        "base TEXT NOT NULL CHECK (length(base) = 40), "
        "index_before TEXT NOT NULL CHECK (length(index_before) = 40), "
        "message TEXT NOT NULL, purpose TEXT NOT NULL "
        "CHECK (purpose IN ('review', 'force')), "
        "stage TEXT NOT NULL CHECK (stage IN "
        "('admitted', 'staged', 'commit-admitted', 'returned', 'completed', 'held')), "
        "source_tree TEXT, result_tree TEXT, after TEXT, "
        "returncode INTEGER, stderr TEXT, target TEXT, "
        "CHECK (returncode IS NULL OR typeof(returncode) = 'integer'), "
        "CHECK (target IS NULL OR target IN (start, base)), "
        "CHECK (source_tree IS NULL OR length(source_tree) = 40), "
        "CHECK (result_tree IS NULL OR length(result_tree) = 40), "
        "CHECK (after IS NULL OR length(after) = 40), "
        "CHECK (stage = 'admitted' OR "
        "(source_tree IS NOT NULL AND target IS NOT NULL)), "
        "CHECK (stage NOT IN ('admitted', 'staged', 'commit-admitted') OR "
        "(returncode IS NULL AND stderr IS NULL AND after IS NULL "
        "AND result_tree IS NULL)), "
        "CHECK (stage != 'commit-admitted' OR target = base), "
        "CHECK (stage != 'returned' OR (returncode IS NOT NULL "
        "AND stderr IS NOT NULL AND after IS NULL AND result_tree IS NULL)), "
        "CHECK (stage != 'held' OR (returncode IS NOT NULL AND stderr IS NOT NULL "
        "AND after IS NOT NULL AND result_tree IS NOT NULL)), "
        "CHECK (stage != 'completed' OR (after IS NOT NULL "
        "AND result_tree IS NOT NULL AND ((returncode IS NULL AND stderr IS NULL "
        "AND after = target AND result_tree = source_tree) OR "
        "(returncode IS NOT NULL AND returncode = 0 AND stderr IS NOT NULL "
        "AND target = base AND after != base)))))"
    ),
    "checkpoint_formation_identity": (
        "CREATE TRIGGER checkpoint_formation_identity BEFORE UPDATE "
        "ON checkpoint_formation "
        "WHEN NEW.execution_id != OLD.execution_id OR NEW.start != OLD.start "
        "OR NEW.base != OLD.base OR NEW.index_before != OLD.index_before "
        "OR NEW.message != OLD.message OR NEW.purpose != OLD.purpose "
        "OR OLD.stage IN ('completed', 'held') "
        "OR (OLD.stage = 'admitted' AND NEW.stage != 'staged') "
        "OR (OLD.stage = 'staged' "
        "AND NEW.stage NOT IN ('commit-admitted', 'completed')) "
        "OR (OLD.stage = 'commit-admitted' AND NEW.stage != 'returned') "
        "OR (OLD.stage = 'returned' AND NEW.stage NOT IN ('held', 'completed')) "
        "OR (OLD.stage = 'staged' AND NEW.stage = 'completed' "
        "AND NEW.returncode IS NOT NULL) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "JOIN resource_intent r USING (cycle_id) "
        "JOIN resource_custody w USING (generation) "
        "WHERE e.execution_id = NEW.execution_id "
        "AND c.latest_execution_id = e.execution_id "
        "AND c.closed = 0 AND w.role = 'current' AND e.admitted_base = NEW.base) "
        "OR (OLD.source_tree IS NOT NULL AND NEW.source_tree IS NOT OLD.source_tree) "
        "OR (OLD.target IS NOT NULL AND NEW.target IS NOT OLD.target) "
        "OR (OLD.returncode IS NOT NULL AND NEW.returncode IS NOT OLD.returncode) "
        "OR (OLD.stderr IS NOT NULL AND NEW.stderr IS NOT OLD.stderr) "
        "BEGIN SELECT RAISE(ABORT, 'aggregate formation identity is immutable'); END"
    ),
    "checkpoint_formation_admission": (
        "CREATE TRIGGER checkpoint_formation_admission BEFORE INSERT "
        "ON checkpoint_formation WHEN NEW.stage != 'admitted' "
        "OR NEW.source_tree IS NOT NULL OR NEW.after IS NOT NULL "
        "OR NEW.result_tree IS NOT NULL OR NEW.returncode IS NOT NULL "
        "OR NEW.stderr IS NOT NULL OR NEW.target IS NOT NULL "
        "OR EXISTS (SELECT 1 FROM checkpoint_formation "
        "WHERE execution_id = NEW.execution_id) "
        "OR NOT EXISTS (SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
        "JOIN worker_attempt w USING (execution_id) "
        "WHERE e.execution_id = NEW.execution_id AND e.admitted_base = NEW.base "
        "AND w.start = NEW.start AND w.state IN ('retired', 'fast-exit') "
        "AND w.attempt = (SELECT max(a.attempt) FROM worker_attempt a "
        "WHERE a.execution_id = e.execution_id) "
        "AND c.latest_execution_id = e.execution_id AND c.closed = 0) "
        "BEGIN SELECT RAISE(ABORT, 'formation requires admitted worker and base'); END"
    ),
    "checkpoint_formation_no_delete": (
        "CREATE TRIGGER checkpoint_formation_no_delete BEFORE DELETE "
        "ON checkpoint_formation "
        "BEGIN SELECT RAISE(ABORT, 'aggregate formation is retained'); END"
    ),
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
        "applicability TEXT NOT NULL CHECK (applicability IN "
        "('applicable', 'deferred', 'promoted', 'amended')), "
        "verified_through TEXT NOT NULL CHECK (length(verified_through) = 40), "
        "first_transition INTEGER GENERATED ALWAYS AS "
        "(CASE WHEN disposition = 'rework' THEN 0 END) VIRTUAL, "
        "FOREIGN KEY (execution_id, first_transition) "
        "REFERENCES review_transition(execution_id, position) "
        "DEFERRABLE INITIALLY DEFERRED, "
        "CHECK ((artifact_publication IS NULL) = (artifact_blob IS NULL)))"
    ),
    "review_disposition_subject": (
        "CREATE TRIGGER review_disposition_subject BEFORE INSERT ON review_disposition "
        "WHEN EXISTS (SELECT 1 FROM review_disposition d "
        "WHERE d.execution_id = NEW.execution_id) "
        "OR NOT EXISTS (SELECT 1 FROM report_publication p "
        "WHERE p.execution_id = NEW.execution_id AND p.publication_kind = 'review' "
        "AND p.reviewed_spec_blob = NEW.reviewed_spec_blob) "
        "BEGIN SELECT RAISE(ABORT, 'review disposition subject differs'); END"
    ),
    "review_observation": (
        "CREATE TABLE review_observation ("
        "execution_id TEXT PRIMARY KEY NOT NULL "
        "REFERENCES report_publication(execution_id), "
        "verified_through TEXT NOT NULL CHECK (length(verified_through) = 40), "
        "review_spec_blob TEXT NOT NULL CHECK (length(review_spec_blob) = 40))"
    ),
    "review_disposition_identity_immutable": (
        "CREATE TRIGGER review_disposition_identity_immutable BEFORE UPDATE ON "
        "review_disposition WHEN NEW.execution_id != OLD.execution_id "
        "OR NEW.disposition != OLD.disposition "
        "OR NEW.decision_commit != OLD.decision_commit "
        "OR NEW.reviewed_spec_blob != OLD.reviewed_spec_blob "
        "OR NEW.artifact_publication IS NOT OLD.artifact_publication "
        "OR NEW.artifact_blob IS NOT OLD.artifact_blob "
        "BEGIN SELECT RAISE(ABORT, "
        "'review disposition identity is immutable'); END"
    ),
    "review_disposition_no_delete": (
        "CREATE TRIGGER review_disposition_no_delete BEFORE DELETE ON "
        "review_disposition BEGIN SELECT RAISE(ABORT, "
        "'review disposition is retained'); END"
    ),
    "review_transition": (
        "CREATE TABLE review_transition ("
        "execution_id TEXT NOT NULL REFERENCES review_disposition(execution_id), "
        "position INTEGER NOT NULL CHECK "
        "(typeof(position) = 'integer' AND position >= 0), "
        "commit_id TEXT NOT NULL CHECK (length(commit_id) = 40 "
        "AND commit_id NOT GLOB '*[^0-9a-f]*'), "
        "PRIMARY KEY (execution_id, position), UNIQUE (execution_id, commit_id))"
    ),
    "review_transition_append": (
        # Reject retained commits before REPLACE can delete a conflicting row;
        # SQLite's implicit replacement deletes need not fire DELETE triggers.
        "CREATE TRIGGER review_transition_append BEFORE INSERT ON review_transition "
        "WHEN NEW.position != COALESCE((SELECT position + 1 FROM review_transition "
        "WHERE execution_id = NEW.execution_id ORDER BY position DESC LIMIT 1), 0) "
        "OR EXISTS (SELECT 1 FROM review_transition "
        "WHERE execution_id = NEW.execution_id AND commit_id = NEW.commit_id) "
        "OR NOT EXISTS "
        "(SELECT 1 FROM review_disposition d WHERE d.execution_id = NEW.execution_id "
        "AND d.disposition = 'rework' "
        "AND (NEW.position > 0 OR NEW.commit_id = d.decision_commit)) "
        "BEGIN SELECT RAISE(ABORT, "
        "'review transition must append to exact decision'); END"
    ),
    "review_transition_no_update": (
        "CREATE TRIGGER review_transition_no_update BEFORE UPDATE ON review_transition "
        "BEGIN SELECT RAISE(ABORT, 'review transition is immutable'); END"
    ),
    "review_transition_no_delete": (
        "CREATE TRIGGER review_transition_no_delete BEFORE DELETE ON review_transition "
        "BEGIN SELECT RAISE(ABORT, 'review transition is retained'); END"
    ),
    "delivery": (
        "CREATE TABLE delivery ("
        "execution_id TEXT PRIMARY KEY NOT NULL "
        "REFERENCES review_disposition(execution_id), "
        "cycle_id TEXT UNIQUE NOT NULL, "
        "accepted_control TEXT NOT NULL CHECK (length(accepted_control) = 40), "
        "product_expected_old TEXT CHECK (length(product_expected_old) = 40), "
        "product_settled_tip TEXT CHECK (length(product_settled_tip) = 40), "
        "control_parent TEXT CHECK (length(control_parent) = 40), "
        "done_commit TEXT CHECK (length(done_commit) = 40), "
        "completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)), "
        "FOREIGN KEY (cycle_id, execution_id) "
        "REFERENCES execution(cycle_id, execution_id), "
        "CHECK (control_parent IS NULL OR product_settled_tip IS NOT NULL), "
        "CHECK (done_commit IS NULL OR control_parent IS NOT NULL), "
        "CHECK (completed = 0 OR done_commit IS NOT NULL))"
    ),
    "one_pending_delivery": (
        "CREATE UNIQUE INDEX one_pending_delivery ON delivery(completed) "
        "WHERE completed = 0"
    ),
    "delivery_admission": (
        "CREATE TRIGGER delivery_admission BEFORE INSERT ON delivery WHEN "
        "EXISTS (SELECT 1 FROM delivery WHERE execution_id = NEW.execution_id "
        "OR cycle_id = NEW.cycle_id OR completed = 0) "
        "OR NEW.product_expected_old IS NOT NULL "
        "OR NEW.product_settled_tip IS NOT NULL OR NEW.control_parent IS NOT NULL "
        "OR NEW.done_commit IS NOT NULL OR NEW.completed != 0 OR NOT EXISTS ("
        "SELECT 1 FROM cycle c JOIN review_disposition d "
        "ON d.execution_id = c.latest_execution_id "
        "WHERE c.cycle_id = NEW.cycle_id AND c.closed = 0 "
        "AND c.latest_execution_id = NEW.execution_id AND d.disposition = 'accept' "
        "AND d.applicability IN ('applicable', 'amended') "
        "AND d.verified_through = NEW.accepted_control) "
        "BEGIN SELECT RAISE(ABORT, 'delivery requires exact current ACCEPT'); END"
    ),
    "delivery_monotonic": (
        "CREATE TRIGGER delivery_monotonic BEFORE UPDATE ON delivery WHEN "
        "NEW.execution_id != OLD.execution_id OR NEW.cycle_id != OLD.cycle_id "
        "OR NEW.accepted_control != OLD.accepted_control "
        "OR (OLD.product_expected_old IS NOT NULL "
        "AND NEW.product_expected_old IS NULL) "
        "OR (OLD.control_parent IS NOT NULL AND NEW.control_parent IS NULL) "
        "OR (OLD.completed = 1 AND NEW.completed != 1) "
        "OR (OLD.product_settled_tip IS NOT NULL AND "
        "(NEW.product_settled_tip IS NOT OLD.product_settled_tip "
        "OR NEW.product_expected_old IS NOT OLD.product_expected_old)) "
        "OR (OLD.done_commit IS NOT NULL AND "
        "(NEW.done_commit IS NOT OLD.done_commit "
        "OR NEW.control_parent IS NOT OLD.control_parent)) "
        "BEGIN SELECT RAISE(ABORT, 'delivery settlement is monotonic'); END"
    ),
    "delivery_no_delete": (
        "CREATE TRIGGER delivery_no_delete BEFORE DELETE ON delivery "
        "BEGIN SELECT RAISE(ABORT, 'delivery attribution is retained'); END"
    ),
    "delivery_close_cycle": (
        "CREATE TRIGGER delivery_close_cycle AFTER UPDATE OF completed ON delivery "
        "WHEN NEW.completed = 1 AND OLD.completed = 0 BEGIN "
        "SELECT CASE WHEN NOT EXISTS "
        "(SELECT 1 FROM cycle WHERE cycle_id = NEW.cycle_id "
        "AND latest_execution_id = NEW.execution_id AND closed = 0) "
        "THEN RAISE(ABORT, 'delivery cannot close another execution cycle') END; "
        "UPDATE cycle SET closed = 1 WHERE cycle_id = NEW.cycle_id; END"
    ),
    "pending_delivery_retains_cycle": (
        "CREATE TRIGGER pending_delivery_retains_cycle BEFORE UPDATE ON cycle "
        "WHEN EXISTS (SELECT 1 FROM delivery WHERE cycle_id = OLD.cycle_id "
        "AND completed = 0) AND (NEW.closed != OLD.closed "
        "OR NEW.latest_execution_id != OLD.latest_execution_id) "
        "BEGIN SELECT RAISE(ABORT, 'pending delivery retains exact cycle'); END"
    ),
}


@dataclass(frozen=True)
class DeliveryUpdate:
    """One exact owner-CAS delivery admission or effect boundary."""

    execution_id: str
    accepted_control: str | None = None
    product_expected_old: str | None = None
    product_settled_tip: str | None = None
    control_parent: str | None = None
    done_commit: str | None = None
    completed: bool = False


# A workspace is owned by a cycle, never by its latest execution. Execution
# permissions are already represented by execution.cycle_id and cycle.latest.
_RESOURCE_SCHEMA = {
    "transfer_aggregate": (
        "CREATE TABLE transfer_aggregate ("
        "attempt TEXT PRIMARY KEY NOT NULL REFERENCES workspace_installation(attempt), "
        "checkout TEXT NOT NULL, config_digest TEXT NOT NULL "
        "CHECK (length(config_digest) = 64), "
        "tree TEXT CHECK (length(tree) = 40), "
        "head TEXT NOT NULL CHECK (length(head) = 40), "
        "marker TEXT CHECK (length(marker) = 40))"
    ),
    "transfer_unmerged": (
        "CREATE TABLE transfer_unmerged ("
        "attempt TEXT NOT NULL REFERENCES transfer_aggregate(attempt), "
        "path TEXT NOT NULL, stage INTEGER NOT NULL CHECK (stage IN (1, 2, 3)), "
        "mode TEXT NOT NULL CHECK (length(mode) = 6), "
        "object_id TEXT NOT NULL CHECK (length(object_id) = 40), "
        "PRIMARY KEY (attempt, path, stage))"
    ),
    "transfer_resolution": (
        "CREATE TABLE transfer_resolution ("
        "attempt TEXT PRIMARY KEY NOT NULL REFERENCES transfer_aggregate(attempt), "
        "tree TEXT NOT NULL CHECK (length(tree) = 40), "
        "justification TEXT NOT NULL CHECK (length(justification) > 0), "
        "source_digest TEXT CHECK (length(source_digest) = 64))"
    ),
    "workspace_installation": (
        "CREATE TABLE workspace_installation ("
        "attempt TEXT PRIMARY KEY NOT NULL CHECK (length(attempt) = 64), "
        "generation TEXT NOT NULL REFERENCES resource_intent(generation), "
        "source_execution TEXT NOT NULL REFERENCES execution(execution_id), "
        "execution_id TEXT UNIQUE NOT NULL, "
        "target TEXT NOT NULL CHECK (length(target) = 40), "
        "control TEXT NOT NULL CHECK (length(control) = 40), "
        "spec_blob TEXT NOT NULL CHECK (length(spec_blob) = 40), "
        "origin TEXT NOT NULL, "
        "checkpoint TEXT NOT NULL CHECK (length(checkpoint) = 40), "
        "candidate TEXT CHECK (length(candidate) = 40), "
        "application_policy TEXT CHECK (length(application_policy) = 64), "
        "applied INTEGER NOT NULL DEFAULT 0 CHECK (applied IN (0, 1)), "
        "settled INTEGER NOT NULL DEFAULT 0 CHECK (settled IN (0, 1)), "
        "CHECK ((candidate IS NULL AND application_policy IS NULL) OR "
        "(candidate IS NOT NULL AND application_policy IS NOT NULL)), "
        "CHECK (applied = 0 OR candidate IS NOT NULL), "
        "CHECK (settled = 0 OR applied = 1))"
    ),
    "workspace_installation_no_delete": (
        "CREATE TRIGGER workspace_installation_no_delete BEFORE DELETE ON "
        "workspace_installation BEGIN SELECT RAISE(ABORT, "
        "'installation evidence is retained'); END"
    ),
    "workspace_dependency": (
        "CREATE TABLE workspace_dependency ("
        "attempt TEXT NOT NULL REFERENCES workspace_installation(attempt), "
        "path TEXT NOT NULL CHECK (length(path) > 0), "
        "source_commit TEXT NOT NULL CHECK (length(source_commit) = 40), "
        "target_object TEXT NOT NULL CHECK (length(target_object) = 40), "
        "application_policy TEXT NOT NULL CHECK (length(application_policy) = 64), "
        "effect TEXT NOT NULL CHECK (effect IN ('change', 'remove', 'add')), "
        "CHECK (effect != 'add' OR "
        "source_commit = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'), "
        "CHECK (effect = 'add' OR "
        "source_commit != '4b825dc642cb6eb9a060e54bf8d69288fbee4904'), "
        "CHECK (effect != 'remove' OR "
        "target_object = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'), "
        "CHECK (effect = 'remove' OR "
        "target_object != '4b825dc642cb6eb9a060e54bf8d69288fbee4904'), "
        "PRIMARY KEY (attempt, path))"
    ),
    "workspace_dependency_no_update": (
        "CREATE TRIGGER workspace_dependency_no_update BEFORE UPDATE ON "
        "workspace_dependency BEGIN SELECT RAISE(ABORT, "
        "'dependency evidence cannot be rewritten'); END"
    ),
    "workspace_dependency_no_delete": (
        "CREATE TRIGGER workspace_dependency_no_delete BEFORE DELETE ON "
        "workspace_dependency BEGIN SELECT RAISE(ABORT, "
        "'dependency evidence is retained'); END"
    ),
    "workspace_dependency_insert": (
        "CREATE TRIGGER workspace_dependency_insert BEFORE INSERT ON "
        "workspace_dependency WHEN NOT EXISTS (SELECT 1 FROM workspace_installation "
        "WHERE attempt = NEW.attempt AND candidate IS NOT NULL AND applied = 0) "
        "BEGIN SELECT RAISE(ABORT, 'dependency application is not admitted'); END"
    ),
    "workspace_installation_update": (
        "CREATE TRIGGER workspace_installation_update BEFORE UPDATE ON "
        "workspace_installation WHEN NEW.attempt != OLD.attempt "
        "OR NEW.generation != OLD.generation "
        "OR NEW.source_execution != OLD.source_execution "
        "OR NEW.execution_id != OLD.execution_id OR NEW.target != OLD.target "
        "OR NEW.control != OLD.control OR NEW.spec_blob != OLD.spec_blob "
        "OR NEW.origin != OLD.origin OR NEW.checkpoint != OLD.checkpoint "
        "OR (OLD.candidate IS NOT NULL AND NEW.candidate IS NOT OLD.candidate) "
        "OR (OLD.application_policy IS NOT NULL AND "
        "NEW.application_policy IS NOT OLD.application_policy) "
        "OR NEW.applied < OLD.applied OR NEW.settled < OLD.settled "
        "BEGIN SELECT RAISE(ABORT, 'installation evidence cannot be rewritten'); END"
    ),
    "resource_intent": (
        "CREATE TABLE resource_intent ("
        "generation TEXT PRIMARY KEY NOT NULL CHECK (length(generation) = 64 "
        "AND generation NOT GLOB '*[^0-9a-f]*'), "
        "execution_id TEXT UNIQUE NOT NULL REFERENCES execution(execution_id), "
        "cycle_id TEXT UNIQUE NOT NULL REFERENCES cycle(cycle_id), "
        "ticket_id TEXT NOT NULL CHECK (length(ticket_id) > 0), "
        "effective_base TEXT NOT NULL CHECK (length(effective_base) = 40 "
        "AND effective_base NOT GLOB '*[^0-9a-f]*'), "
        "common_dir TEXT NOT NULL CHECK (substr(common_dir, 1, 1) = '/'), "
        "worktree_path TEXT NOT NULL CHECK (substr(worktree_path, 1, 1) = '/'), "
        "local_ref TEXT NOT NULL CHECK (local_ref LIKE 'refs/heads/%'), "
        "remote_name TEXT NOT NULL CHECK (length(remote_name) > 0), "
        "remote_endpoint TEXT NOT NULL CHECK (length(remote_endpoint) > 0), "
        "prior_local TEXT CHECK (length(prior_local) = 40 "
        "AND prior_local NOT GLOB '*[^0-9a-f]*'), "
        "prior_path_exists INTEGER NOT NULL CHECK (prior_path_exists IN (0, 1)), "
        "registration_path TEXT, registration_head TEXT, registration_branch TEXT, "
        "registration_bare TEXT CHECK "
        "(registration_bare IS NULL OR registration_bare = ''), "
        "registration_detached TEXT CHECK "
        "(registration_detached IS NULL OR registration_detached = ''), "
        "registration_locked TEXT, registration_prunable TEXT, "
        "FOREIGN KEY (cycle_id, execution_id) "
        "REFERENCES execution(cycle_id, execution_id), "
        "CHECK (cycle_id = execution_id), "
        "CHECK (worktree_path LIKE '%/' || ticket_id || '/' || generation), "
        "CHECK (local_ref = 'refs/heads/devlegate/work/' "
        "|| ticket_id || '/' || generation), "
        "CHECK ((registration_path IS NULL AND registration_head IS NULL "
        "AND registration_branch IS NULL AND registration_bare IS NULL "
        "AND registration_detached IS NULL AND registration_locked IS NULL "
        "AND registration_prunable IS NULL) OR "
        "(registration_path IS NOT NULL AND length(registration_path) > 0 "
        "AND registration_head IS NOT NULL AND length(registration_head) > 0 "
        "AND (registration_branch IS NOT NULL OR registration_bare IS NOT NULL "
        "OR registration_detached IS NOT NULL) "
        "AND (registration_branch IS NULL OR registration_detached IS NULL))))"
    ),
    "resource_intent_ticket": (
        "CREATE INDEX resource_intent_ticket ON resource_intent(ticket_id, generation)"
    ),
    "resource_intent_no_update": (
        "CREATE TRIGGER resource_intent_no_update BEFORE UPDATE ON resource_intent "
        "BEGIN SELECT RAISE(ABORT, 'resource authorization is immutable'); END"
    ),
    "resource_intent_no_delete": (
        "CREATE TRIGGER resource_intent_no_delete BEFORE DELETE ON resource_intent "
        "BEGIN SELECT RAISE(ABORT, 'resource authorization is retained'); END"
    ),
    "resource_intent_cycle": (
        "CREATE TRIGGER resource_intent_cycle BEFORE INSERT ON resource_intent "
        "WHEN NOT EXISTS (SELECT 1 FROM cycle c JOIN execution e USING (cycle_id) "
        "WHERE c.cycle_id = NEW.cycle_id AND c.ticket_id = NEW.ticket_id "
        "AND c.closed = 0 AND e.execution_id = NEW.execution_id "
        "AND e.admitted_base = NEW.effective_base) "
        "BEGIN SELECT RAISE(ABORT, 'workspace cycle admission differs'); END"
    ),
    "resource_slot_path": (
        "CREATE UNIQUE INDEX resource_slot_path ON resource_intent(worktree_path)"
    ),
    "resource_slot_ref": (
        "CREATE UNIQUE INDEX resource_slot_ref "
        "ON resource_intent(common_dir, local_ref)"
    ),
    "resource_custody": (
        "CREATE TABLE resource_custody ("
        "generation TEXT PRIMARY KEY NOT NULL REFERENCES resource_intent(generation), "
        "role TEXT NOT NULL CHECK (role IN "
        "('preparing', 'current', 'retiring', 'released')), "
        "installed_head TEXT CHECK (length(installed_head) = 40 "
        "AND installed_head NOT GLOB '*[^0-9a-f]*'), "
        "CHECK (role != 'current' OR installed_head IS NOT NULL))"
    ),
    "resource_custody_insert": (
        "CREATE TRIGGER resource_custody_insert BEFORE INSERT ON resource_custody "
        "WHEN NEW.role != 'preparing' OR "
        "NEW.installed_head IS NOT NULL OR EXISTS ("
        "SELECT 1 FROM resource_intent n JOIN resource_intent r ON "
        "(r.worktree_path = n.worktree_path OR "
        "(r.common_dir = n.common_dir AND r.local_ref = n.local_ref)) "
        "JOIN resource_custody c ON c.generation = r.generation "
        "WHERE n.generation = NEW.generation AND c.role != 'released') "
        "BEGIN SELECT RAISE(ABORT, 'resource slot custody conflict'); END"
    ),
    "resource_custody_update": (
        "CREATE TRIGGER resource_custody_update BEFORE UPDATE ON resource_custody "
        "WHEN NEW.generation != OLD.generation OR OLD.role = 'released' OR "
        "(OLD.installed_head IS NOT NULL AND "
        "NEW.installed_head IS NOT OLD.installed_head) OR "
        "NOT ((OLD.role = 'preparing' AND NEW.role = 'current') OR "
        "(OLD.role = 'current' AND NEW.role = 'retiring') OR "
        "(OLD.role = 'retiring' AND NEW.role = 'released')) OR "
        "(NEW.role = 'current' AND EXISTS ("
        "SELECT 1 FROM resource_intent n JOIN resource_intent r ON "
        "(r.worktree_path = n.worktree_path OR "
        "(r.common_dir = n.common_dir AND r.local_ref = n.local_ref)) "
        "JOIN resource_custody c ON c.generation = r.generation "
        "WHERE n.generation = NEW.generation AND r.generation != NEW.generation "
        "AND c.role IN ('preparing', 'current', 'retiring'))) "
        "BEGIN SELECT RAISE(ABORT, 'invalid resource custody transition'); END"
    ),
    "resource_custody_no_delete": (
        "CREATE TRIGGER resource_custody_no_delete BEFORE DELETE ON resource_custody "
        "BEGIN SELECT RAISE(ABORT, 'resource custody effects are retained'); END"
    ),
    "resource_custody_live": (
        "CREATE INDEX resource_custody_live ON resource_custody(generation) "
        "WHERE role != 'released'"
    ),
}

for _table in ("transfer_aggregate", "transfer_unmerged", "transfer_resolution"):
    for _action in ("UPDATE", "DELETE"):
        _name = f"{_table}_no_{_action.lower()}"
        _RESOURCE_SCHEMA[_name] = (
            f"CREATE TRIGGER {_name} BEFORE {_action} ON {_table} "
            "BEGIN SELECT RAISE(ABORT, 'aggregate transfer evidence is immutable'); END"
        )

_REGISTRATION_FIELDS = (
    "path", "head", "branch", "bare", "detached", "locked", "prunable",
)


class RuntimeStoreError(Exception):
    """The local runtime state could not be accessed."""


class ClosedCycleError(RuntimeStoreError):
    """The exact current cycle refused reactivation before commit."""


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
class ReservedResourceAssignment:
    """Original assignment preconditions for a not-yet-admitted transfer target.

    These are reservation facts, not an execution admission. Ordinary resources
    obtain these coordinates from their actual execution row instead.
    """

    control: str
    spec_blob: str
    base: str


@dataclass(frozen=True)
class ResourceAuthorization:
    """Immutable resource-specific authorization, separate from effect receipts."""

    generation: str
    execution_id: str
    ticket_id: str
    effective_base: str
    common_dir: str
    worktree_path: str
    local_ref: str
    remote_name: str
    remote_endpoint: str
    prior_local: str | None
    prior_path_exists: bool
    # Transient projection of the finite Git parser record. Empty flag values
    # remain distinct from absent (SQL NULL) fields; no document is persisted.
    prior_registration: tuple[tuple[str, str], ...] | None = None
    transfer_origin: str | None = None
    reservation: ReservedResourceAssignment | None = None
    installation_attempt: str | None = None
    source_execution: str | None = None
    source_checkpoint: str | None = None

    def __post_init__(self) -> None:
        registration = self.prior_registration
        if registration is not None:
            fields = dict(registration)
            if (type(registration) is not tuple
                    or len(fields) != len(registration)
                    or not {"path", "head"} <= fields.keys()
                    or not {"branch", "bare", "detached"} & fields.keys()
                    or fields.keys() - {
                        "path", "head", "branch", "bare", "detached", "locked",
                        "prunable",
                    }
                    or any(not isinstance(value, str)
                           for value in fields.values())):
                raise RuntimeStoreError("invalid resource registration observation")
            object.__setattr__(
                self, "prior_registration", tuple(sorted(fields.items())),
            )

    def columns(self) -> tuple[object, ...]:
        reservation = self.reservation
        registration = dict(self.prior_registration or ())
        return (
            self.generation, self.execution_id, self.ticket_id, self.effective_base,
            self.common_dir, self.worktree_path, self.local_ref, self.remote_name,
            self.remote_endpoint, self.prior_local, int(self.prior_path_exists),
            *(registration.get(field) for field in _REGISTRATION_FIELDS),
            self.transfer_origin,
            reservation.control if reservation else None,
            reservation.spec_blob if reservation else None,
            reservation.base if reservation else None,
        )


@dataclass(frozen=True)
class ResourceSubject:
    """One indexed authorization and its separately attributable actual admission."""

    authorization: ResourceAuthorization
    admission: ExecutionAdmission | None
    cycle_id: str | None = None


@dataclass(frozen=True)
class OperationalObservation:
    """One coherent local read, without projecting an old assignment dictionary."""

    state: dict[str, object]
    revision: str
    admission: ExecutionAdmission | None
    cycle_closed: bool | None
    ticket_admissions: tuple[ExecutionAdmission, ...] = ()


@dataclass(frozen=True)
class PublishedStatusObservation:
    """Store facts from one read snapshot, independent of owner progress.

    The control head and freshness attribute only the workflow graph, not the
    separately committed coordinator or delivery facts. This is observation,
    never scheduling or mutation authority.
    """

    control_head: str | None = None
    freshness: str = "initializing"
    graph: CommittedWorkflowGraph | None = None
    integration_ticket: str | None = None
    reconciliation: dict[str, object] | None = None


class RuntimeStore(Protocol):
    """The narrow persistence boundary used by runtime orchestration."""

    @property
    def path(self) -> Path: ...

    def probe(self) -> None: ...

    def load(self) -> object: ...

    def observe(self) -> tuple[object, str]: ...

    def observe_request_receipt(self, request_id: str) -> dict[str, object]: ...

    def observe_operation(self) -> OperationalObservation: ...

    def observe_published_status(
        self, repo: Path, paths: Mapping[str, str],
    ) -> PublishedStatusObservation: ...

    def execution(self, execution_id: str) -> ExecutionAdmission: ...

    def find_execution(self, execution_id: str) -> ExecutionAdmission | None: ...

    def open_cycle(self, ticket_id: str) -> ExecutionAdmission | None: ...

    def publication(self, execution_id: str) -> ReportPublication | None: ...

    def live_publications(
        self, ticket_id: str, *, newest_only: bool = False,
    ) -> tuple[ReportPublication, ...]: ...

    def disposition(self, execution_id: str) -> ReviewDisposition | None: ...

    def advance_delivery(
        self, state: dict[str, object], update: DeliveryUpdate, *,
        expected_revision: str,
    ) -> dict[str, object]: ...

    def review_observation(self, execution_id: str) -> tuple[str, str] | None: ...

    def live_review_subjects(
        self,
    ) -> tuple[tuple[str, ReportPublication, ReviewDisposition | None], ...]: ...

    def replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        review_observation: tuple[str, str, str] | None = None,
    ) -> None: ...

    def admit(
        self, state: dict[str, object], admission: AdmissionRequest, *,
        expected_revision: str,
        dispositions: tuple[ReviewDisposition, ...] = (),
        resource: ResourceAuthorization | None = None,
    ) -> None: ...

    def reserve_resource(
        self, state: dict[str, object], resource: ResourceAuthorization, *,
        expected_revision: str,
    ) -> None: ...

    def resource_for_generation(self, generation: str) -> ResourceSubject: ...

    def resource_for_execution(self, execution_id: str) -> ResourceSubject: ...

    def resources_for_ticket(
        self, ticket_id: str, *, after: str = "", limit: int = 100,
    ) -> tuple[ResourceSubject, ...]: ...

    def settle(
        self, state: dict[str, object], execution_ids: tuple[str, ...], *,
        expected_revision: str,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        release_resources: tuple[str, ...] = (),
        cancel_resources: tuple[str, ...] = (),
        cycle_discard: tuple[str, str, str] | None = None,
    ) -> None: ...


@dataclass
class _OwnerConnection:
    connection: sqlite3.Connection | None = None
    identity: tuple[int, int] | None = None
    borrowed: bool = False
    read_only: bool = False
    failed: bool = False
    handle_read_only: bool = False
    owner_state: object = None
    owner_revision: str | None = None


class SQLiteRuntimeStore:
    """Owner transactions for operational state and immutable admission facts.

    Admission is separate from ID reservation, resource intents and workflow
    observations. Only ``admit`` creates execution facts; ``replace`` cannot
    infer them from the remaining state payload.
    """

    schema_version = 24

    def __init__(self, state_dir: Path, state_key: str) -> None:
        self.state_dir = state_dir
        self._path = state_dir / f"{state_key}.sqlite3"
        self._state_key = state_key
        self._owner_local = threading.local()

    @contextmanager
    def owner_session(self):
        """Retain a validated handle for one serialized owner operation.

        This is connection lifetime only. Helpers still own their transactions;
        external readers and other threads always open independent handles.
        """
        if getattr(self._owner_local, "session", None) is not None:
            yield
            return
        self._owner_local.session = _OwnerConnection()
        try:
            yield
        finally:
            try:
                self.release_owner_connection()
            finally:
                self._owner_local.session = None

    def release_owner_connection(self) -> None:
        """End a bounded pass before worker supervision or an owner wait."""
        session = getattr(self._owner_local, "session", None)
        if session is not None:
            session.owner_state = None
            session.owner_revision = None
        if session is not None and (connection := session.connection) is not None:
            session.connection = None
            try:
                if connection.in_transaction:
                    connection.rollback()
                    raise RuntimeStoreError("owner session leaked a transaction")
            finally:
                connection.close()

    def owner_revision(self, state: dict[str, object]) -> str:
        """Bind a write to this pass's exact authoritative owner observation.

        Keep only a reference to the owner's existing state, never a second row
        projection. A serialized cross-thread save replaces that object; reconcile
        it exactly on this thread before acquiring another revision. Ordinary
        diagnostic reads deliberately cannot advance this binding.
        """
        session = getattr(self._owner_local, "session", None)
        if (session is not None and session.owner_state is state
                and session.owner_revision is not None):
            return session.owner_revision
        observation = self._read(owner_state=state)
        revision = observation.revision
        if session is not None:
            session.owner_state = state
            session.owner_revision = revision
        return revision

    @contextmanager
    def suspend_owner_session(self):
        """Keep worker lifetime and its callbacks outside the retained pass."""
        session = getattr(self._owner_local, "session", None)
        self.release_owner_connection()
        self._owner_local.session = None
        try:
            yield
        finally:
            self._owner_local.session = session

    def _acquire(self, *, read_only: bool) -> sqlite3.Connection:
        session = getattr(self._owner_local, "session", None)
        if session is None:
            return self._connect(read_only=read_only)
        if session.failed or session.borrowed:
            raise RuntimeStoreError("owner connection is not transaction-free")
        connection = session.connection
        if connection is not None and session.handle_read_only and not read_only:
            # Only a writer may reopen with write authority. Read-first admission
            # never creates or initializes a database, even inside an owner pass.
            self.release_owner_connection()
            connection = None
        if connection is None:
            before = self.path.stat() if self.path.exists() else None
            if session.identity is not None and (before is None or (
                before.st_dev, before.st_ino
            ) != session.identity):
                session.failed = True
                raise RuntimeStoreError("owner runtime database was replaced")
            try:
                connection = self._connect(read_only=read_only)
                if read_only:
                    self._validate_schema(connection)
                else:
                    self._initialize_schema(connection)
                metadata = self.path.stat()
                if before is not None and (before.st_dev, before.st_ino) != (
                    metadata.st_dev, metadata.st_ino
                ):
                    raise RuntimeStoreError(
                        "owner runtime database changed during admission",
                    )
                session.identity = (metadata.st_dev, metadata.st_ino)
            except BaseException:
                session.failed = True
                if connection is not None:
                    connection.close()
                raise
            session.connection = connection
            session.handle_read_only = read_only
        try:
            metadata = self.path.stat()
            if (metadata.st_dev, metadata.st_ino) != session.identity:
                raise RuntimeStoreError("owner runtime database was replaced")
            if connection.in_transaction:
                raise RuntimeStoreError(
                    "owner connection has an unfinished transaction",
                )
        except BaseException:
            session.failed = True
            raise
        # A borrowed read is still enforced read-only and cannot join a writer
        # transaction. Its explicit snapshot is rolled back at method exit.
        connection.execute(f"PRAGMA query_only = {int(read_only)}")
        session.borrowed = True
        session.read_only = read_only
        return connection

    def _release(
        self, connection: sqlite3.Connection, *, exceptional: bool = False,
    ) -> None:
        session = getattr(self._owner_local, "session", None)
        if session is None or connection is not session.connection:
            connection.close()
            return
        try:
            if connection.in_transaction:
                connection.rollback()
                if not session.read_only and not exceptional:
                    session.failed = True
                    raise RuntimeStoreError("owner helper leaked a transaction")
        finally:
            session.borrowed = False
            connection.execute("PRAGMA query_only = OFF")

    @contextmanager
    def _connection(self, *, read_only: bool):
        """Own this borrow's outcome, independently of any ambient exception."""
        connection = self._acquire(read_only=read_only)
        try:
            yield connection
        except BaseException:
            self._release(connection, exceptional=True)
            raise
        else:
            self._release(connection)

    def _validate_connection(self, connection: sqlite3.Connection) -> None:
        session = getattr(self._owner_local, "session", None)
        if session is None or connection is not session.connection:
            self._validate_schema(connection)

    def _initialize_connection(self, connection: sqlite3.Connection) -> None:
        session = getattr(self._owner_local, "session", None)
        if session is None or connection is not session.connection:
            self._initialize_schema(connection)

    @property
    def path(self) -> Path:
        return self._path

    def observe_request_receipt(self, request_id: str) -> dict[str, object]:
        """Project only selected committed evidence; absence confers no permission.

        The retained coordinator document remains its existing representation.
        This read neither initializes it nor exposes its opaque receipt inventory.
        """
        unknown = {"certainty": "unknown", "reason": "receipt unavailable"}
        connection = None
        try:
            connection = self._connect(read_only=True)
            connection.execute("PRAGMA busy_timeout = 100")
            self._validate_schema(connection)
            row = connection.execute(
                "SELECT payload, revision FROM runtime_state WHERE id = 1",
            ).fetchone()
            if row is None:
                return {**unknown, "reason": "no committed state observed"}
            state = json.loads(row[0])
            receipts = state.get("mutable_receipts", {})
            if not isinstance(receipts, dict):
                return {**unknown, "reason": "receipt evidence is malformed"}
            receipt = receipts.get(request_id)
            if receipt is None:
                return {**unknown, "reason": (
                    "no matching committed receipt; effects remain unknown"
                )}
            if (not isinstance(receipt, dict) or receipt.get("accepted") is not True
                    or any(not isinstance(receipt.get(key), str)
                           or not receipt[key] or len(receipt[key]) > 256
                           for key in ("method", "fingerprint", "ticket_id"))
                    or ("execution_id" in receipt and (
                        not isinstance(receipt["execution_id"], str)
                        or not receipt["execution_id"]
                        or len(receipt["execution_id"]) > 256))):
                return {**unknown, "reason": "matching receipt is malformed"}
            if (receipt["method"] not in {
                "retry", "drop", "abandonment-recover", "reconcile-control",
                "reconcile-resolve", "reconcile-authorize-product",
                "cleanup-workspaces", "recover", "clean-apply",
            } or len(receipt["fingerprint"]) != 64
                    or any(char not in "0123456789abcdef"
                           for char in receipt["fingerprint"])
                    or any(not value.isascii() or not all(
                        char.isalnum() or char in "_-." for char in value
                    ) for key in ("ticket_id", "execution_id")
                        if isinstance(value := receipt.get(key), str))):
                return {**unknown, "reason": "matching receipt is malformed"}
            return {
                "certainty": "committed_admission",
                "reason": ("exact matching admission receipt; "
                           "dispatch and completion not proved"),
                "revision": str(row[1]),
                **{key: receipt[key] for key in ("method", "ticket_id", "execution_id")
                   if key in receipt},
            }
        except (OSError, sqlite3.Error, RuntimeStoreError, ValueError, TypeError,
                AttributeError):
            return unknown
        finally:
            if connection is not None:
                connection.close()

    def _connect(self, *, read_only: bool, timeout: float = 5) -> sqlite3.Connection:
        connection = None
        try:
            if read_only:
                connection = sqlite3.connect(
                    f"file:{self._path}?mode=ro", uri=True, timeout=timeout
                )
            else:
                self.state_dir.mkdir(parents=True, exist_ok=True)
                connection = sqlite3.connect(self._path, timeout=timeout)
                os.chmod(self._path, 0o600)
            connection.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
            connection.execute("PRAGMA foreign_keys = ON")
            if not read_only:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA synchronous = FULL")
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(f"{self._path}{suffix}")
                    if sidecar.exists():
                        os.chmod(sidecar, 0o600)
            return connection
        except sqlite3.Error as error:
            if connection is not None:
                connection.close()
            raise RuntimeStoreError(
                f"cannot open runtime database {self._path}: {error}"
            ) from error
        except BaseException:
            if connection is not None:
                connection.close()
            raise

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
        declarations = (
            _ADMISSION_SCHEMA | _RESOURCE_SCHEMA | CANDIDATE_SCHEMA
            | WORKER_ATTEMPT_SCHEMA | PIN_SCHEMA
        )
        observed = dict(connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE name IN ("
            + ", ".join("?" for _ in declarations) + ")", tuple(declarations),
        ))
        if observed != declarations:
            raise RuntimeStoreError("runtime database admission schema is incomplete")

    @staticmethod
    def _initialize_schema(connection: sqlite3.Connection) -> None:
        # Initialization owns its transaction, independently of the caller's
        # subsequent state/authority transaction. Never commit caller work.
        if connection.in_transaction:
            raise RuntimeStoreError(
                "runtime schema initialization requires no transaction"
            )
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, SQLiteRuntimeStore.schema_version):
            raise RuntimeStoreError(
                f"unsupported runtime database schema version: {version}"
            )
        if version == SQLiteRuntimeStore.schema_version:
            SQLiteRuntimeStore._validate_schema(connection)
            return
        connection.execute("BEGIN IMMEDIATE")
        try:
            # Another creator may have completed while BEGIN waited for its lock.
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == SQLiteRuntimeStore.schema_version:
                SQLiteRuntimeStore._validate_schema(connection)
                connection.commit()
                return
            if version != 0:
                raise RuntimeStoreError(
                    f"unsupported runtime database schema version: {version}"
                )
            if connection.execute(
                "SELECT name FROM sqlite_master"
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
            for declaration in (
                _ADMISSION_SCHEMA | _RESOURCE_SCHEMA | CANDIDATE_SCHEMA
                | WORKER_ATTEMPT_SCHEMA | PIN_SCHEMA
            ).values():
                connection.execute(declaration)
            connection.execute(
                f"PRAGMA user_version = {SQLiteRuntimeStore.schema_version}"
            )
            SQLiteRuntimeStore._validate_schema(connection)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise

    def probe(self) -> None:
        connection = None
        try:
            connection = self._connect(read_only=False)
            self._initialize_schema(connection)
        except (OSError, sqlite3.Error, RuntimeStoreError) as error:
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot initialize runtime database {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                connection.close()

    def _read(
        self, *, ticket_id: str | None = None, after: tuple[str, ...] = (),
        owner_state: dict[str, object] | None = None,
    ) -> OperationalObservation:
        if not self._path.exists():
            session = getattr(self._owner_local, "session", None)
            if session is not None and session.identity is not None:
                session.failed = True
                raise RuntimeStoreError("owner runtime database disappeared")
            if owner_state is not None and owner_state != {"phase": "idle"}:
                raise RuntimeStoreError("runtime state changed before owner write")
            return OperationalObservation({"phase": "idle"}, "missing", None, None)
        connection = None
        try:
            connection = self._acquire(read_only=True)
            self._validate_connection(connection)
            connection.execute("BEGIN")
            row = connection.execute(
                "SELECT payload, revision FROM runtime_state WHERE id = 1"
            ).fetchone()
            if row is None:
                if owner_state is not None and owner_state != {"phase": "idle"}:
                    raise RuntimeStoreError("runtime state changed before owner write")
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
            if "delivery" in state or "accepted_integration" in state:
                raise RuntimeStoreError(
                    "runtime payload contains obsolete delivery authority"
                )
            pending = self.pending_delivery(connection)
            if pending is not None:
                state["delivery"] = pending
            # Native worker facts project stage/identity without rewriting the
            # coordinator. The owner may hold either its exact last committed
            # coordinator or the exact current projection loaded on admission.
            owner_matches = (
                owner_state is not None
                and self._coordinator_state(owner_state) | {"worker_identity": None}
                == state | {"worker_identity": None}
            )
            execution_id = state.get("execution_id")
            if state.get("worker_identity") is not None:
                raise RuntimeStoreError(
                    "runtime payload contains duplicate worker authority",
                )
            worker = (read_attempt(connection, execution_id)
                      if isinstance(execution_id, str)
                      and state.get("phase") in {"agent_pending", "agent_running"}
                      else None)
            if (state.get("phase") == "agent_pending" and worker is not None
                    and worker.state == WorkerAttemptState.ADMITTED):
                raise RuntimeStoreError(
                    "pending execution has admitted worker authority",
                )
            if worker is not None:
                state["worker_identity"] = None
            if (worker is not None and state.get("phase") == "agent_running"
                    and read_stall(connection, execution_id, worker.attempt)
                    is not None):
                state["execution_interruption_kind"] = "worker_stalled"
            if (state.get("phase") == "agent_running" and state.get("execution_stage")
                    in {"worker-launch", "worker-running"} and worker is not None):
                # This transient scheduler/status projection is read in the same
                # snapshot as the owner aggregate. It is never stored again.
                state["execution_start_head"] = worker.start
                if worker.state in {WorkerAttemptState.IDENTIFIED,
                                    WorkerAttemptState.RETIRED}:
                    state["execution_stage"] = "worker-running"
                    state["worker_identity"] = worker.identity
                elif worker.state == WorkerAttemptState.FAST_EXIT:
                    state["execution_stage"] = "post-worker"
                elif worker.state in {WorkerAttemptState.CLOSED,
                                      WorkerAttemptState.LAUNCH_FAILED}:
                    state.update(
                        phase="agent_pending", execution_stage=None,
                        execution_start_head=worker.start,
                        pending_execution_report=None,
                    )
            if (worker is not None and worker.settled
                    and state.get("phase") == "agent_running"
                    and state.get("execution_stage") in {
                        "worker-launch", "worker-running", "post-worker",
                    }
                    and state.get("execution_interruption_kind") is None
                    and read_interruption(connection, execution_id, worker.attempt)
                    is not None):
                state.update(phase="agent_pending", execution_stage=None,
                             execution_start_head=worker.start, worker_identity=None,
                             pending_execution_report=None)
            admission = closed = None
            if execution_id is not None:
                admission = self._admission(connection, execution_id)
                if admission is not None:
                    closed = bool(connection.execute(
                        "SELECT closed FROM cycle WHERE cycle_id = ?",
                        (admission.cycle_id,),
                    ).fetchone()[0])
            if owner_state is not None and not owner_matches and state != owner_state:
                raise RuntimeStoreError("runtime state changed before owner write")
            return OperationalObservation(
                state, f"sqlite:{revision}", admission, closed,
                () if ticket_id is None else self._ticket_log_admissions(
                    connection, ticket_id, after,
                ),
            )
        except RuntimeStoreError:
            raise
        except (OSError, sqlite3.Error) as error:
            raise RuntimeStoreError(
                f"cannot read runtime database {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                self._release(connection)

    def load(self) -> object:
        return self._read().state

    def observe(self) -> tuple[object, str]:
        result = self._read()
        return result.state, result.revision

    def observe_operation(self) -> OperationalObservation:
        return self._read()

    def observe_telemetry_context(self, executions, *, scope, identity=None):
        """One bounded advisory snapshot, independent of the telemetry sample.

        Only exact admissions/publication presence and the active binding are
        projected. No coordinator inventory, report or mutation lock is loaded.
        """
        import time

        from devlegate.change_explorer import (
            ObservationExpired,
            observation_budget,
            observation_timeout,
        )

        if len(executions) > 71:
            raise ValueError("telemetry context bound exceeded")
        context = {"state": "missing", "active_execution": None, "executions": []}
        if not self._path.exists():
            return context
        budget = observation_budget.get()
        try:
            timeout = observation_timeout()
        except ObservationExpired as error:
            raise RuntimeStoreError(
                "runtime telemetry context observation cancelled or expired"
            ) from error
        if timeout <= 0 or (budget is not None and budget[1]()):
            raise RuntimeStoreError(
                "runtime telemetry context observation cancelled or expired"
            )
        deadline = time.monotonic() + timeout

        def expired():
            return time.monotonic() >= deadline or (budget is not None and budget[1]())

        connection = self._connect(read_only=True, timeout=0)
        try:
            connection.set_progress_handler(expired, 1000)
            connection.execute("BEGIN")
            self._validate_schema(connection)
            active = connection.execute(
                "SELECT e.execution_id, c.ticket_id FROM runtime_state r "
                "JOIN execution e ON e.execution_id=json_extract(r.payload, "
                "'$.execution_id') JOIN cycle c USING (cycle_id) WHERE r.id=1 "
                "AND json_extract(r.payload, '$.phase') IN "
                "('agent_pending', 'agent_running')",
            ).fetchone()
            if active:
                for item in active:
                    if not isinstance(item, str):
                        raise ValueError("malformed active telemetry context")
                    item.encode("utf-8")
            context["state"] = "observed"
            if active and (scope == "service" or identity == active[
                    1 if scope == "ticket" else 0]):
                context["active_execution"] = active[0]
            if executions:
                rows = connection.execute(
                    "WITH selected(execution_id) AS (VALUES "
                    + ", ".join("(?)" for _ in executions) + ") "
                    "SELECT s.execution_id, c.ticket_id, e.cycle_id, "
                    "e.predecessor_id, p.execution_id FROM selected s "
                    "LEFT JOIN execution e USING (execution_id) "
                    "LEFT JOIN cycle c USING (cycle_id) "
                    "LEFT JOIN report_publication p ON p.execution_id=e.execution_id",
                    tuple(executions),
                )
                for execution, ticket, cycle, predecessor, publication in rows:
                    for item in (execution, ticket, cycle, predecessor, publication):
                        if item is not None:
                            if not isinstance(item, str):
                                raise ValueError("malformed runtime telemetry context")
                            item.encode("utf-8")
                    context["executions"].append({
                        "execution": execution, "ticket": ticket, "cycle": cycle,
                        "predecessor": predecessor,
                        "active": execution == context["active_execution"],
                        "admission": "observed" if cycle else "missing",
                        "local_report_publication": "observed" if publication
                        else "missing",
                    })
            if expired():
                raise RuntimeStoreError(
                    "runtime telemetry context cancelled or expired"
                )
            return context
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"runtime telemetry context unavailable: {error}"
            ) from error
        finally:
            connection.close()

    def observe_published_status(
        self, repo: Path, paths: Mapping[str, str],
    ) -> PublishedStatusObservation:
        """Read hosted status facts without initialization, writes or Git work."""
        from devlegate import workflow_index

        if not self._path.exists():
            return PublishedStatusObservation()
        connection = self._connect(read_only=True)
        try:
            connection.execute("BEGIN")
            # The file can be visible before the owner's first atomic schema
            # transaction commits. Absence of tables is still initialization.
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('runtime_state', 'workflow_observation')"
            )}
            row = (connection.execute(
                "SELECT payload FROM runtime_state WHERE id = 1"
            ).fetchone() if "runtime_state" in tables else None)
            reconciliation = integration = None
            if row is not None:
                state = json.loads(row[0])
                if isinstance(state.get("reconciliation"), dict):
                    reconciliation = state["reconciliation"]
                intent = self.pending_delivery(connection)
                if isinstance(intent, dict):
                    integration = intent.get("ticket_id")
            head, freshness, graph = None, "initializing", None
            if "workflow_observation" in tables:
                head, freshness, graph = workflow_index.observed_graph(
                    connection, repo, paths, include_bodies=False,
                )
            return PublishedStatusObservation(
                head, freshness, graph, integration, reconciliation,
            )
        finally:
            connection.close()

    @staticmethod
    def _ticket_log_admissions(connection, ticket_id, after):
        boundary = ("VALUES " + ", ".join("(?)" for _ in after)
                    if after else "SELECT NULL WHERE 0")
        return tuple(ExecutionAdmission(*row) for row in connection.execute(
            "WITH RECURSIVE boundary(execution_id) AS (" + boundary + "), "
            "new(execution_id) AS ("
            "SELECT latest_execution_id FROM cycle WHERE ticket_id = ? "
            "AND latest_execution_id NOT IN boundary UNION ALL "
            "SELECT e.predecessor_id FROM execution e JOIN new n USING (execution_id) "
            "WHERE e.predecessor_id IS NOT NULL AND e.predecessor_id NOT IN boundary) "
            "SELECT e.execution_id, e.cycle_id, c.ticket_id, e.admitted_control, "
            "e.admitted_spec_blob, e.admitted_base, e.predecessor_id "
            "FROM new JOIN execution e USING (execution_id) "
            "JOIN cycle c USING (cycle_id)", (*after, ticket_id),
        ))

    def observe_ticket_logs(
        self, ticket_id: str, *, after: tuple[str, ...] = (),
    ) -> OperationalObservation:
        """Coherent active binding and retained admissions; no log/result inference.

        Predecessors order attempts only within a cycle. Neither query row order
        nor cycle IDs establish chronology between closed cycles.
        """
        return self._read(ticket_id=ticket_id, after=after)

    @staticmethod
    def pending_delivery(connection: sqlite3.Connection) -> dict[str, object] | None:
        """Read-only pending projection, never stored in runtime_state.payload."""
        row = connection.execute(
            "SELECT d.execution_id, c.ticket_id, p.checkpoint, d.accepted_control, "
            "COALESCE(d.control_parent, d.accepted_control), d.product_expected_old, "
            "d.product_settled_tip, d.done_commit FROM delivery d "
            "JOIN cycle c USING (cycle_id) "
            "JOIN report_publication p USING (execution_id) "
            "WHERE d.completed = 0",
        ).fetchone()
        return None if row is None else dict(zip((
            "execution_id", "ticket_id", "checkpoint", "control_head",
            "control_predecessor", "product_expected_old", "product_settled_tip",
            "done_commit",
        ), row, strict=True))

    def advance_delivery(
        self, state: dict[str, object], update: DeliveryUpdate, *,
        expected_revision: str,
    ) -> dict[str, object]:
        projected = self._replace(
            state, delivery=update, expected_revision=expected_revision,
        )
        assert projected is not None
        return projected

    @staticmethod
    def _record_delivery(
        connection: sqlite3.Connection, update: DeliveryUpdate,
    ) -> None:
        if update.accepted_control is not None:
            if (update.product_expected_old is not None
                    or update.product_settled_tip is not None
                    or update.control_parent is not None
                    or update.done_commit is not None
                    or update.completed):
                raise RuntimeStoreError("delivery admission cannot settle effects")
            inserted = connection.execute(
                "INSERT INTO delivery (execution_id, cycle_id, accepted_control) "
                "SELECT execution_id, cycle_id, ? FROM execution "
                "WHERE execution_id = ?",
                (update.accepted_control, update.execution_id),
            )
            if inserted.rowcount != 1:
                raise RuntimeStoreError("delivery admission has no exact execution")
        else:
            fields = {
                name: getattr(update, name) for name in (
                    "product_expected_old", "product_settled_tip", "control_parent",
                    "done_commit",
                ) if getattr(update, name) is not None
            }
            if update.completed:
                fields["completed"] = 1
            if not fields:
                raise RuntimeStoreError("delivery update has no effect fact")
            changed = connection.execute(
                "UPDATE delivery SET " + ", ".join(f"{name} = ?" for name in fields)
                + " WHERE execution_id = ? AND completed = 0",
                (*fields.values(), update.execution_id),
            )
            if changed.rowcount != 1:
                raise RuntimeStoreError(
                    "delivery update requires exact pending subject"
                )

    def _commit(self, connection: sqlite3.Connection) -> None:
        connection.commit()

    def record_worker_return(
        self, state: dict[str, object],
        observation: tuple[WorkerAttempt, int, tuple[int, int]],
        *, expected_revision: str,
        interruption: WorkerInterruption | None = None,
    ) -> None:
        """Commit report and exact return together, without retirement permission."""
        self._replace(state, expected_revision=expected_revision,
                      worker_return=observation, worker_interruption=interruption)

    def replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        review_observation: tuple[str, str, str] | None = None,
    ) -> None:
        self._replace(
            state, expected_revision=expected_revision,
            publications=publications, dispositions=dispositions,
            review_observation=review_observation,
        )

    def admit(
        self, state: dict[str, object], admission: AdmissionRequest, *,
        expected_revision: str,
        dispositions: tuple[ReviewDisposition, ...] = (),
        resource: ResourceAuthorization | None = None,
    ) -> None:
        """Admit and bind in the same owner CAS transaction, before effects."""
        if not isinstance(expected_revision, str) or not expected_revision:
            raise RuntimeStoreError("admission requires an observed state revision")
        if state.get("execution_id") != admission.execution_id:
            raise RuntimeStoreError("admission does not match coordinator binding")
        self._replace(
            state, expected_revision=expected_revision, admission=admission,
            dispositions=dispositions, resource=resource,
        )

    def reserve_resource(
        self, state: dict[str, object], resource: ResourceAuthorization, *,
        expected_revision: str,
    ) -> None:
        """Commit an installation operation without creating a workspace owner."""
        self._replace(state, resource=resource, expected_revision=expected_revision)

    @staticmethod
    def _resource_subject(
        connection: sqlite3.Connection, row: tuple[object, ...],
        execution_id: str | None = None,
    ) -> ResourceSubject:
        # The row records first materialization only. All later execution facts
        # come from the immutable admission, not another topology snapshot.
        cycle_id = row[2]
        row = (*row[:2], *row[3:])
        registration = tuple(sorted(
            (field, value) for field, value in zip(_REGISTRATION_FIELDS, row[11:18])
            if value is not None
        )) if row[11] is not None else None
        authorization = ResourceAuthorization(
            *row[:10], bool(row[10]),
            registration,
        )
        if execution_id is None:
            execution_id = connection.execute(
                "SELECT latest_execution_id FROM cycle WHERE cycle_id = ?",
                (cycle_id,),
            ).fetchone()[0]
        admission = SQLiteRuntimeStore._admission(connection, execution_id)
        if (admission is None or admission.cycle_id != cycle_id
                or admission.ticket_id != authorization.ticket_id):
            raise RuntimeStoreError("resource admission identity differs")
        from dataclasses import replace

        authorization = replace(
            authorization, execution_id=admission.execution_id,
            effective_base=admission.admitted_base,
        )
        operation = connection.execute(
            "SELECT attempt, source_execution, checkpoint, origin "
            "FROM workspace_installation WHERE execution_id = ?",
            (execution_id,),
        ).fetchone()
        if operation is not None:
            authorization = replace(
                authorization, installation_attempt=operation[0],
                source_execution=operation[1], source_checkpoint=operation[2],
                transfer_origin=operation[3],
            )
        return ResourceSubject(authorization, admission, cycle_id)

    def resource_for_operation(self, attempt: str) -> ResourceSubject:
        """Project an operation's target assignment over its existing workspace."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            return self._operation_subject(connection, attempt)
        finally:
            self._release(connection)

    def _operation_subject(self, connection, attempt):
        from dataclasses import replace

        operation = connection.execute(
            "SELECT generation, source_execution, execution_id, target, "
            "control, spec_blob, origin, checkpoint FROM workspace_installation "
            "WHERE attempt = ?", (attempt,),
        ).fetchone()
        if operation is None:
            raise RuntimeStoreError("missing workspace installation attempt")
        (generation, source, execution, target,
         control, spec, origin, head) = operation
        row = connection.execute(
            "SELECT * FROM resource_intent WHERE generation = ?", (generation,),
        ).fetchone()
        subject = self._resource_subject(connection, row, source)
        return ResourceSubject(replace(
            subject.authorization, execution_id=execution, effective_base=target,
            transfer_origin=origin, installation_attempt=attempt,
            source_execution=source, source_checkpoint=head,
            reservation=ReservedResourceAssignment(control, spec, target),
        ), self._admission(connection, execution), subject.cycle_id)

    def _read_resources(
        self, clause: str, parameters: tuple[object, ...],
    ) -> tuple[ResourceSubject, ...]:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            rows = connection.execute(
                f"SELECT * FROM resource_intent WHERE {clause}", parameters,
            ).fetchall()
            return tuple(self._resource_subject(connection, row) for row in rows)
        except (sqlite3.Error, ValueError, TypeError) as error:
            raise RuntimeStoreError(
                f"cannot read resource authorization: {error}"
            ) from error
        finally:
            self._release(connection)

    def resource_for_generation(self, generation: str) -> ResourceSubject:
        """Exact primary-key lookup; neither files nor receipts can supply authority."""
        subjects = self._read_resources("generation = ?", (generation,))
        if not subjects:
            raise RuntimeStoreError(f"missing resource authorization: {generation}")
        return subjects[0]

    def resource_for_execution(self, execution_id: str) -> ResourceSubject:
        """Resolve an execution's workspace through its actual cycle admission."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            return self._execution_subject(connection, execution_id)
        finally:
            self._release(connection)

    def _execution_subject(self, connection, execution_id):
        row = connection.execute(
            "SELECT r.* FROM resource_intent r JOIN execution e USING (cycle_id) "
            "WHERE e.execution_id = ?", (execution_id,),
        ).fetchone()
        if row is None:
            raise RuntimeStoreError(
                f"missing resource authorization for execution: {execution_id}"
            )
        return self._resource_subject(connection, row, execution_id)

    def resources_for_ticket(
        self, ticket_id: str, *, after: str = "", limit: int = 100,
    ) -> tuple[ResourceSubject, ...]:
        """Bounded ticket-local inventory; generation ordering is not chronology."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise RuntimeStoreError(
                "resource inventory limit must be between 1 and 100"
            )
        return self._read_resources(
            "ticket_id = ? AND generation > ? ORDER BY generation LIMIT ?",
            (ticket_id, after, limit),
        )

    def latest_workspace(self, ticket_id: str) -> ResourceSubject | None:
        """Inspection coordinates for the latest actual cycle, including closure."""
        if not self.path.exists():
            return None
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            row = connection.execute(
                "SELECT r.* FROM resource_intent r JOIN cycle c USING (cycle_id) "
                "WHERE c.ticket_id = ? ORDER BY c.rowid DESC LIMIT 1", (ticket_id,),
            ).fetchone()
            return None if row is None else self._resource_subject(connection, row)
        finally:
            self._release(connection)

    def settle(
        self, state: dict[str, object], execution_ids: tuple[str, ...], *,
        expected_revision: str,
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        release_resources: tuple[str, ...] = (),
        cancel_resources: tuple[str, ...] = (),
        cycle_discard: tuple[str, str, str] | None = None,
    ) -> None:
        """Close exactly the operation's implementation cycles with settlement."""
        if not isinstance(expected_revision, str) or not expected_revision:
            raise RuntimeStoreError("settlement requires an observed state revision")
        if not all(isinstance(value, str) and value for value in execution_ids):
            raise RuntimeStoreError("settlement requires exact execution identities")
        self._replace(
            state, expected_revision=expected_revision, close=execution_ids,
            publications=publications, dispositions=dispositions,
            release_resources=release_resources,
            cancel_resources=cancel_resources,
            cycle_discard=cycle_discard,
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
        admission = self.find_execution(execution_id)
        if admission is None:
            raise RuntimeStoreError(f"missing execution admission: {execution_id}")
        return admission

    def find_execution(self, execution_id: str) -> ExecutionAdmission | None:
        """Exact optional lookup for distinguishing pre-relation settled history."""
        if not self._path.exists():
            session = getattr(self._owner_local, "session", None)
            if session is not None and session.identity is not None:
                session.failed = True
                raise RuntimeStoreError("owner runtime database disappeared")
            return None
        connection = None
        try:
            connection = self._acquire(read_only=True)
            self._validate_connection(connection)
            return self._admission(connection, execution_id)
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read execution admission: {error}"
            ) from error
        finally:
            if connection is not None:
                self._release(connection)

    def open_cycle(self, ticket_id: str) -> ExecutionAdmission | None:
        """Pin a target's current cycle for an independently authorized disposition.

        This observation does not authorize implementation continuation or effects.
        """
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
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
            self._release(connection)

    # Match the candidate retirement triggers before selecting bounded replay work.
    # A retained source is not an outstanding external effect. In particular it
    # must not occupy the first page forever while later eligible effects wait.
    _UNSETTLED_CANDIDATE_CONSUMERS = (
        "SELECT 1 FROM execution consumer JOIN cycle c USING (cycle_id) WHERE "
        "(consumer.execution_id = k.creating_execution OR EXISTS ("
        "SELECT 1 FROM execution_source source "
        "WHERE source.execution_id = consumer.execution_id "
        "AND source.candidate_execution = k.creating_execution)) AND "
        "(c.closed = 0 OR (NOT EXISTS (SELECT 1 FROM delivery d "
        "WHERE d.cycle_id = c.cycle_id AND d.completed = 1) "
        "AND NOT EXISTS (SELECT 1 FROM cycle_discard disposition "
        "WHERE disposition.cycle_id = c.cycle_id)))"
    )

    def candidate_consumers_settled(self, creating_execution: str) -> bool:
        """Native cycle eligibility; operation-specific dependencies still gate IO."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return connection.execute(
                "SELECT 1 FROM candidate k WHERE k.creating_execution = ? "
                "AND NOT EXISTS (" + self._UNSETTLED_CANDIDATE_CONSUMERS + ")",
                (creating_execution,),
            ).fetchone() is not None
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read candidate consumers: {error}",
            ) from error
        finally:
            self._release(connection)

    def pending_discard_candidates(
        self, *, held_tickets: tuple[str, ...] = (),
    ) -> tuple[tuple[str, str, str], ...]:
        """Bounded eligible effects, including deferred RESET/ABANDONMENT release."""
        if not self._path.exists():
            return ()
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            held = (
                "AND discarded.ticket_id NOT IN ("
                + ", ".join("?" for _ in held_tickets) + ") "
                if held_tickets else ""
            )
            return tuple(connection.execute(
                "SELECT DISTINCT x.execution_id, x.kind, x.authority "
                "FROM cycle_discard x "
                "JOIN cycle discarded ON discarded.cycle_id = x.cycle_id "
                "JOIN execution e USING (cycle_id) "
                "JOIN execution_source s ON s.execution_id = e.execution_id "
                "JOIN candidate k ON k.creating_execution = s.candidate_execution "
                "WHERE k.absent = 0 AND NOT EXISTS ("
                + self._UNSETTLED_CANDIDATE_CONSUMERS + ") "
                + held +
                "ORDER BY x.execution_id LIMIT 100",
                held_tickets,
            ))
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read pending discarded candidates: {error}",
            ) from error
        finally:
            self._release(connection)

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
        "current_spec_blob, artifact_publication, artifact_blob, "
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
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                disposition.columns(),
            )
            SQLiteRuntimeStore._append_transitions(connection, disposition, ())
            return
        stored = SQLiteRuntimeStore._read_disposition(connection, existing)
        if stored.identity()[:-1] != disposition.identity()[:-1]:
            raise RuntimeStoreError("conflicting review disposition replay")
        if disposition.transitions[:len(stored.transitions)] != stored.transitions:
            raise RuntimeStoreError(
                "review transition prefix differs from retained decision"
            )
        if stored.applicability != disposition.applicability:
            allowed = {
                # One acquisition can include several legal transitions.
                # The runtime proves each intervening commit, not just these
                # endpoints; retained transition identities must extend below.
                "applicable": {"deferred", "amended", "promoted"},
                "deferred": {"promoted", "amended"},
                "promoted": {"deferred", "amended"},
                "amended": {"promoted", "deferred"},
            }
            if disposition.applicability not in allowed[stored.applicability]:
                raise RuntimeStoreError("review disposition applicability regressed")
        elif (
            stored.current_spec_blob != disposition.current_spec_blob
            # An amended specification may be amended again while the
            # original decision remains the same reviewed input.
            and stored.applicability != "amended"
            and disposition.transitions == stored.transitions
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
        SQLiteRuntimeStore._append_transitions(
            connection, disposition, stored.transitions,
        )
        connection.execute(
            "UPDATE review_disposition SET current_spec_blob = ?, "
            "applicability = ?, verified_through = ? "
            "WHERE execution_id = ?",
            (
                disposition.current_spec_blob, disposition.applicability,
                disposition.verified_through,
                disposition.execution_id,
            ),
        )

    @staticmethod
    def _append_transitions(
        connection: sqlite3.Connection, disposition: ReviewDisposition,
        retained: tuple[str, ...],
    ) -> None:
        if disposition.disposition == "rework" and not disposition.transitions:
            raise RuntimeStoreError("rework requires its decision transition")
        connection.executemany(
            "INSERT INTO review_transition (execution_id, position, commit_id) "
            "VALUES (?, ?, ?)",
            ((disposition.execution_id, position, commit)
             for position, commit in enumerate(
                 disposition.transitions[len(retained):], start=len(retained),
             )),
        )

    @staticmethod
    def _read_disposition(
        connection: sqlite3.Connection, row: tuple[object, ...],
    ) -> ReviewDisposition:
        (
            execution_id, disposition, decision_commit, reviewed_spec_blob,
            current_spec_blob, artifact_publication, artifact_blob,
            applicability, verified_through,
        ) = row
        transitions = tuple(commit for (commit,) in connection.execute(
            "SELECT commit_id FROM review_transition WHERE execution_id = ? "
            "ORDER BY position", (execution_id,),
        ))
        return ReviewDisposition(
            execution_id, disposition, decision_commit, reviewed_spec_blob,
            current_spec_blob, artifact_publication, artifact_blob, transitions,
            applicability, verified_through,
        )

    def _read_publication(
        self, execution_id: str,
    ) -> ReportPublication | None:
        if not self._path.exists():
            return None
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                f"SELECT {self._PUBLICATION_COLUMNS} FROM report_publication "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            return None if row is None else ReportPublication(*row)
        finally:
            self._release(connection)

    def publication(self, execution_id: str) -> ReportPublication | None:
        return self._read_publication(execution_id)

    def formation(self, execution_id: str) -> Formation | None:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return self._formation(connection, execution_id)
        finally:
            self._release(connection)

    @staticmethod
    def _formation(connection, execution_id):
        row = connection.execute(
            "SELECT execution_id, start, base, index_before, message, purpose, "
            "stage, source_tree, result_tree, after, returncode, stderr, target "
            "FROM checkpoint_formation WHERE execution_id = ?", (execution_id,),
        ).fetchone()
        return None if row is None else Formation(*row)

    def workspace_effects(
        self, execution_id: str,
    ) -> tuple[Formation | None, WorkerAttempt | None]:
        """One snapshot for the local workspace's formation and worker boundary."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            return (self._formation(connection, execution_id),
                    read_attempt(connection, execution_id))
        finally:
            self._release(connection)

    def advance_formation(self, state, formation: Formation, *, expected_revision):
        self._replace(state, expected_revision=expected_revision, formation=formation)

    @staticmethod
    def _transfer_scratch(connection, attempt):
        row = connection.execute(
            "SELECT storage, disposition FROM transfer_scratch WHERE attempt = ?",
            (attempt,),
        ).fetchone()
        return None if row is None else TransferScratch(
            attempt, row[0], ScratchDisposition(row[1]),
        )

    def transfer_scratch(self, attempt):
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return self._transfer_scratch(connection, attempt)
        finally:
            self._release(connection)

    def record_transfer_scratch(self, scratch: TransferScratch, *, expected_revision):
        """Reserve scratch or seal cleanup without copying installation facts."""
        with self._connection(read_only=False) as connection:
            self._validate_connection(connection)
            connection.execute("BEGIN IMMEDIATE")
            revision = connection.execute(
                "SELECT revision FROM runtime_state WHERE id = 1",
            ).fetchone()
            if revision is None or expected_revision != f"sqlite:{revision[0]}":
                raise RuntimeStoreError("owner revision changed before scratch effect")
            previous = self._transfer_scratch(connection, scratch.attempt)
            if previous == scratch:
                self._commit(connection)
                return
            installation = connection.execute(
                "SELECT i.candidate, i.settled FROM workspace_installation i "
                "JOIN resource_custody s USING (generation) "
                "JOIN resource_intent r USING (generation) "
                "JOIN cycle c USING (cycle_id) "
                "WHERE i.attempt = ? AND s.role = 'current' AND c.closed = 0 "
                "AND c.latest_execution_id IN (i.source_execution, i.execution_id) "
                "AND i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
                "WHERE n.generation = i.generation)", (scratch.attempt,),
            ).fetchone()
            if installation is None:
                raise RuntimeStoreError("scratch installation permission differs")
            if previous is None:
                if (scratch.disposition != ScratchDisposition.OPEN
                        or installation[0] is not None):
                    raise RuntimeStoreError(
                        "scratch reservation requires untouched installation"
                    )
                connection.execute(
                    "INSERT INTO transfer_scratch (attempt, storage) VALUES (?, ?)",
                    (scratch.attempt, scratch.storage),
                )
            else:
                if (previous.storage != scratch.storage
                        or (previous.disposition, scratch.disposition) not in {
                            (ScratchDisposition.OPEN, ScratchDisposition.RETAIN),
                            (ScratchDisposition.OPEN, ScratchDisposition.REMOVE),
                            (ScratchDisposition.REMOVE, ScratchDisposition.REMOVED),
                        }
                        or not installation[1]):
                    raise RuntimeStoreError(
                        "scratch release requires settled installation"
                    )
                connection.execute(
                    "UPDATE transfer_scratch SET disposition = ? WHERE attempt = ?",
                    (scratch.disposition, scratch.attempt),
                )
            self._commit(connection)

    @staticmethod
    def _transfer_fact(connection, attempt, kind):
        if kind == "resolution":
            row = connection.execute(
                "SELECT tree, justification, source_digest FROM transfer_resolution "
                "WHERE attempt = ?", (attempt,),
            ).fetchone()
            return None if row is None else dict(zip(
                ("tree", "justification", "source_digest"), row, strict=True,
            ))
        if kind != "outcome":
            raise RuntimeStoreError("unknown aggregate transfer fact")
        row = connection.execute(
            "SELECT e.admitted_base, a.checkout, a.config_digest, a.tree, a.head, "
            "a.marker, i.target "
            "FROM transfer_aggregate a JOIN workspace_installation i USING (attempt) "
            "JOIN execution e ON e.execution_id = i.source_execution "
            "WHERE attempt = ?", (attempt,),
        ).fetchone()
        if row is None:
            return None
        base, checkout, config, tree, head, marker, target = row
        unmerged = [f"{mode} {oid} {stage}\t{path}" for path, stage, mode, oid in
                    connection.execute(
                        "SELECT path, stage, mode, object_id FROM transfer_unmerged "
                        "WHERE attempt = ? ORDER BY path, stage", (attempt,),
                    )]
        return {"base": base, "path": checkout, "registration": {"config": config},
                "tree": tree, "marker": marker, "start": target, "head": head,
                "unmerged": unmerged}

    def transfer_fact(self, attempt, kind):
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return self._transfer_fact(connection, attempt, kind)
        finally:
            self._release(connection)

    def record_transfer_fact(self, attempt, kind, fact, *, expected_revision):
        """Publish one aggregate observation/decision under existing owner authority."""
        with self._connection(read_only=False) as connection:
            self._validate_connection(connection)
            connection.execute("BEGIN IMMEDIATE")
            revision = connection.execute(
                "SELECT revision FROM runtime_state WHERE id = 1",
            ).fetchone()
            if revision is None or expected_revision != f"sqlite:{revision[0]}":
                raise RuntimeStoreError(
                    "owner revision changed before aggregate effect"
                )
            permitted = connection.execute(
                "SELECT i.target, e.admitted_base FROM workspace_installation i "
                "JOIN execution e ON e.execution_id = i.source_execution "
                "JOIN resource_intent r USING (generation) "
                "JOIN cycle c USING (cycle_id) "
                "JOIN resource_custody s USING (generation) "
                "JOIN transfer_scratch t ON t.attempt = i.attempt "
                "WHERE i.attempt = ? AND i.candidate IS NULL AND c.closed = 0 "
                "AND t.disposition = 'open' "
                "AND s.role = 'current' "
                "AND c.latest_execution_id IN (i.source_execution, i.execution_id) "
                "AND i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
                "WHERE n.generation = i.generation)", (attempt,),
            ).fetchone()
            if permitted is None:
                raise RuntimeStoreError("aggregate transfer permission differs")
            if kind == "outcome" and (
                fact["start"] != permitted[0] or fact["base"] != permitted[1]
            ):
                raise RuntimeStoreError("aggregate transfer admitted bases differ")
            previous = self._transfer_fact(connection, attempt, kind)
            if previous is not None:
                if previous != fact:
                    raise RuntimeStoreError("aggregate transfer evidence differs")
            elif kind == "outcome":
                connection.execute(
                    "INSERT INTO transfer_aggregate VALUES (?, ?, ?, ?, ?, ?)",
                    (attempt, fact["path"],
                     fact["registration"]["config"],
                     fact["tree"], fact["head"], fact["marker"]),
                )
                for entry in fact["unmerged"]:
                    info, _, path = entry.partition("\t")
                    mode, oid, stage = info.split()
                    connection.execute(
                        "INSERT INTO transfer_unmerged VALUES (?, ?, ?, ?, ?)",
                        (attempt, path, int(stage), mode, oid),
                    )
            elif kind == "resolution":
                if not connection.execute(
                    "SELECT 1 FROM transfer_unmerged WHERE attempt = ?", (attempt,),
                ).fetchone():
                    raise RuntimeStoreError("resolution requires an aggregate conflict")
                connection.execute(
                    "INSERT INTO transfer_resolution VALUES (?, ?, ?, ?)",
                    (attempt, fact["tree"], fact["justification"],
                     fact["source_digest"]),
                )
            else:
                raise RuntimeStoreError("unknown aggregate transfer fact")
            self._commit(connection)

    def candidate(self, creating_execution: str) -> Candidate | None:
        if not self.path.exists():
            return None
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT creating_execution, checkpoint, ref, confirmed, "
                "retirement_kind, retirement_control, absent FROM candidate "
                "WHERE creating_execution = ?", (creating_execution,),
            ).fetchone()
            return None if row is None else Candidate(*row)
        finally:
            self._release(connection)

    def execution_source(self, execution_id: str) -> ExecutionSource | None:
        if not self.path.exists():
            return None
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT execution_id, checkpoint, effective_base, candidate_execution, "
                "product_ref, product_tip, validation_execution FROM execution_source "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            return None if row is None else ExecutionSource(*row)
        finally:
            self._release(connection)

    def cycle_candidates(self, execution_id: str) -> tuple[str, ...]:
        """Retained candidates consumed by one exact cycle, including intermediates."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return tuple(row[0] for row in connection.execute(
                "SELECT DISTINCT s.candidate_execution FROM execution_source s "
                "JOIN execution e ON e.execution_id = s.execution_id "
                "WHERE e.cycle_id = (SELECT cycle_id FROM execution "
                "WHERE execution_id = ?) AND s.candidate_execution IS NOT NULL "
                "ORDER BY s.candidate_execution", (execution_id,),
            ))
        finally:
            self._release(connection)

    def advance_candidate(
        self, state: dict[str, object], update: CandidateUpdate | None, *,
        expected_revision: str, source: ExecutionSource | None = None,
    ) -> None:
        """Commit exact source attribution/intent before its independent Git effect."""
        if not expected_revision:
            raise RuntimeStoreError("candidate requires owner revision CAS")
        if update is not None and update.boundary == "create" and (
            source is None or source.execution_id != update.creating_execution
            or source.candidate_execution != update.creating_execution
            or source.checkpoint != update.checkpoint
        ):
            raise RuntimeStoreError(
                "candidate create requires its exact source association",
            )
        self._replace(
            state, expected_revision=expected_revision, candidate=update, source=source,
        )

    @staticmethod
    def _record_candidate(
        connection: sqlite3.Connection, update: CandidateUpdate,
    ) -> None:
        if update.boundary == "create":
            connection.execute(
                "INSERT INTO candidate (creating_execution, checkpoint, ref, "
                "absent_before_create) VALUES (?, ?, ?, 1)",
                (update.creating_execution, update.checkpoint, update.ref),
            )
            return
        if update.boundary == "confirm":
            result = connection.execute(
                "UPDATE candidate SET confirmed = 1 WHERE creating_execution = ? "
                "AND retirement_kind IS NULL", (update.creating_execution,),
            )
        elif update.boundary == "authorize-retirement":
            if update.retirement_kind is None or update.retirement_control is None:
                raise RuntimeStoreError(
                    "candidate retirement requires exact authorization",
                )
            result = connection.execute(
                "UPDATE candidate SET retirement_kind = ?, retirement_control = ? "
                "WHERE creating_execution = ?",
                (update.retirement_kind, update.retirement_control,
                 update.creating_execution),
            )
        elif update.boundary == "settle-absence":
            result = connection.execute(
                "UPDATE candidate SET absent = 1 WHERE creating_execution = ? "
                "AND retirement_kind IS NOT NULL", (update.creating_execution,),
            )
        else:
            raise RuntimeStoreError("unknown candidate effect boundary")
        if result.rowcount != 1:
            raise RuntimeStoreError("candidate effect has no exact eligible subject")

    def _cycle_publications(
        self, connection: sqlite3.Connection, latest_execution_id: str,
        *, newest_only: bool = False,
    ) -> tuple[ReportPublication, ...]:
        """Follow admitted chronology, stopping at the first fact when sufficient.

        A pending execution has no publication yet; its predecessor may still
        need observation. No timestamp, checkpoint or new ordering is involved.
        Foreign keys and immutable admission insertion constrain this chain.
        """
        columns = ", ".join(
            "p." + name.strip() for name in self._PUBLICATION_COLUMNS.split(",")
        )
        rows = connection.execute(
            "WITH RECURSIVE chain(execution_id, predecessor_id, depth) AS ("
            "SELECT execution_id, predecessor_id, 0 FROM execution "
            "WHERE execution_id = ? UNION ALL "
            "SELECT e.execution_id, e.predecessor_id, c.depth + 1 "
            "FROM chain c JOIN execution e ON e.execution_id = c.predecessor_id "
            "WHERE NOT ? OR NOT EXISTS (SELECT 1 FROM report_publication p "
            "WHERE p.execution_id = c.execution_id)) "
            f"SELECT {columns} "
            "FROM chain c JOIN report_publication p USING (execution_id) "
            "ORDER BY c.depth",
            (latest_execution_id, newest_only),
        ).fetchall()
        return tuple(ReportPublication(*row) for row in rows)

    def live_publications(
        self, ticket_id: str, *, newest_only: bool = False,
    ) -> tuple[ReportPublication, ...]:
        """Publications of the open cycle in exact admission order."""
        if not self._path.exists():
            return ()
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            cycle = connection.execute(
                "SELECT latest_execution_id FROM cycle WHERE ticket_id = ? "
                "AND closed = 0", (ticket_id,),
            ).fetchone()
            if cycle is None:
                return ()
            return self._cycle_publications(
                connection, cycle[0], newest_only=newest_only,
            )
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read live report publications: {error}"
            ) from error
        finally:
            self._release(connection)

    def disposition(self, execution_id: str) -> ReviewDisposition | None:
        if not self._path.exists():
            return None
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            row = connection.execute(
                f"SELECT {self._DISPOSITION_COLUMNS} FROM review_disposition "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            return None if row is None else self._read_disposition(connection, row)
        finally:
            self._release(connection)

    def review_observation(self, execution_id: str) -> tuple[str, str] | None:
        """The last proved pre-decision boundary, not a reviewer disposition."""
        if not self._path.exists():
            return None
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return connection.execute(
                "SELECT verified_through, review_spec_blob FROM review_observation "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read review observation: {error}"
            ) from error
        finally:
            self._release(connection)

    def live_review_subjects(
        self,
    ) -> tuple[tuple[str, ReportPublication, ReviewDisposition | None], ...]:
        """Return each open cycle's newest publication and actual decision.

        A pending attempt need not have published yet. Once it does, its actual
        publication (including report-only) displaces the prior subject.
        """
        if not self._path.exists():
            return ()
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            cycles = connection.execute(
                "SELECT ticket_id, latest_execution_id FROM cycle "
                "WHERE closed = 0 ORDER BY ticket_id"
            ).fetchall()
            subjects = []
            for ticket_id, latest in cycles:
                publications = self._cycle_publications(
                    connection, latest, newest_only=True,
                )
                if not publications:
                    continue
                publication = publications[0]
                row = connection.execute(
                    f"SELECT {self._DISPOSITION_COLUMNS} FROM review_disposition "
                    "WHERE execution_id = ?", (publication.execution_id,),
                ).fetchone()
                subjects.append((
                    ticket_id,
                    publication,
                    None if row is None else self._read_disposition(connection, row),
                ))
            return tuple(subjects)
        except sqlite3.Error as error:
            raise RuntimeStoreError(
                f"cannot read live review subjects: {error}"
            ) from error
        finally:
            self._release(connection)

    @staticmethod
    def _coordinator_state(state):
        return {key: value for key, value in state.items()
                if (key != "worker_identity" or value is None) and (
                    key != "execution_interruption_kind" or value != "worker_stalled"
                )}

    def _replace(
        self, state: dict[str, object], *, expected_revision: str | None = None,
        admission: AdmissionRequest | None = None, close: tuple[str, ...] = (),
        publications: tuple[ReportPublication, ...] = (),
        dispositions: tuple[ReviewDisposition, ...] = (),
        review_observation: tuple[str, str, str] | None = None,
        resource: ResourceAuthorization | None = None,
        release_resources: tuple[str, ...] = (),
        cancel_resources: tuple[str, ...] = (),
        delivery: DeliveryUpdate | None = None,
        candidate: CandidateUpdate | None = None,
        source: ExecutionSource | None = None,
        cycle_discard: tuple[str, str, str] | None = None,
        formation: Formation | None = None,
        worker_return: tuple[WorkerAttempt, int, tuple[int, int]] | None = None,
        worker_interruption: WorkerInterruption | None = None,
        worker_admission: WorkerAttempt | None = None,
    ) -> dict[str, object] | None:
        if "accepted_integration" in state:
            raise RuntimeStoreError("obsolete accepted integration aggregate")
        payload = json.dumps({key: value for key, value
                              in self._coordinator_state(state).items()
                              if key != "delivery"}, sort_keys=True)
        connection = None
        exceptional = True
        try:
            connection = self._acquire(read_only=False)
            self._initialize_connection(connection)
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
            if worker_admission is not None:
                if worker_admission.owner_revision != expected_revision:
                    raise RuntimeStoreError(
                        "owner revision changed before worker admission",
                    )
                if (expected_revision is None
                        or state.get("phase") != "agent_running"
                        or state.get("execution_stage") != "worker-launch"
                        or state.get("execution_id") != worker_admission.execution_id
                        or state.get("execution_resource_generation")
                        != worker_admission.generation
                        or state.get("execution_start_head") != worker_admission.start
                        or state.get("transfer_progress") is not None
                        or state.get("worker_identity") is not None
                        or not state.get("worker_prompt_sha256")
                        or not state.get("worker_prompt_directive")):
                    raise RuntimeStoreError(
                        "worker admission differs from launch state",
                    )
                # The native validator reads the pre-transition authoritative
                # aggregate and prior attempt before the owner revision changes.
                admit_attempt(connection, worker_admission)
            if worker_return is not None:
                from devlegate.execution_result import ExecutionReport

                worker, returncode, stamp = worker_return
                report = ExecutionReport.from_dict(
                    state.get("pending_execution_report"),
                )
                admitted = self._admission(connection, worker.execution_id)
                if (expected_revision is None
                        or admitted is None
                        or read_attempt(connection, worker.execution_id) != worker
                        or worker.returncode is not None or worker.settled
                        or state.get("phase") != "agent_running"
                        or state.get("execution_id") != worker.execution_id
                        or state.get("execution_start_head") != worker.start
                        or report.execution_id != worker.execution_id
                        or report.resource_generation != worker.generation
                        or report.ticket_id != admitted.ticket_id
                        or report.control_head != admitted.admitted_control
                        or report.code_base_head != admitted.admitted_base
                        or report.result.process_returncode != returncode
                        or not report.result.process_started
                        or report.workspace_head is not None):
                    raise RuntimeStoreError(
                        "worker return differs from exact pending attempt",
                    )
                connection.execute(
                    "UPDATE worker_attempt SET returncode = ?, boundary_device = ?, "
                    "boundary_inode = ? WHERE execution_id = ? AND attempt = ?",
                    (returncode, *stamp, worker.execution_id, worker.attempt),
                )
                if worker_interruption is not None:
                    if (worker_interruption.execution_id != worker.execution_id
                            or worker_interruption.attempt != worker.attempt
                            or worker_interruption.owner_revision != expected_revision):
                        raise RuntimeStoreError(
                            "interruption differs from first worker return",
                        )
                    record_interruption(connection, worker_interruption)
            if formation is not None:
                permission = connection.execute(
                    "SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
                    "JOIN resource_intent r USING (cycle_id) "
                    "JOIN resource_custody w USING (generation) "
                    "WHERE e.execution_id = ? "
                    "AND c.latest_execution_id = e.execution_id "
                    "AND c.closed = 0 AND w.role = 'current' AND e.admitted_base = ?",
                    (formation.execution_id, formation.base),
                ).fetchone()
                if expected_revision is None or permission is None:
                    raise RuntimeStoreError(
                        "formation requires exclusive current execution"
                    )
                values = tuple(getattr(formation, field) for field in (
                    "execution_id", "start", "base", "index_before", "message",
                    "purpose", "stage", "source_tree", "result_tree", "after",
                    "returncode", "stderr", "target",
                ))
                if formation.stage == "admitted":
                    connection.execute(
                        "INSERT INTO checkpoint_formation VALUES "
                        "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values,
                    )
                else:
                    updated = connection.execute(
                        "UPDATE checkpoint_formation SET "
                        "start=?, base=?, index_before=?, "
                        "message=?, purpose=?, stage=?, source_tree=?, result_tree=?, "
                        "after=?, returncode=?, stderr=?, target=? "
                        "WHERE execution_id=?",
                        (*values[1:], values[0]),
                    )
                    if updated.rowcount != 1:
                        raise RuntimeStoreError("formation admission missing")
            if candidate is not None or source is not None:
                if expected_revision is None:
                    raise RuntimeStoreError("candidate requires owner revision CAS")
                if candidate is not None:
                    self._record_candidate(connection, candidate)
                if source is not None:
                    connection.execute(
                        "INSERT INTO execution_source VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (source.execution_id, source.checkpoint, source.effective_base,
                         source.candidate_execution, source.product_ref,
                         source.product_tip, source.validation_execution),
                    )
            if delivery is not None:
                if expected_revision is None:
                    raise RuntimeStoreError("delivery requires owner revision CAS")
                self._record_delivery(connection, delivery)
            if review_observation is not None:
                execution_id = review_observation[0]
                publication = connection.execute(
                    "SELECT publication_kind FROM report_publication "
                    "WHERE execution_id = ?", (execution_id,),
                ).fetchone()
                if publication != ("review",):
                    raise RuntimeStoreError(
                        "review observation requires an exact review publication"
                    )
                connection.execute(
                    "INSERT INTO review_observation VALUES (?, ?, ?) "
                    "ON CONFLICT(execution_id) DO UPDATE SET "
                    "verified_through = excluded.verified_through, "
                    "review_spec_blob = excluded.review_spec_blob",
                    review_observation,
                )
            if admission is not None:
                self._admit(connection, admission)
            if resource is not None:
                self._record_resource(connection, state, resource, admission)
            if admission is not None:
                self._link_resource(connection, state, admission)
            if cycle_discard is not None:
                execution_id, kind, authority = cycle_discard
                if expected_revision is None or close != (execution_id,):
                    raise RuntimeStoreError("discard requires exact cycle closure CAS")
                admitted = self._admission(connection, execution_id)
                if admitted is None:
                    raise RuntimeStoreError("discard requires execution admission")
                existing = connection.execute(
                    "SELECT execution_id, kind, authority FROM cycle_discard "
                    "WHERE cycle_id = ?", (admitted.cycle_id,),
                ).fetchone()
                if existing is None:
                    connection.execute(
                        "INSERT INTO cycle_discard VALUES (?, ?, ?, ?)",
                        (admitted.cycle_id, execution_id, kind, authority),
                    )
                elif existing != cycle_discard:
                    raise RuntimeStoreError("conflicting cycle discard replay")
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
            for generation in release_resources:
                updated = connection.execute(
                    "UPDATE resource_custody SET role = 'released' "
                    "WHERE generation = ? AND role = 'retiring'", (generation,),
                )
                if updated.rowcount != 1:
                    raise RuntimeStoreError("release requires exact pending retirement")
            if cancel_resources:
                raise RuntimeStoreError("there is no pending workspace owner to cancel")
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
                raise ClosedCycleError("active execution cannot use a closed cycle")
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
            projected = None
            if delivery is not None:
                projected = {key: value for key, value in state.items()
                             if key != "delivery"}
                pending = self.pending_delivery(connection)
                if pending is not None:
                    projected["delivery"] = pending
            self._commit(connection)
            exceptional = False
            session = getattr(self._owner_local, "session", None)
            if session is not None:
                session.owner_state = projected if projected is not None else state
                session.owner_revision = f"sqlite:{revision}"
            return projected
        except Exception as error:
            session = getattr(self._owner_local, "session", None)
            if session is not None:
                session.owner_state = None
                session.owner_revision = None
            if connection is not None:
                connection.rollback()
            if isinstance(error, RuntimeStoreError):
                raise
            raise RuntimeStoreError(
                f"cannot write runtime database {self._path}: {error}"
            ) from error
        finally:
            if connection is not None:
                self._release(connection, exceptional=exceptional)

    @staticmethod
    def _record_resource(
        connection: sqlite3.Connection, state: dict[str, object],
        resource: ResourceAuthorization, admission: AdmissionRequest | None,
    ) -> None:
        if type(resource.prior_path_exists) is not bool:
            raise RuntimeStoreError("resource path observation must be boolean")
        if resource.reservation is not None or resource.transfer_origin is not None:
            SQLiteRuntimeStore._record_installation_intent(
                connection, resource, admission,
            )
            return
        if (admission is None or resource.execution_id != admission.execution_id
                or resource.ticket_id != admission.ticket_id):
            raise RuntimeStoreError("workspace intent requires its atomic admission")
        cycle_id = admission.cycle_id or admission.execution_id
        existing = connection.execute(
            "SELECT * FROM resource_intent WHERE cycle_id = ?", (cycle_id,),
        ).fetchone()
        if existing is not None:
            subject = SQLiteRuntimeStore._resource_subject(
                connection, existing, admission.execution_id,
            )
            if subject.authorization != resource:
                raise RuntimeStoreError("cycle workspace identity changed")
            role = connection.execute(
                "SELECT role FROM resource_custody WHERE generation = ?",
                (resource.generation,),
            ).fetchone()
            if role not in {("current",), ("preparing",)}:
                raise RuntimeStoreError("cycle workspace is no longer available")
            return
        if admission.cycle_id is not None:
            raise RuntimeStoreError(
                "continuation cannot reconstruct a missing workspace"
            )
        raw = resource.columns()[:18]
        columns = (*raw[:2], cycle_id, *raw[2:])
        connection.execute(
            "INSERT INTO resource_intent VALUES ("
            + ", ".join("?" for _ in columns) + ")",
            columns,
        )
        connection.execute(
            "INSERT INTO resource_custody (generation, role) VALUES (?, 'preparing')",
            (resource.generation,),
        )

    def custody(self, generation: str) -> tuple[str, str | None]:
        """Exact current/pending/historical fact; never infer it from admission."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT role, installed_head FROM resource_custody "
                "WHERE generation = ?",
                (generation,),
            ).fetchone()
            if row is None:
                raise RuntimeStoreError("resource has no logical custody subject")
            return row
        finally:
            self._release(connection)

    def live_resources_for_ticket(self, ticket_id: str) -> tuple[ResourceSubject, ...]:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            rows = connection.execute(
                "SELECT r.* FROM resource_custody c INDEXED BY resource_custody_live "
                "CROSS JOIN resource_intent r ON r.generation = c.generation "
                "WHERE c.role != 'released' AND r.ticket_id = ?",
                (ticket_id,),
            ).fetchall()
            return tuple(self._resource_subject(connection, row) for row in rows)
        finally:
            self._release(connection)

    @staticmethod
    def _record_installation_intent(connection, resource, admission):
        pending = connection.execute(
            "SELECT attempt FROM workspace_installation WHERE generation = ? "
            "AND candidate IS NOT NULL AND settled = 0 ORDER BY rowid DESC LIMIT 1",
            (resource.generation,),
        ).fetchone()
        if pending is not None and pending[0] != resource.installation_attempt:
            raise RuntimeStoreError(
                "admitted native application must settle or receive exact disposition "
                "before another installation"
            )
        source = SQLiteRuntimeStore._admission(connection, resource.source_execution)
        row = connection.execute(
            "SELECT r.generation, c.latest_execution_id, c.closed, s.role "
            "FROM resource_intent r JOIN cycle c USING (cycle_id) "
            "JOIN resource_custody s USING (generation) WHERE c.cycle_id = ?",
            (source.cycle_id if source else None,),
        ).fetchone()
        expected_latest = (admission.execution_id if admission
                           else resource.source_execution)
        if (row != (resource.generation, expected_latest, 0, 'current')
                or source.ticket_id != resource.ticket_id
                or not resource.installation_attempt or not resource.source_checkpoint
                or not resource.transfer_origin):
            raise RuntimeStoreError("installation requires exact live cycle permission")
        assignment = resource.reservation
        control = admission.admitted_control if admission else assignment.control
        spec = admission.admitted_spec_blob if admission else assignment.spec_blob
        values = (resource.installation_attempt, resource.generation,
                  resource.source_execution, resource.execution_id,
                  resource.effective_base, control, spec, resource.transfer_origin,
                  resource.source_checkpoint)
        existing = connection.execute(
            "SELECT attempt, generation, source_execution, execution_id, target, "
            "control, spec_blob, origin, checkpoint FROM workspace_installation "
            "WHERE attempt = ?", (resource.installation_attempt,),
        ).fetchone()
        if existing is None:
            connection.execute(
                "INSERT INTO workspace_installation (attempt, generation, "
                "source_execution, execution_id, target, control, spec_blob, origin, "
                "checkpoint) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", values,
            )
        elif existing != values:
            raise RuntimeStoreError("installation intent replay differs")

    def installation(
        self, attempt: str, *, current: bool = False,
    ) -> tuple[str | None, bool, bool]:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            scope = (
                "AND EXISTS (SELECT 1 FROM resource_intent r "
                "JOIN cycle c USING (cycle_id) "
                "JOIN resource_custody s USING (generation) "
                "WHERE r.generation = i.generation AND c.closed = 0 "
                "AND s.role = 'current' "
                "AND c.latest_execution_id IN (i.source_execution, i.execution_id)) "
                "AND i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
                "WHERE n.generation = i.generation)" if current else ""
            )
            row = connection.execute(
                "SELECT candidate, applied, settled "
                "FROM workspace_installation i "
                f"WHERE attempt = ? {scope}", (attempt,),
            ).fetchone()
            if row is None:
                raise RuntimeStoreError(
                    "workspace installation permission is superseded or missing"
                    if current else "missing workspace installation attempt"
                )
            return row[0], bool(row[1]), bool(row[2])
        finally:
            self._release(connection)

    def pending_installation(self, generation: str) -> bool:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT i.settled FROM workspace_installation i "
                "JOIN resource_custody s USING (generation) "
                "WHERE i.generation = ? AND s.role != 'released' "
                "ORDER BY i.rowid DESC LIMIT 1", (generation,),
            ).fetchone()
            return row is not None and not row[0]
        finally:
            self._release(connection)

    def pending_application(self, generation: str) -> PendingApplication | None:
        """Latest admitted, unsettled effect; this grants no disposal permission."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT attempt, source_execution, checkpoint, candidate, execution_id "
                "FROM workspace_installation WHERE generation = ? "
                "AND rowid = (SELECT max(rowid) FROM workspace_installation "
                "WHERE generation = ?) AND candidate IS NOT NULL AND settled = 0",
                (generation, generation),
            ).fetchone()
            return PendingApplication(*row) if row is not None else None
        finally:
            self._release(connection)

    def reserve_blackboard_budget(self, execution_id: str, ticket_id: str) -> bool:
        """Commit one grant before any response or note effect, never replay a grant.

        Called only by the owner after independent socket/worker authorization.
        A failed or unknown commit grants nothing to this channel. Reopen observes
        either rollback (no response was permitted) or a spent immutable row.
        """
        connection = None
        exceptional = True
        try:
            connection = self._acquire(read_only=False)
            self._validate_connection(connection)
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT s.payload FROM runtime_state s, execution e "
                "JOIN cycle c USING (cycle_id) WHERE s.id = 1 "
                "AND e.execution_id = ? AND c.ticket_id = ? "
                "AND c.latest_execution_id = e.execution_id AND c.closed = 0",
                (execution_id, ticket_id),
            ).fetchone()
            state = json.loads(row[0]) if row is not None else None
            if (not isinstance(state, dict) or state.get("phase") != "agent_running"
                    or state.get("execution_id") != execution_id):
                raise RuntimeStoreError("blackboard execution is not current")
            if connection.execute(
                "SELECT 1 FROM blackboard_budget WHERE execution_id = ?",
                (execution_id,),
            ).fetchone() is not None:
                connection.rollback()
                exceptional = False
                return False
            connection.execute(
                "INSERT INTO blackboard_budget (execution_id) VALUES (?)",
                (execution_id,),
            )
            self._commit(connection)
            exceptional = False
            return True
        except Exception as error:
            if connection is not None:
                try:
                    connection.rollback()
                except sqlite3.Error:
                    pass  # A lost connection still cannot authorize a response.
            raise RuntimeStoreError("blackboard budget unavailable") from error
        finally:
            if connection is not None:
                try:
                    self._release(connection, exceptional=exceptional)
                except sqlite3.Error as error:
                    raise RuntimeStoreError("blackboard budget unavailable") from error

    @contextmanager
    def _blackboard_connection(self, *, read_only: bool):
        """Use the owner's database; failures stay inside the optional tool."""
        connection = None
        try:
            connection = self._connect(read_only=read_only)
            self._validate_schema(connection)
            if not read_only:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
        except BlackboardError:
            raise
        except Exception as error:
            raise BlackboardError("UNAVAILABLE") from error
        finally:
            if connection is not None:
                try:
                    # Also rolls back a save whose commit failed or was unknown.
                    connection.close()
                except sqlite3.Error as error:
                    raise BlackboardError("UNAVAILABLE") from error

    def save_blackboard_note(
        self, ticket: str, execution: str, title: str, content: str, format: str,
    ) -> dict:
        raw = _validate(title, content, format)
        digest = hashlib.sha256(raw).hexdigest()
        with self._blackboard_connection(read_only=False) as connection:
            if connection.execute(
                "SELECT 1 FROM execution e JOIN cycle c USING (cycle_id) "
                "WHERE e.execution_id = ? AND c.ticket_id = ?", (execution, ticket),
            ).fetchone() is None:
                raise BlackboardError("UNAVAILABLE")
            duplicate = connection.execute(
                "SELECT id FROM blackboard_note WHERE ticket_id = ? AND sha256 = ? "
                "AND title = ? AND format = ? AND content = ? LIMIT 1",
                (ticket, digest, title, format, content),
            ).fetchone()
            if duplicate is not None:
                return {"status": "OK", "id": duplicate[0], "duplicate": True}
            count, used = connection.execute(
                "SELECT count(*), COALESCE(sum(byte_length), 0) "
                "FROM blackboard_note WHERE ticket_id = ?", (ticket,),
            ).fetchone()
            if count >= ENTRY_COUNT or used + len(raw) > TICKET_BYTES:
                raise BlackboardError("LIMIT_EXCEEDED")
            note_id = secrets.token_hex(16)
            connection.execute(
                "INSERT INTO blackboard_note (id, ticket_id, title, format, content, "
                "sha256, creation_order, creator_execution, cursor_key) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (note_id, ticket, title, format, content, digest, count + 1,
                 execution, secrets.token_hex(16)),
            )
            self._commit(connection)
            return {"status": "OK", "id": note_id, "duplicate": False}

    def list_blackboard_notes(self, ticket: str, *, before: int) -> tuple[Note, ...]:
        with self._blackboard_connection(read_only=True) as connection:
            rows = connection.execute(
                "SELECT id, title, format, byte_length, sha256, creation_order, "
                "creator_execution, cursor_key FROM blackboard_note "
                "WHERE ticket_id = ? AND creation_order < ? "
                "ORDER BY creation_order DESC LIMIT ?", (ticket, before, ENTRY_COUNT),
            ).fetchall()
            return tuple(Note(*row) for row in rows)

    def blackboard_note(
        self, ticket: str, note_id: str, *, metadata: bool = False,
    ) -> Note | None:
        with self._blackboard_connection(read_only=True) as connection:
            row = connection.execute(
                "SELECT id, title, format, byte_length, sha256, creation_order, "
                "creator_execution, cursor_key" + ("" if metadata else ", content")
                + " FROM blackboard_note WHERE id = ? AND ticket_id = ?",
                (note_id, ticket),
            ).fetchone()
            if row is None:
                return None
            note = Note(*row)
            if not metadata and (
                len(note.content.encode("utf-8")) > ENTRY_BYTES
                or hashlib.sha256(note.content.encode()).hexdigest() != note.sha256
            ):
                raise BlackboardError("INTEGRITY_ERROR")
            return note

    def worker_admitted(self, execution_id: str) -> bool:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT EXISTS (SELECT 1 FROM worker_attempt w "
                "WHERE w.execution_id = a.execution_id) "
                "FROM execution a WHERE a.execution_id = ?",
                (execution_id,),
            ).fetchone()
            if row is None:
                raise RuntimeStoreError("worker admission has no execution permission")
            return bool(row[0])
        finally:
            self._release(connection)

    def workspace_head_sources(
        self, execution_id: str,
    ) -> tuple[tuple[str, str | None], ...]:
        """Select prior effect producers, not a chain of custody predecessors.

        Admissions in a cycle are serialized. Unlaunched ordinary admissions
        produce no head evidence and need no journal or resource reconstruction.
        """
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return tuple(connection.execute(
                "SELECT e.execution_id, CASE WHEN i.settled = 1 THEN i.candidate "
                "ELSE i.checkpoint END FROM execution e "
                "JOIN execution a ON a.cycle_id = e.cycle_id "
                "LEFT JOIN workspace_installation i ON i.execution_id = e.execution_id "
                "WHERE a.execution_id = ? AND e.rowid < a.rowid "
                "AND (i.attempt IS NOT NULL OR EXISTS (SELECT 1 "
                "FROM worker_attempt w "
                "WHERE w.execution_id = e.execution_id)) "
                "ORDER BY e.rowid DESC", (execution_id,),
            ).fetchall())
        finally:
            self._release(connection)

    def worker_attempt(self, execution_id: str) -> WorkerAttempt | None:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return read_attempt(connection, execution_id)
        finally:
            self._release(connection)

    def worker_interruption(self, execution_id: str, attempt: int | None = None):
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return read_interruption(connection, execution_id, attempt)
        finally:
            self._release(connection)

    def worker_started(self, execution_id: str) -> bool:
        """Exact native history, independent of pending/running coordinator phase."""
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return bool(connection.execute(
                "SELECT EXISTS (SELECT 1 FROM worker_attempt WHERE execution_id = ? "
                "AND (state IN ('identified', 'retired', 'fast-exit') "
                "OR boundary_inode IS NOT NULL))", (execution_id,),
            ).fetchone()[0])
        finally:
            self._release(connection)

    def no_start_eligibility(self, state):
        from devlegate.worker_attempt import no_start_eligibility

        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN")
            return no_start_eligibility(connection, state)
        finally:
            self._release(connection)

    @contextmanager
    def pin_facts(self, *, read_only=False):
        """Share one schema validation and connection for a bounded pin operation."""
        connection = self._acquire(read_only=read_only)
        exceptional = True
        try:
            self._validate_connection(connection)
            def subject(execution, installation):
                return (self._operation_subject(connection, installation)
                        if installation else
                        self._execution_subject(connection, execution))

            yield PinFacts(connection, self._commit, subject)
            exceptional = False
        except (sqlite3.Error, PinError) as error:
            connection.rollback()
            raise RuntimeStoreError(f"cannot prove pin effect: {error}") from error
        finally:
            self._release(connection, exceptional=exceptional)

    def worker_stall(self, execution_id: str, attempt: int) -> WorkerStall | None:
        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            return read_stall(connection, execution_id, attempt)
        finally:
            self._release(connection)

    def admit_worker_attempt(
        self, state: dict[str, object], admission: WorkerAttempt, *,
        expected_revision: str,
    ) -> None:
        self._replace(state, expected_revision=expected_revision,
                      worker_admission=admission)

    def identify_worker_attempt(
        self, admission: WorkerAttempt, identity, *, expected_revision: str,
    ) -> WorkerAttempt:
        return self._worker_effect(identify_attempt, admission, identity,
                                   expected_revision=expected_revision)

    def advance_worker_attempt(
        self, before: WorkerAttempt, after: WorkerAttempt, *, expected_revision: str,
    ) -> None:
        self._worker_effect(advance_attempt, before, after,
                            expected_revision=expected_revision)

    def record_worker_stall(self, stall: WorkerStall) -> None:
        self._worker_effect(record_stall, stall)

    def _worker_effect(self, effect, *args, **kwargs):
        connection = self._acquire(read_only=False)
        exceptional = True
        try:
            self._validate_connection(connection)
            result = effect(connection, *args, **kwargs)
            self._commit(connection)
            exceptional = False
            return result
        except (sqlite3.Error, WorkerAttemptError) as error:
            connection.rollback()
            raise RuntimeStoreError(f"cannot record worker effect: {error}") from error
        finally:
            self._release(connection, exceptional=exceptional)

    def record_installation(
        self, attempt: str, candidate: str, *, applied: bool,
        expected_revision: str, settled: bool = False, application=None,
    ) -> None:
        with self._connection(read_only=False) as connection:
            self._validate_connection(connection)
            connection.execute("BEGIN IMMEDIATE")
            revision = connection.execute(
                "SELECT revision FROM runtime_state WHERE id = 1",
            ).fetchone()
            if revision is None or expected_revision != f"sqlite:{revision[0]}":
                raise RuntimeStoreError(
                    "owner revision changed before installation effect"
                )
            row = connection.execute(
                "SELECT i.candidate, i.applied, i.settled "
                "FROM workspace_installation i "
                "JOIN resource_intent r USING (generation) "
                "JOIN cycle c USING (cycle_id) "
                "JOIN resource_custody s USING (generation) WHERE i.attempt = ? "
                "AND c.closed = 0 AND s.role = 'current' "
                "AND c.latest_execution_id IN (i.source_execution, i.execution_id) "
                "AND i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
                "WHERE n.generation = i.generation)",
                (attempt,),
            ).fetchone()
            if (row is None or row[0] not in {None, candidate}
                    or row[1] > applied or row[2] > settled):
                raise RuntimeStoreError(
                    "installation effect permission or replay differs"
                )
            if application is not None:
                if row[0] is not None:
                    existing = connection.execute(
                        "SELECT path, source_commit, target_object, "
                        "application_policy, effect "
                        "FROM workspace_dependency WHERE attempt = ? ORDER BY path",
                        (attempt,),
                    ).fetchall()
                    expected = [(fact.path, fact.before, fact.after,
                                 fact.policy, fact.effect)
                                for fact in application.dependencies]
                    if [tuple(fact) for fact in existing] != expected:
                        raise RuntimeStoreError(
                            "dependency application identity differs",
                        )
                connection.execute(
                    "UPDATE workspace_installation SET application_policy = ?, "
                    "candidate = ?, applied = ?, settled = ? "
                    "WHERE attempt = ?",
                    (application.policy, candidate, applied, settled, attempt),
                )
                for dependency in application.dependencies:
                    values = (dependency.before, dependency.after, dependency.policy,
                              dependency.effect)
                    old = connection.execute(
                        "SELECT source_commit, target_object, "
                        "application_policy, effect "
                        "FROM workspace_dependency WHERE attempt = ? AND path = ?",
                        (attempt, dependency.path),
                    ).fetchone()
                    if old is None:
                        connection.execute(
                            "INSERT INTO workspace_dependency "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (attempt, dependency.path, *values),
                        )
                    elif tuple(old) != values:
                        raise RuntimeStoreError(
                            "dependency application identity differs",
                        )
            else:
                connection.execute(
                    "UPDATE workspace_installation SET candidate = ?, applied = ?, "
                    "settled = ? WHERE attempt = ?",
                    (candidate, applied, settled, attempt),
                )
            self._commit(connection)

    def installation_application(self, attempt: str):
        from devlegate.workspace_application import (
            ApplicationIdentity,
            DependencyIdentity,
        )

        connection = self._acquire(read_only=True)
        try:
            self._validate_connection(connection)
            row = connection.execute(
                "SELECT application_policy FROM workspace_installation "
                "WHERE attempt = ?", (attempt,),
            ).fetchone()
            if row is None or row[0] is None:
                raise RuntimeStoreError("native application admission is missing")
            dependencies = connection.execute(
                "SELECT path, source_commit, target_object, application_policy, effect "
                "FROM workspace_dependency WHERE attempt = ? ORDER BY path", (attempt,),
            ).fetchall()
            return ApplicationIdentity(row[0], tuple(DependencyIdentity(*fact)
                                                    for fact in dependencies))
        finally:
            self._release(connection)

    def retire_custody(
        self, generation: str, *, execution_id: str, settled: bool,
        expected_revision: str,
    ) -> None:
        """Retain retirement authority until independently admitted effects settle."""
        connection = self._acquire(read_only=False)
        exceptional = True
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN IMMEDIATE")
            revision = connection.execute(
                "SELECT revision FROM runtime_state WHERE id = 1",
            ).fetchone()
            if revision is None or expected_revision != f"sqlite:{revision[0]}":
                raise RuntimeStoreError(
                    "runtime state generation changed before retirement"
                )
            permission = connection.execute(
                "SELECT c.latest_execution_id FROM resource_intent r "
                "JOIN cycle c USING (cycle_id) JOIN execution e USING (cycle_id) "
                "WHERE r.generation = ? AND e.execution_id = ?",
                (generation, execution_id),
            ).fetchone()
            if permission != (execution_id,):
                payload = connection.execute(
                    "SELECT payload FROM runtime_state WHERE id = 1",
                ).fetchone()
                reset = ((json.loads(payload[0]).get("ticket_reset") or {})
                         if payload else {})
                if (permission is None or reset.get("binding") != generation
                        or reset.get("binding_execution") != execution_id
                        or permission != (reset.get("cycle_execution_id"),)):
                    raise RuntimeStoreError(
                        "retirement requires exact execution "
                        "or admitted disposal permission"
                    )
            role = connection.execute(
                "SELECT role FROM resource_custody WHERE generation = ?", (generation,),
            ).fetchone()
            if role == ('current',):
                connection.execute(
                    "UPDATE resource_custody SET role = 'retiring' "
                    "WHERE generation = ?",
                    (generation,),
                )
            elif role != ('retiring',):
                raise RuntimeStoreError(
                    "resource retirement requires exact current custody"
                )
            if settled:
                connection.execute(
                    "UPDATE resource_custody SET role = 'released' "
                    "WHERE generation = ?",
                    (generation,),
                )
            self._commit(connection)
            exceptional = False
        except sqlite3.Error as error:
            connection.rollback()
            raise RuntimeStoreError(
                f"cannot retire resource custody: {error}"
            ) from error
        finally:
            self._release(connection, exceptional=exceptional)

    def settle_custody(
        self, generation: str, head: str, *,
        expected_revision: str,
    ) -> None:
        """Commit native first materialization of the cycle workspace.

        Git effects precede this transaction. A lost acknowledgement is replayed
        by reading this exact subject, not by repeating filesystem effects.
        """
        connection = self._acquire(read_only=False)
        exceptional = True
        try:
            self._validate_connection(connection)
            connection.execute("BEGIN IMMEDIATE")
            revision = connection.execute(
                "SELECT revision FROM runtime_state WHERE id = 1",
            ).fetchone()
            if revision is None or expected_revision != f"sqlite:{revision[0]}":
                raise RuntimeStoreError(
                    "runtime state generation changed before custody commit"
                )
            row = connection.execute(
                "SELECT c.role, c.installed_head "
                "FROM resource_custody c "
                "WHERE generation = ?", (generation,),
            ).fetchone()
            if row == ('current', head):
                connection.rollback()
                exceptional = False
                return
            if row != ('preparing', None):
                raise RuntimeStoreError(
                    "resource custody settlement precondition differs"
                )
            connection.execute(
                "UPDATE resource_custody SET role = 'current', installed_head = ? "
                "WHERE generation = ?", (head, generation),
            )
            self._commit(connection)
            exceptional = False
        except sqlite3.Error as error:
            connection.rollback()
            raise RuntimeStoreError(
                f"cannot settle resource custody: {error}"
            ) from error
        finally:
            self._release(connection, exceptional=exceptional)

    @staticmethod
    def _link_resource(
        connection: sqlite3.Connection, state: dict[str, object],
        admission: AdmissionRequest,
    ) -> None:
        row = connection.execute(
            "SELECT r.generation, r.ticket_id, r.effective_base, c.role "
            "FROM resource_intent r JOIN resource_custody c USING (generation) "
            "JOIN execution e USING (cycle_id) WHERE e.execution_id = ?",
            (admission.execution_id,),
        ).fetchone()
        if row is None:
            raise RuntimeStoreError(
                "execution admission requires resource authorization"
            )
        generation, ticket_id, base, role = row
        operation = connection.execute(
            "SELECT i.target, i.control, i.spec_blob, "
            "i.rowid = (SELECT max(n.rowid) FROM workspace_installation n "
            "WHERE n.generation = i.generation) "
            "FROM workspace_installation i WHERE i.execution_id = ?",
            (admission.execution_id,),
        ).fetchone()
        if operation is not None:
            base = operation[0]
            if operation[1:] != (admission.admitted_control,
                                 admission.admitted_spec_blob, 1):
                raise RuntimeStoreError("installation admission identity differs")
        elif admission.cycle_id is not None:
            base = connection.execute(
                "SELECT COALESCE(p.admitted_base, e.admitted_base) "
                "FROM execution e LEFT JOIN execution p "
                "ON p.execution_id = e.predecessor_id WHERE e.execution_id = ?",
                (admission.execution_id,),
            ).fetchone()[0]
        if (state.get("execution_resource_generation") != generation
                or ticket_id != admission.ticket_id or base != admission.admitted_base
                or role not in {"preparing", "current"}):
            raise RuntimeStoreError(
                "resource admission differs from coordinator generation"
            )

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
