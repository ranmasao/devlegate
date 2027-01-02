---
"type": "devlegate.ticket"
"title": "Expose bounded telemetry through existing inspect views"
"depends_on": ["TASK-214","TASK-281","TASK-293","TASK-294","TASK-295","TASK-296"]
---

## Milestone
OpenCode adapter epic, 0.5.8. Separate read-only operator presentation of collected telemetry.

## Goal
Make measured worker statistics available through a distinct telemetry inspection domain without direct SQL or log analysis, and keep normal status concise.

## Context
Telemetry is optional local operational evidence independent of canonical reports and owner authority. Current execution/ticket inspection observes committed facts; service request inspection is an exact read-only lookup. Existing human renderers use responsive tables. Preserve these boundaries; no external Lab dependency.

## Required behavior
- Add a distinct positional telemetry inspection domain with `devlegate inspect telemetry execution ID` and `devlegate inspect telemetry ticket ID`. The selector order is `inspect telemetry <scope> [identity]`, not an option on the canonical object inspections. Execution view gives exact execution totals and separately attributed native attempts (time, model/provider, session where available, steps, tool counts/status/time, token categories), including current/failed/resumed attempts without a committed report if exact local identity is proved; never synthesize or substitute a canonical report. Ticket view aggregates its observed executions/attempts, separates retry/reopen history and coverage, and does not conflate active and historical identity. Use existing read-only evidence and store methods, no new owner work.
- Add `devlegate inspect telemetry service` (no identity argument) for bounded local-project aggregate/recent attempt summary. It is separate from the existing `inspect service --request-id R` and canonical object views; do not add `--telemetry` flags or alternative argument orders. No roster, dashboard, arbitrary query DSL, cross-project or cross-host aggregation. Show observed counts/time/token categories by actual available model/provider and incomplete coverage. Use bounded pages/limits for detailed attempts/steps and service history as necessary with clear continuation or explicit partial status; never silently truncate or expose an unbounded payload. Preserve exact request inspection semantics.
- JSON/YAML return typed attributed telemetry, with missing/partial/unavailable separate from zero; human output uses existing responsive tables, abbreviated IDs with exact machine IDs, concise totals and useful details, no raw JSON maps. No default status expansion or changes to default inspection semantics/exit behavior. Telemetry unavailability is explicit, never a substitute for or blocker of ordinary committed inspection. A live local observation is not a report, workflow status or execution authorization. Read-only SQLite access must not initialize a missing DB, mutate state or acquire owner mutation locks. Keep existing IPC limits and observation independence; avoid duplicate loads.

## Acceptance criteria
Operator can inspect exact execution, ticket history totals and local service totals using the three telemetry scope views; machine and human data agree, partial observations remain truthful and no unrelated workspace/service changes occur. Ordinary inspect/status outputs and semantics unchanged. No new dependency on external software.

## Required regressions
Disposable telemetry DB with multiple attempts across two tickets, ongoing/failed/resumed attempts and missing fields; verify correct exact execution and ticket aggregation, service scope and bounded results, active execution without report with explicit separate local evidence, missing/busy/malformed DB, read-only/no initialization, independent IPC while owner busy, malformed selectors/IDs, required scope and identity arity, rejected alternative order/--telemetry, and unchanged request inspection. Real CLI JSON/YAML and responsive human tables (narrow/wide). Document usage in docs/inspect.md, run focused output/IPC/store regressions, lint, cumulative check and independent hosted CI.
