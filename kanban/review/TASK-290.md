---
"type": "devlegate.ticket"
"title": "Settle orphaned exact execution-ref retirement intent after local branch deletion"
"depends_on": ["TASK-288"]
---

## Milestone
0.5.8 post-audit runtime recovery correction, separate from test reduction.

## Goal
After owner loss directly after local execution branch deletion, settle the exact already-performed retirement and permit later unrelated ticket cleanup without weakening custody, identity or effect proof.

## Context
Independent audit reproduced the defect on the existing cleanup/retirement path with real Git and SQLite and an injected exception immediately after delete_branch_if_unoccupied succeeds: runtime.py saves execution_ref_retirement before deletion and clears it afterwards. After losing the owner at that cut, the workspace, slot and branch are already absent, so ordinary cleanup no longer visits the subject. Three newly constructed owners left the retirement intent persisted. Cleanup of a second independently durably done ticket was twice refused ("execution ref retirement intent conflicts"); its branch remained. The disposable control with only that stale field cleared permitted the second branch to retire. That control is diagnostic only, not an authorized production repair. Existing test_control_workspace.py::test_workspace_cleanup_restart_converges_after_each_retirement_boundary[local] passes because its final assertions already held before restart. Rebaseline exact current owner/store/recovery paths; do not add a parallel recovery mechanism or a migration.

## Required behavior
- Resolve the admitted persisted retirement subject through the existing recovery/cleanup authority before admitting an unrelated retirement. Establish exact identity, custody and current Git/ref/registration evidence; an absent ref alone is not permission to release unrelated or contradictory resources. If the already admitted deletion can be proved materialized, complete its exact remaining durable settlement and clear the intent using existing atomic authority. If not applied, resume only through the existing exact conditional deletion path if safe. Contradiction/uncertainty/foreign resource must remain held with useful reason. No blind clearing, resource adoption, generic RESET, ref recreation, or reclamation based on absent path. Preserve native retirement and current custody/inspection guarantees; avoid duplicate ref deletion or release.
- Prefer invoking the shared durable continuation/retirement settlement rather than duplicating a recovery algorithm or scanning all unrelated resources. No runtime schema change or migration unless an actual architectural contradiction is reported for decision.
- Strengthen the existing local-cut restart oracle to assert the persisted intent is settled, exact custody is released where eligible, and unrelated independently durably done ticket retirement subsequently proceeds. Use physical SQLite reopen and real disposable Git; prove before/after materialization and no duplicate effect. Retain prior cut evidence; no extra redundant matrix.

## Acceptance criteria
Reproduce on the old behavior and demonstrate the corrected retained test detects it. Owner loss after real local deletion converges via existing recovery, including physical reopen, exact retirement evidence and safe cleanup of a second ticket. Contradictory or uncertain authority remains held. Repeated pass is idempotent, WIP preserved, no schema migration or manual database intervention.

## Required regressions
Existing restart boundary cohort including local deletion cut, exact second-ticket cleanup and refusal for mismatched/foreign state; no repeated deletion/release. Use existing real Git/SQLite fixture and increase specificity of its oracles rather than duplicate tests. Focused recovery/resource/cleanup checks, lint and complete cumulative check; independent hosted CI.
