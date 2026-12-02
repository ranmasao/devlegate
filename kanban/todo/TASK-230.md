---
"type": "devlegate.ticket"
"title": "G0-D: discriminate aggregate in-place reconciliation from transfer and copy"
"depends_on": ["TASK-219", "TASK-220"]
---

## Milestone
TASK-213 / G0-D — minimum serial H reconciliation, preservation and isolation research.

## Goal
Determine whether a single aggregate three-way reconciliation and in-place application can replace existing sequential transfer for eligible advanced product base while preserving actual cycle WIP/environment and manual conflict/restart boundaries; establish when broader COW/ordinary copy is truly necessary.

## Context
Selected persistent cycle workspace, one mutation owner, exact admitted A and new canonical B, no per-execution workspace replacement for same-base REWORK, no operator branch edits. Squash before review; incompatible product advance requires new candidate and review, not post-ACCEPT merge. Reviewed A/B prove raw/index/tree distinction, actual in-place candidate feasibility, logical custody and preservation, not interrupted reconciliation. Current implementation_transfer.py, transfer_transaction.py, active_transfer.py, reconciliation.py and runtime.py reconciliation/transfer paths; docs/implementation-transfer.md. Preserve existing operator-assisted conflict resolution and supported submodule/attribute policy. No automated Resolver, parallel workers or generic VCS framework.

## Required behavior
- Trace only actual advanced-base source/target authority, transfer/recovery and operator resolution consumers; distinguish independent guarantees from sequential technical-commit/physical-handoff assumptions. Compare one aggregate deterministic Git three-way computation versus existing sequential transfer on small representative disposable workload. Do not assume equivalence of different conflict outcomes; preserve selected manual resolution authority.
- Use real Git fixture A, local aggregate cycle contribution with staged/unstaged, tracked deletion/addition, eligible untracked and ignored artifact, B with nonoverlapping then conflicting changes. Show a candidate method (e.g. Git-native merge-tree/merge/index plumbing where supported) that computes intended result and applies in same owned workspace only with explicit preservation/preconditions; keep operator checkout/index untouched. Actual collisions with untracked/ignored or unresolved index/submodule/filter and incomplete observation refuse preserving source. Test meaningful interrupted computation/application cut(s), separate semantic conflict from technical UNKNOWN; no destructive reset/clean or fabricated successful recovery. Retain exact source/target/authorization and prior actual WIP, distinguish source observation from authority; identify precise remaining blockers.
- Compare actual Git/metadata/copy effects and timings for representative same-base continuation (no transfer) and advanced-base strategies with comparable outcome; no full lifecycle benchmark. Identify concrete removable transfer/proof/test families versus independently needed conflict, retirement, preservation and replay. Decide whether transient broader isolation is needed and what scope. If needed, narrow real independent-copy/FICLONE (where supported) vs ordinary-copy fallback measurement on that scope, logical/allocated size, elapsed time, isolated write and partial/collision/space failure behavior; no hardlink aliasing, no filesystem-specific mandatory dependency. If not needed for tested cases, state remaining COW applicability/UNKNOWN and minimum additional discriminating test rather than build a backup system or test physical devices. No exhaustive filesystem experiment.

Research only, actual admitted product. Disposable repositories/SQLite and external bare remotes as applicable, outside assigned product workspace. Trust documented primitives; test Devlegate's use and discriminating assumptions. No production/test/config/managed state/control changes, retained harness, migration, new owner, service or framework. Complete substantive deliverable in structured devlegate_report report field, not conversational output. Provide exact reproducible commands, results, limitations/UNKNOWN and source locations. No repeat of A/B experiments, no full local suite: relevant focused checks, ./dev lint and git diff --check; exact-checkpoint hosted CI. Zero delta valid. No implementation authorization.

## Acceptance criteria
Reproducible aggregate vs current strategy comparison, source/target and actual preservation/conflict/refusal evidence, precise minimal mechanism or blocker and explicit COW/fallback disposition. No claim that clean merge proves crash-safe WIP preservation.

## Required regressions
1. Same-base no-transfer and eligible advanced-base clean reconciliation preserve source and environment, operator independence.
2. Conflict/collision/partial effect refuses or enters existing attributable operator resolution, with surviving WIP.
3. Concrete isolation need and copy/fallback evidence or explicit bounded remaining gap, operation cost and focused checks/lint/diff/exact CI.

## Operational end state
Report only; no reconciliation implementation or new service.
