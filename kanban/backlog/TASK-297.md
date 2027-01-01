---
"type": "devlegate.ticket"
"title": "STORY: Consolidate test proof families by shared mechanism (audit P3)"
"depends_on": ["TASK-289","TASK-290","TASK-291","TASK-292","TASK-293","TASK-294","TASK-295","TASK-296","TASK-301","TASK-310"]
---

## Milestone
0.5.8 independent whole-suite test architecture reduction; second-wave planning tracker. BACKLOG ONLY: do not activate or assign as one implementation. After P1, architect rebaselines and decomposes approved batches into independently integrable tickets.

## Goal
Reduce repeated execution and fixture setup across proof families by moving all distinct necessary assertions into existing stronger witnesses or a narrowly justified replacement. No cosmetic parameter folding.

## Context
The independent audit baseline had 4,052 cases. P3 proposed removing 625 collected cases and introducing one replacement case (624 net before rebaseline), with 3,194 estimated serial seconds saved across six batches, on one loaded instrumented run. These are potential estimates, not accepted outcomes. Only two merge pilots were implemented and checked. In the 60 random guard sample, 26 of 51 detected guards were caught only by a row proposed to move to a host. Deleting these without transferring and verifying their oracle would lose proof. Source for architect planning: external audit T00-test-suite-audit, 03-inventory.csv, 05-implementation-plan.md, 05b-batch-contents.md, evidence/second-pass-A through D.md and pilot-merges.patch. The external report is not a worker-access prerequisite; each future assignment must include exact selected nodes, retained proof and required edit text.

## Required behavior
- Rebaseline after first-wave integration; assess each actual candidate, retained host, proof obligation, edit, causal ordering and fixture topology. Separate scoped implementation tickets as warranted, no blanket test rewrite.
- P3-A: owner/IPC/scheduling/CLI (45 removals; ~158 serial s). One common semantic matrix with distinct real entry-point enforcement; exact idempotency, recipient/admission and lost-response proof; use current IPC paths.
- P3-B: state/launch/worker/recovery (130 removals; ~383 s, one proposed new supervised report-tool case). Preserve real malformed/duplicate report guards, native admission and cgroup proof. Wait for separately published owner state using causal readiness rather than timing. Rebaseline adapter and launch rules.
- P3-C1: workspaces/custody/submodules (88 removals; ~479 s). Exact retirement intent restart oracle must first prove settlement and independent second-ticket retirement; retain distinct native dependency and fail-closed boundaries.
- P3-C2: candidate/delivery/transfer chains (85 removals; ~712 s). Preserve real Git/SQLite, exact before/after effect and publication attribution; verify changed-source refusal reason and exact local DONE republication. Audit pilot five delivery cuts: 38.3 to 9.3 s with the relevant mutation killed; revalidate current code.
- P3-C3: reset/abandonment chains (43 removals; ~532 s). Each cut has its own exact durable state and effect oracle, separate irreversible terminal dispositions; count observable publications rather than internal calls.
- P3-D: status/inspection/host/artifacts (234 removals; ~930 s). Preserve genuine distinct output/transport/ownership/freshness and packaging evidence; independent proof of each changed source or refusal.
- For each retained merge host actually exercise each unique transferred guard or effect omission in a disposable copy, with a matching unmodified passing control; specific failure must be detectable. Preserve independently required Git/SQLite/IPC/process and crash/reopen proof. If a necessary edit or witness cannot be demonstrated, do not remove its detector. No production changes, new framework, count-only folds, skip/xfail/deselection, coverage or acceptance-policy changes. Name each cut; keep diagnostic independence and bounded chains.

## Acceptance criteria
Planning tracker remains in backlog until the curator approves precise independently integrable assignments with current node list, before/after counts and proof obligations. The story is complete only after independently reviewed actual consolidation, with real cost and proof results, not merely a report. Retained or deferred candidates have concrete rationale.

## Required regressions
Each future batch defines exact retained positive and negative witnesses, demonstrates transferred guards/effects are detected, records actual collection and comparable timings, and runs affected targeted tests, lint, cumulative check and independent hosted CI. Preserve capability-specific real proof.
