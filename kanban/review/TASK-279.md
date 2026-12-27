---
"type": "devlegate.ticket"
"title": "Make worker report tool acknowledgement locally truthful"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

Small independent slice from TASK-244. The Big Pickle incident produced locally displayed devlegate_report accepted despite authoritative egress refusal on string-valued remaining/questions. Rebaseline actual generated/static tool and event contract.

## Requirements
The tool-local response must distinguish submission/local validation from authoritative Devlegate acceptance. Provide truthful actionable local feedback if actual adapter receives invalid argument shape; keep strict Python parser, one valid claim, duplicate rejection and actual worker/abandonment report semantics. No permissive normalization, no retry/transport redesign, no durable telemetry, no second authority. TASK-244 retains investigation of session-local correction protocol and its explicit approval gate.

## Acceptance
Disposable supported harness/tool fixture or equivalent actual boundary with inert input, true list vs malformed/string/null/missing values and valid claim; no local message falsely implies authoritative success. Verify existing egress rejection and report retention unchanged, applicable focused tests/lint/cumulative check. No paid model requests; report reproduction limitations if actual event source unavailable.
