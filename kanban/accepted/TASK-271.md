---
"type": "devlegate.ticket"
"title": "Create fresh runtime SQLite schema atomically"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 SCHEMA / D006. A09 process-interruption fixture exposed committed prefixes of fresh version-zero DDL. Current runtime_store.py:886–910, 945–983 retains initialization paths; schema 21 adds pin relation, so rebaseline complete declaration list and actual transaction ownership.

## Requirements
For a genuinely fresh database, use one explicit transaction covering emptiness recheck, all runtime DDL, stamp, validation and commit. Review all initializer/probe/replacement/supervision callers, nested transaction semantics and competing opens first. WAL setup remains outside inappropriate transactions. No change to existing data, no production migration, rescue or repair of occupied version-zero/foreign/corrupt/unsupported DB. Preserve current refusal and read-only initialization diagnostics. No unrelated workflow DDL conversion.

## Acceptance
Disposable process exit at declaration/stamp/commit cuts: independent reopen sees empty or complete current exact schema, never committed intermediate prefix. Real competing creators, occupied v0 pre-seeded partial schema, unsupported/corrupt refusal, existing valid DB, read-only observation during initialization. Measure schema commits and owner later transaction unaffected. Focused tests, lint, cumulative check and exact hosted CI.
