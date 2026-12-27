---
"type": "devlegate.ticket"
"title": "Make restart failure diagnostics readable offline"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 DIAG / D001. daemon.ServiceHost.run.record_failure emits restart (baseline daemon.py:303–318); service_diagnostics.py:51–118 independently restricts reading to startup/runtime. This can hide an authentic failure offline even when the exact lifecycle receipt is correct. Current source was checked at the anchor.

## Requirements
Use one closed stage vocabulary in writer/construction and reader. Include restart. Validate types and reject unknown values, preserve existing v1 fields, public filtering, atomic write and independent lifecycle receipts. No changes to lifecycle transitions, status arbitration, manager or schema.

## Acceptance
Focused tests of diagnostics and daemon host: inject returning and raising re-exec failure, reopen locator offline after receipt, check the same public error from persisted diagnostic. Refuse unknown stage, wrong schema, bool PID and malformed JSON. Check existing startup/runtime cases. No extra files/writes on ordinary flow; show removed duplicated validation. Run focused tests, lint, cumulative diff check; reviewer-owned hosted exact CI. If already corrected, provide exact evidence and regression rather than unrelated edits.
