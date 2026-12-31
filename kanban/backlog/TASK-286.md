---
"type": "devlegate.ticket"
"title": "Bound recovery of unknown worker stalls without inferring quota"
"depends_on": ["TASK-285"]
---

## Milestone
OpenCode adapter epic, separate deferred watchdog recovery policy.

## Goal
Prevent unbounded blind relaunch after repeated unknown stalls while preserving safe operator-controlled continuation.

## Context
Earlier OpenCode-hosted inference failures appeared as silent worker stalls and caused repeated fresh launches. Missing trustworthy terminal provider evidence is not proof of quota exhaustion. The exact continuation seam and allowance policy are distinct.

## Required behavior
Rebaseline existing watchdog and native attempt evidence. Propose a small bounded consecutive no-progress recovery policy for curator approval, defining progress/reset conditions, exact subject/budget, explicit retry semantics, process retirement and restart persistence. Separate unknown stalls from known provider exhaustion, semantic incomplete and definitive no-start; no synthetic classification. Implement only the approved bounded policy using existing owner and SQLite state, current continuation when exact session is known and valid; unknown identity remains truthfully held, no blind new conversation. Preserve non-LLM operations, lifecycle priority and safety authority. No provider requests, new scheduler/journal, migrations or general model routing.

## Acceptance criteria
After the approved finite budget, no unattended relaunch until an authorized safe decision; exact progress clears only the applicable budget. Known exhausted provider and ordinary worker errors stay distinct.

## Required regressions
Deterministic inert repeated stall and progress, restart before/after threshold, exact manual continuation, unknown/mismatched session, forced lifecycle/RESET and uncertain retirement; existing watchdog and known provider quota behaviors unaffected. Focused checks, lint, cumulative check, independent hosted CI.


## A12 amendment — 2026-12-31
A12's no-network OpenCode 1.19.5 loopback test returned Retry-After: 3600 with no JSONL or exit during 25s of observation; no real hosted long-header sample is known. TASK-245 is terminal-event-only and intentionally does not solve this in-process silent wait. Distinguish waiting from proved terminal quota where supported; absent evidence stays unknown, never synthesize allowance or a reset deadline. Bound blind relaunches through the existing watchdog/recovery path; re-use exact session only with TASK-285's authority and preserve report/owner/retirement boundaries. No new scheduler. Remains backlog pending policy and evidence.
