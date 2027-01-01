---
"type": "devlegate.ticket"
"title": "Suspend and safely resume execution on confirmed inference quota exhaustion"
"depends_on": ["TASK-285"]
---

## Milestone
OpenCode adapter epic, temporary provider allowance policy; 0.5.8. Uses TASK-285's schema and exact continuation seam; no further schema increment. A12 audit product 452b7150, control b0be2558.

## Goal
Hold an already-started execution after confirmed **terminal** allowance exhaustion, then authorize one exact same-session continuation when due or by scoped explicit retry. A silent in-process wait is not a terminal event and is out of scope (TASK-286).

## Context
TASK-281 reported explicit OpenAI usage_limit_reached/429 and reset hints. A12 local OpenCode 1.19.5 loopback demonstrated terminal 429 and short retry, plus a 3600s Retry-After producing no JSONL or exit in 25s. Actual hosted long-header occurrence is unproved. Current normalizer requires explicit type and reset hint for TEMPORARY_ALLOWANCE; missing reset is UNKNOWN/allowance-without-reset. That made the previous unknown-reset hold unreachable.

## Required behavior
- Extend the existing provider normalizer only for supported exact attributed terminal OpenAI APIError HTTP 429 with explicit trustworthy usage_limit_reached type: confirmed exhaustion and known reset are independent facts. Preserve current known-reset temporary allowance classification; explicitly represent confirmed exhaustion with unknown restoration, not guessed temporary duration. Malformed/ambiguous optional body, unsupported hosted/provider route, generic 429, unknown error or silence still cannot establish exhausted allowance. Do not conflate hard quota/auth with temporary. No new provider policy layer.
- Use the immutable TASK-285 per-attempt interruption record (allowance-exhausted, observed time, optional reset) at the same first durable return transaction, common admission/retirement/egress/START proof, same actual execution/cycle/workspace/session. Reuse held singleton and existing one-shot grant, not a quota registry/counter/new queue. Any report invocation forbids continuation under TASK-285; ordinary settlement preserves conclusion and WIP. No fallback/model selection, account rotation, polling or external requests. In-process silent waits are explicitly handled only by existing watchdog until separate TASK-286 correction; do not claim all blind relaunches are solved.
- Derive due from reliable normalized reset hint (absolute Unix seconds/relative seconds anchored to observation, not restart). If both trustworthy, never launch before either; validate representability and ambiguity, unknown if unusable. For stale/past or immediate hints, due must be at least 60s after observation; use bounded interruptible service wait/recheck, no sleep in owner/worker or rapid loop. Unknown reset -> hold until explicit scoped retry; restart or configuration/model change alone never releases hold. Each reached valid deadline or accepted explicit retry yields one normal admitted continuation, repeated exhaustion writes a new fact/due. No auto-launch while retirement unknown or force-stop manual barrier active. Existing restart (incl. forced during hold) retains due/subject, RESET wins, conflicting amendment/abandonment reports blockers with existing exits. If exact session unavailable, existing ordinary failure preserving WIP and explicit retry, no silent fresh conversation.
- No schema increment/migration, telemetry authority, new scheduler/module/journal or persistent allowance-scope registry. The bound execution is the suspension subject at current one-slot topology. Preserve safe owner operations/IPC and concise distinct machine/human status with reason, known/unknown restoration and blockers. No routine evidence dump.

## Acceptance criteria
Known/unknown confirmed exhaustion survives owner restart and configuration change, no rapid loop or blind probe. Once due or explicitly authorized, exactly one new native attempt in the same execution/session with retained WIP via TASK-285. Unknown/unsupported error cannot become quota; missing session/egress/retirement contradictions retain existing failure/refusal. No new schema.

## Required regressions (A12)
Extend existing normalizer/real JSONL witnesses for supported explicit exhaustion without reset, valid hint, unsupported/malformed/generic throttle/hard quota. Fake clock future absolute, relative, stale/past (60s floor), restart/repeated exhaustion, unknown restoration explicit single retry, config change/force lifecycle does not clear hold, machine/human status agree without effects. Reuse integrated TASK-285 native/egress/recovery/retirement/RESET/IPC and live exact-session witnesses; do not duplicate crash matrices. Focused checks, lint, cumulative check, hosted exact-checkpoint CI. No provider calls.
