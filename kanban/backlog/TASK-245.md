---
"type": "devlegate.ticket"
"title": "Suspend and safely resume execution on confirmed inference quota exhaustion"
"depends_on": ["TASK-285"]
---

## Milestone
OpenCode adapter epic, temporary provider allowance policy; 0.5.8. Implement after the exact same-execution/session continuation seam.

## Goal
Treat proven temporary allowance exhaustion as temporary resource unavailability, preserving work and preventing blind launches against the exhausted allowance.

## Context
TASK-281 terminal OpenCode APIError explicitly reported usage_limit_reached with a five-hour limit window and restoration time. Earlier OpenCode-hosted free allowance failures caused blind watchdog relaunches. The adapter and provider normalizer own trustworthy evidence, and separate continuation owns exact session/execution restoration. Definitive never-started launches, genuine incomplete claims, ordinary failure and unknown stall are different cases. Unknown-stall policy is a separate epic dependency.

## Required behavior
Consume only proven provider-normalized allowance exhaustion; persist minimal operational suspension in existing authoritative runtime state using exact execution and best-supported provider/allowance scope. Preserve the TODO/open cycle, execution/session/workspace, egress and feedback; no synthetic report, new execution, generic failure/no-start grant or report promotion. When reliable reset timestamp exists, schedule one controlled same-session attempt after it (wall-clock restoration hint with bounded recheck, owner remains available; no sleeping worker/owner). Unknown reset time -> hold for explicit scoped operator retry or verified configuration change not covered by exhaustion; no blind probes. Repeat confirmed exhaustion reinstates hold; restart with unchanged config cannot clear it; model change inside known shared allowance is not proof of restored quota. No fallback/model selection, account rotation, quota polling or circumvention. Retire old worker safely and use the exact continuation seam; if session unavailable, retain truthful blocked state rather than new conversation. A report already authoritatively accepted is settled before suspension/relaunch as applicable. Preserve non-LLM status/IPC, observation, accepted integration and other safe owner obligations when eligible. User-visible concise distinct status, reason and known/unknown reset condition; update machine and human status together with responsive existing renderers. No new queue/scheduler/journal, telemetry or migrations. Stop/restart/RESET and conflicting authority retain existing precedence.

## Acceptance criteria
Known exhaustion survives owner restart and cannot loop. Exactly one authorized attempt on restoration/explicit retry, same execution/session and retained WIP, repeated exhaustion safe. Unsupported/ambiguous provider evidence is not classified as quota; genuine failure/egress/containment contradictions remain truthful. Non-LLM functions and supported hosting remain usable.

## Required regressions
Sanitized supported terminal error shapes, mid-execution dirty WIP and before productive output, known reset with fake clock/no sleeping owner, restart before/after deadline, unknown restoration explicit retry, changed configuration and shared scope, repeated exhaustion, wrong session, stop/restart/RESET and uncertain native writes, report before terminal failure. Read-only machine/human status and IPC, no real provider requests. Focused tests, lint, cumulative check and independent hosted CI.
