---
"type": "devlegate.ticket"
"title": "Encapsulate hosted status read transaction in runtime store"
"depends_on": ["TASK-271"]
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 VIEW / D006; A07 R-00013. Engine published_status_payload opens private DB connection, checks tables/decodes payload and reads workflow graph, duplicating readiness/schema knowledge. TASK-271 initial schema atomicity first.

## Requirements
Move required SQL observation into one store-owned read snapshot producing attributed observations; compose separately locked owner progress truthfully. Preserve initializing, absent, stale, unavailable, pending delivery and graph freshness states; no global artificial revision, cache, second authority, new public status semantics or writes. TASK-250 separately owns presentation.

## Acceptance
Compare serialized observations before open, during fresh initialization, before graph, stale, malformed/unsupported, pending delivery and owner progress races. Confirm one read transaction snapshot and zero writes. Remove direct SQL/private connection dependency in selected status path, no extra native effects. Focused status/IPC/store tests, lint/cumulative check; exact hosted CI.
