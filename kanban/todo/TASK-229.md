---
"type": "devlegate.ticket"
"title": "G0-C2: establish minimal cycle endpoint attribution and ref retention"
"depends_on": ["TASK-219", "TASK-220"]
---

## Milestone
TASK-213 / G0-C2 — retention and historical source evidence selection.

## Goal
Determine the minimal required live roots and immutable per-cycle endpoint attribution, with safe conditional retirement after consumers release.

## Context
Selected retention: ACCEPTED retains needed candidate/workspace/evidence for integration/revalidation/recovery; DONE retires owned workspace, unnecessary local technical roots and candidate refs/settled operation metadata after all applicable consumers release. Keep immutable reports/reviews and each completed cycle's CYCLE_BASE/CYCLE_RESULT across REOPEN; use normal product ancestry where sufficient, no mandatory intermediate archive or Git GC control. A1 showed independent pin survives GC, no physical witness. B1 tree IDs require reachability while used; B2/H=A and already-present integration have separate attribution. Publication contract selected immutable candidate refs; detailed effect proof TASK-228 is independent. Diagnostic export explicit and temporary, never authority.

## Required behavior
- Trace current actual history/retention consumers (ticket_cycle.py, change_revisions.py/change_explorer.py, inspection.py, runtime.py accepted integration/cleanup/drop/reset, abandonment_refs.py, resource_binding.py, tools/ticket_source.py); distinguish active recovery/pending effects, review/validation, packaging/historical attribution and inspection export. Give minimal roots and record fields/lifetimes for each, what disappears, what remains, when historical content is honestly unavailable.
- Use small disposable real Git repositories and SQLite/immutable control-like records where useful. Demonstrate two completed/reopened cycles with intervening unrelated canonical product changes, exact BASE/RESULT of each including zero-delta and already-present forward advance, candidate/technical roots while needed, release conditional ref deletion after settlement and applicable consumers, preserve still-required independent roots/inspection; prove reachability using ordinary ancestry and maintenance only for discriminating cases. Do not repeat A1 pin/GC primitive proof. Missing object/unsupported non-linear rewrite or ambiguous retirement must not fabricate endpoint/content or older fallback. Distinguish report attribution from current resource authority. No permanent pins simply because reports mention intermediate objects.
- Propose minimal control attribution representation and operational cleanup order/replay at meaningful cuts (workspace/ref/remote/metadata) with exact consumers and safety, actual representative counts and bounded cost; no new archive, configurable retention, forced GC, historical rewrite or diagnostic export implementation.

Research only, actual admitted product. Disposable repositories/SQLite and external bare remotes as applicable, outside assigned product workspace. Trust documented primitives; test Devlegate's use and discriminating assumptions. No production/test/config/managed state/control changes, retained harness, migration, new owner, service or framework. Complete substantive deliverable in structured devlegate_report report field, not conversational output. Provide exact reproducible commands, results, limitations/UNKNOWN and source locations. No repeat of A/B experiments, no full local suite: relevant focused checks, ./dev lint and git diff --check; exact-checkpoint hosted CI. Zero delta valid. No implementation authorization.

## Acceptance criteria
Concrete per-cycle endpoint and retention model with real Git evidence, consumer map and exact cleanup/replay boundaries; unsupported/exceptional cases explicit. No arbitrary retention or missing consumer.

## Required regressions
1. Reopen, external product advance, H=A and already-present outcomes retain correct per-cycle endpoints.
2. Needed live/inspection/recovery root retained; released root conditional retirement, missing/foreign/uncertain effect refusal; history does not grant live authority.
3. Source-grounded cost and focused checks/lint/diff/exact CI.

## Operational end state
Report only; Architect selects replacement with publication and integration findings.
