---
"type": "devlegate.ticket"
"title": "Finish residual independent workspace inventory reads and retire owner observation machinery"
"depends_on": ["TASK-212"]
---

## Milestone
Post-audit O2b / TASK-213. Backlog until explicitly scheduled after rebaseline of TASK-212. Preserves remaining original O2 outcome, not a research ticket.

## Goal
Remove the residual owner observation slot and worker safe-point observation machinery after its last justified live consumer is replaced; retain exact mutation-time cleanup proof.

## Context
At 1d49d6275b9cc55a20824cbc9713a2859f820f3e, runtime.workspace_inventory copies the owner and runs the cleanup engine as a preview after whole control working evidence checks. workspace ls and prune dry-run are the remaining intended owner-bound reads after TASK-212; apply has its own durable cohort/admission and reobserves. Prior O2 also covers passive authority probes. Rebaseline on integrated TASK-212 before promotion and tighten the scope to actual remaining consumers. Do not move the obsolete workspace confirmation contract or recreate it.

## Required behavior
- Define the minimal useful inventory/prune preview contract from actual consumers; reuse local observations where possible and avoid full mutation-proof reconstruction solely for display. Keep truthful eligibility/unproven/refusal and bounded cohorts; apply remains independently authorized and reobserved, never based on stale preview.
- Independently serve the retained read-only inventory/preview with existing bounded authenticated read infrastructure, or demonstrably necessary short detached capture; no owner copy used as a second mutation authority, new service/store, generic async framework or global timeout increase. Remove _operator_observation and its obsolete admission/cancel/poll/safe-point/timeout branches once last consumer is replaced, including worker polling; preserve actual mutation queue and lifecycle admission.
- Passive readiness/absence probes must not obstruct exclusive acquisition solely by observing it; preserve real exclusion and don't infer authority from unchecked absence. Preserve required stopped observation safeguards; scope actual current passive probe changes only after rebaseline.
- Retire obsolete tests and duplicate presentation proofs, retain distinct actual apply/reset/retirement/crash or topology regressions. Measure deletion, Git/remote calls, owner occupancy and actual mutation latency under comparable fixtures. No preservation of public confirmation digest or new debug dump. No additive replacement without material net simplification.

## Acceptance criteria
No ordinary live read occupies mutation-owner supervision except justified minimal capture; residual observer machinery removed or explicitly justified by a current required consumer. Inventory/preview/apply, stop/reset, cleanup and startup remain correct. No stale preview can authorize disposal. Honest bounded concurrent/unavailable results.

## Required regressions
1. Held worker, slow inventory/preview, concurrent stop/reset; independent bounded reads, actual apply reobserves changed conditions and refuses unsafe disposal.
2. Concurrent live ref/worktree removal, unsafe filter/topology, missing/unavailable remote, cancellation/shutdown/overload and authentication; no read effects or worker disruption.
3. Passive authority observation concurrent with startup; no read-induced exclusion interference, actual mutation exclusion intact.
4. Comparable before/after real Git/remote counts, response cost and owner timing; preserve committed and local object reads and status; remove obsolete tests, preserve mutation-effect tests.

## Operational end state and upgrade
Fully self-hostable checkpoint; preserve immutable evidence, WIP, SQLite/WAL, actual authority/effect proofs. Matching artifacts and exact readiness checks, no migration, mixed-version protocol or synthetic authority. Focused regressions, lint, diff check and exact-checkpoint hosted CI.