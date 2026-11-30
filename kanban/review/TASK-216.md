---
"type": "devlegate.ticket"
"title": "Remove obsolete staged clean-apply authority and replay"
---

## Milestone

Devlegate 0.5.8 post-audit architecture program, TASK-213 L5. Bounded deletion of a superseded live mutation path; not broad retirement convergence.

## Goal

Remove the unreachable staged clean-apply admission, intent/effect journal and replay machinery while preserving the supported ticket reset, read-only inspect/clean preview, and independent retirement guarantees. The integrated result must be independently usable for self-hosted development.

## Context

At integrated L4 checkpoint 8310136212a9ca3463bda7d3dea81b0d6ff8aedd, the public reset command is ticket-scoped and IPC already refuses clean-apply. Nevertheless runtime.py retains submit_clean_apply, clean-apply command admission/acknowledgement, mutable-receipt dispatch and a scheduler replay branch for clean_reset_intent. clean_reset.py retains prepare_reset, validate_reset_intent, reset_ack, _reobserve, advance_reset and their legacy stages/effect records. No supported public caller grants this old authority. A non-null legacy intent also gates unrelated admission and cleanup; advance_reset returns for completed intent without clearing it, so the scheduler can remain occupied indefinitely. This is the deletion candidate identified by the post-audit program (A1.F5/A5.G3/A6.P2), not a new feature. Confirm current callers and consumers before removal.

## Required behavior

- Remove the obsolete live clean-apply submission, admission, receipt creation/replay, staged intent/effect validation and scheduler advancement, along with fields, routing branches, helpers, imports and guards used solely by that mechanism. Keep no private or test-only route capable of admitting the removed operation. Do not retain an executable compatibility alias.
- Preserve the supported ticket_reset admission/advance/replay and retirement policy. In particular retain independently live retire_ticket_generation, _apply_retirement_effect, _require_discardable_generation, submodule and exact-ref helpers as required by current callers; their presence in clean_reset.py is not evidence of obsolescence. Avoid moving or renaming surviving machinery solely for cosmetic reasons. Do not change reset destination policy, abandonment, active drop, cleanup, zero-delta behavior, preview semantics or the resource generation model.
- Preserve current inspect/clean preview and its honest observations, including read-only use while a worker is held where supported. Delete only legacy-only preview parameters/branches whose callers have been accounted for.
- Refuse unsupported retained staged clean-reset state before any new admission, state mutation or Git effect, with actionable upgrade diagnostic. A non-null legacy intent, including a retained completed marker not proven settled for upgrade, or orphan legacy actionable clean-apply receipt must not silently become ordinary idle state or authorize replay. Use the smallest necessary read-only refusal guard, not the old validator or a replacement recovery protocol. Preserve immutable historical evidence and state bytes; do not make a historical record live authority. No production migration or automatic clearing, no synthetic proof. If actual local incompatible state is found, report it and the exact boundary; only a separately authorized one-shot untracked repair for proven settled state may be considered.
- Remove obsolete success tests for staged clean-apply and tests whose sole contract is its old journal/stage semantics, after mapping any distinct still-supported safety guarantee to existing ticket-reset/retirement tests. Keep or narrowly port only necessary evidence, reusing current fixtures and real Git. No wholesale test rewrite, duplicated validator or generic retirement framework. Do not change CI policy.

## Acceptance criteria

No supported or test-only live clean-apply writer/replayer remains; inventory exact remaining references (including refusal-only literals and historical documentation) and explain why each is necessary. A normal quiescent runtime with no obsolete intent remains schedulable; unsupported old state fails closed without mutation or fabricated success. Supported reset/inspect and distinct retirement paths retain their existing observable contracts and proof. Demonstrate actual net deletion of obsolete source and tests, or explain a verified still-live consumer rather than force a deletion target. No new durable state, protocol, compatibility path or migration.

## Required regressions

1. Existing IPC request for clean-apply is unsupported and cannot create an intent/receipt or mutate refs/worktree; retain current public reset CLI/IPC contract.
2. Persisted obsolete pending and completed staged intent and orphan actionable legacy receipt: constructor/owner startup refusal before new state or Git effects; preserve exact retained data and resources. Use minimal representative cases, not the removed stage matrix. Ordinary valid idle/modern reset startup remains functional.
3. Supported current ticket reset with real effects: exact authorization, permitted partial-effect restart, no duplicate destructive effect, changed-ref/foreign or dirty/submodule refusal as applicable to current reset policy. Reuse existing regressions and only add evidence for a distinct uncovered retained boundary. Existing real drop/cleanup/abandonment checks remain functional; no redesign.
4. Supported inspect/clean preview remains read-only and honest; no legacy replay-only branch is required by current consumers. Normal scheduler progress after valid supported reset is preserved.

## Operational end state and upgrade

Settle outstanding operations with the admitting runtime at a quiescent boundary. Require absence of obsolete active clean_reset_intent and legacy actionable clean-apply receipt; do not erase or convert uncertain state to achieve it. Preserve immutable reports/reviews, pin/disposition and necessary current independent resource proofs, SQLite/WAL and WIP. Install matching CLI/daemon artifacts, verify fresh ready ping/status and supported reset/inspect contract before subsequent scheduling. If a real stopped local installation contains incompatible legacy state, do not implement a migration: report exact preconditions, backup/dry-run and validation for any separately authorized one-shot untracked procedure, only where prior effects are proven settled. Focused regressions, ./dev lint, git diff --check and green hosted CI for the exact checkpoint remain mandatory. Report source/test LOC delta and removed versus retained entry points; no new persistent audit harness.
