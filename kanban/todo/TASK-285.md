---
"type": "devlegate.ticket"
"title": "Continue the exact execution and OpenCode session after recoverable provider interruption"
"depends_on": ["TASK-281","TASK-246"]
---

## Milestone
OpenCode adapter epic, safe session continuation and transient communication recovery; 0.5.8.

## Goal
Resume an interrupted real worker in the same Devlegate execution, cycle, workspace generation and exact OpenCode session, instead of treating provider transport interruption as a fresh retry with a new conversation.

## Context
Two TASK-281 sessions kept the same worktree and cycle but had different execution/session IDs after a temporary usage limit. The second session spent 85 of 91 minutes running tests, including many previously successful tests. Existing worker attempt/retirement and owner recovery mechanisms must remain authoritative; a process that did run is not a never-started launch. Provider classification and session observation are separate integrated prerequisites.

## Required behavior
Bind the exact observed session identity to the admitted execution and generation in the existing authoritative store, with minimal durable continuation evidence, no second mutation owner or parallel recovery journal. Preserve a same-execution continuation path across owner/process restart. Retire/prove prior native launch/process/containment before new admission; a new distinct native launch attempt must remain within the same execution and retained workspace; do not reuse old launch grants/identity. Launch OpenCode against the exact saved session (supported explicit --session or equivalent, never newest-session --continue), with recreated scoped tools/config, safe context and existing strict report contract. Verify identity and continuation availability, refuse honestly on missing/malformed/mismatched session, stale configuration/authority, unknown retirement or incompatible subject; no silent fresh session. Do not create a replacement execution or reset WIP merely because transport failed.

If authoritative egress already exists, settle/finalize using the existing path instead of repeating work or report submission. Distinguish interrupted before/after report and failed semantic/incomplete/no-start/unknown stall. For proven transient provider connectivity/outage after harness retries are exhausted, allow bounded owner-scheduled same-session attempts with a fixed modest finite backoff (initial policy: at most three automatic attempts, delays 5/15/45s, after exhaustion hold for explicit operator decision; preserve attempt count across restart). Keep quota timing/policy in the dedicated quota ticket; expose the same continuation seam for that policy. Do not sleep the owner or blindly retry generic 429. Explicit stop/restart priority and existing forced-stop manual barrier win; RESET invalidates the old subject by existing authority, not a second scheduler. A genuine successful continuation resets the interruption budget only with independently attributable progress; no infinite retry loop. Do not silently convert incomplete to transient error. No default provider fallback or migration. If exact current native attempt/egress contract cannot support repeated actual launch within an execution safely, report the narrow contradiction and request architectural decision rather than manufacture authority.

## Acceptance criteria
Disposable session-interruption/resumption test proves exact same execution/cycle/generation/session with distinctly admitted native launch attempts and no duplicate report or process; worktree retained and safe after physical reopen. Transient retries bounded and attributable; unknown/permanent/invalid evidence does not authorize relaunch. Runtime remains usable after integration without quota policy (quota retains safe existing behavior until that slice).

## Required regressions
Real JSONL inert harness and disposable Git/SQLite owner cuts before/after launch, interruption, retirement, resume admission and physical reopen. Verify exact session argument/tool context, preserved WIP, report-before/after interruption, wrong/missing session, conflicting owner/retirement/uncertain write; bounded transient budget and no owner sleep, restart/force/RESET precedence, non-LLM functions. Use no paid calls. Focused native launch/egress/recovery/IPC tests, lint, cumulative check and independent hosted CI.
