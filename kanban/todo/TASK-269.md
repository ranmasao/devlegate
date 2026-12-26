---
"type": "devlegate.ticket"
"title": "Preserve exact UTF-8 execution report bytes during storage and inspection"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 BYTES / D002. execution_result.py:525–552 at anchor reads text then re-encodes for digest verification, normalizing CR/CRLF. A10 traces orphan reuse, read/list, committed log follow and inspection; recheck all actual callers.

## Requirements
Digest and validate the exact stored bytes. Write Markdown in binary UTF-8 where required; use existing binary Git observation for the exact report blob only, not general codec redesign. Decode for presentation only after validation. Preserve report identity, JSON-last ordering, atomic publication, independent committed evidence, symlink/foreign refusal. Do not rewrite historical files, normalize digests or weaken matching.

## Acceptance
Test LF, CRLF, CR and non-ASCII across local writer, orphan replay, read/list and committed log/inspection, including controlled checkout filters. Reject changed bytes, wrong identity, symlink and malformed report. Preserve original digest and no extra Git request on unchanged successful read. Run affected focused tests, lint and cumulative diff check; hosted exact CI reviewer-owned.
