---
"type": "devlegate.ticket"
"title": "Serve committed execution, review and saved-prompt evidence independently of mutation owner"
"depends_on": ["TASK-206"]
---

## Milestone
Post-audit O1b — remaining mandatory O1 outcome, TASK-213. Curator-approved decomposition of original TASK-206 on 2026-12-02; rebaseline on integrated O1a. TASK-212 follows O1a/O1b for residual live workspace/preview slots.

## Goal
Ordinary execution inspection (including exact report/review attribution and explicit opt-in saved prompt) runs independently of mutation-owner scheduling/worker supervision, using immutable committed evidence and honestly separate optional live observations.

## Context
Original O1 required service, ticket, execution and prompt independence. O1a covers service/ticket and shared bounded projection/read path. Remaining inspection.py:_execution/_observe_prompt/_prompt_review and inspect_object use OwnerGitEvidence, mutable owner state, local generation/workspace evidence and final live control identity recheck. Previous partial candidate at 2671135923f87a7769baa3347af5fb51eddee102 did not implement this route. Actual integrated TASK-206 is the prerequisite; use its read path, source/test evidence and limits rather than creating another framework. Preserve current resource and review contracts until their separate replacement.

## Required behavior
- Move committed execution/report/review and explicit saved-prompt inspection to the actual authenticated independent O1a read route. Capture exact attributed control SHA and detached necessary read inputs. Read immutable reports, reviews, ticket/admission and lifecycle provenance at exact revision using existing shared verification/read-only primitives; do not require unchanged live HEAD after immutable read or presence of a live workspace for independently proved committed facts. Missing/unobservable/ambiguous evidence refuses or is explicitly unavailable; no stale older report/prompt substitution or weakened attribution.
- Separate current resource binding/live workspace/worker observations from immutable historical attribution. Preserve exact report/generation/consumed specification and review identity, prompt journal/section/digest/source binding, explicit include-prompt privacy and current authorization. Detached observations must be exact and bounded; if a required prompt proof cannot be made independently, refuse that optional prompt truthfully, do not silently expose it or pretend ordinary committed evidence is unavailable solely due to missing unrelated live resource. Preserve supported legitimate current and historical prompt retrieval where evidence suffices. Do not globally remove owner assertions, trust historical data as live mutation authority, or introduce an IPC snapshot publication solely to duplicate existing evidence.
- Reuse O1a bounded cache, concurrency, deadlines/output/cancellation/shutdown and authenticated read path; no global lock over expensive Git reads, new daemon/service/store, duplicate inspection/provenance engine, ref/index/SQLite mutations, fetch/hooks/filters or blanket timeout increase. Remove replaced ordinary execution observation routes; retain actual workspace ls/inspect/prune preview and other necessary live consumers pending O2. No G0 custody/publication or O2 redesign, no changes to ordinary review/acceptance rules.
- Measure comparable old/new Git counts, owner occupancy and query/lifecycle responsiveness; report removed/retained paths and justified live capture limits. Use existing focused fixtures and actual causal regression, not another preparatory-only change. Keep supported CLI/machine schemas where sufficient, explain necessary attribution changes.

## Acceptance criteria
Exact committed execution/report/review and eligible opt-in prompt queries complete independently through real authenticated IPC while worker supervision or slow history is active. Correct immutable attribution across control advancement/reopening and privacy/refusal when actual evidence unavailable. No replaced ordinary owner route remains without justification. O1a and all live mutation/preview paths remain usable without O2. Combined O1a/O1b fulfills original O1 outcome.

## Required regressions
1. Real CLI/IPC held worker with causal history read beyond old 750 ms budget, exact historical/current execution, prior review and eligible opt-in saved prompt; independent query completion and stop/reset responsiveness.
2. Concurrent control advancement, same-ID reopen/new cycle and old immutable report/review at exact SHA; no mixed revision, older fallback or wrong generation/prompt association.
3. Missing live workspace/resource, malformed/missing report or review, prompt digest/admission mismatch, no opt-in and unauthorized requester, unavailable Git, cancel/shutdown: actual appropriate refusal/unavailable, no private prompt leakage or mutation. Preserve supported positive retrieval where proof suffices.
4. O1a service/ticket and existing live workspace preview/confirmation, stop/reset/retry/recovery; compare actual before/after owner time, Git counts and latency. Use existing tests and focused real-effect evidence.

## Operational end state and upgrade
Complete self-hostable substitution. Document affected inspection/IPC contract and quiescent install/readiness. Preserve actual WIP/immutable reports/reviews, independent authority and current mutation proofs. Focused tests, ./dev lint, git diff --check and exact-checkpoint hosted CI. No migration, synthetic authority, mixed-version protocol, automatic install or unrestricted local full suite. Disposable fixtures only inside authorized unique workspace scratch; explicit independent repos and exact cleanup, no external-directory bypass or retained harness.
