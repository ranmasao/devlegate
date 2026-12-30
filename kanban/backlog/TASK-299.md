---
"type": "devlegate.ticket"
"title": "STORY: Adjudicate remaining medium-confidence redundancy (audit P4)"
"depends_on": ["TASK-297","TASK-298"]
---

## Milestone
0.5.8 independent whole-suite test architecture reduction; final deferred deletion assessment. BACKLOG ONLY; curator must approve specific batches after the previous waves.

## Goal
Remove remaining independently demonstrated redundant execution cases without treating medium-confidence static review as authorization.

## Context
The independent whole-suite audit's P4 proposes 343 removals and about 2,537 serial measured-weight seconds saved, not an accepted outcome. Static review had already been contradicted by CI history, guard mutation and coverage and five proposed removals were reversed. P4 therefore requires individual adjudication on the integrated suite. Architect planning source: T00-test-suite-audit/03-inventory.csv, 05-implementation-plan.md, 05b-batch-contents.md, evidence/mutations.md and second-pass notes. Each later worker assignment must be self-contained with concrete exact current candidates and proof requirements.

## Required behavior
- Rebaseline after consolidation and real-service topology changes; split by semantic batches. Historical candidate counts: P4-A owner/IPC/CLI 36 (~112 s); P4-B state/worker/recovery 51 (~190 s); P4-C1 workspaces 78 (~551 s); P4-C2 publication 58 (~909 s); P4-C3 reset/abandonment 16 (~306 s); P4-D observation/host/artifacts 104 (~469 s).
- For each candidate demonstrate its current retained proof and actual mechanism, independent enforcement boundary, fault or durable state, negative control and oracle. Review the successor host when a prior merge changed it. Preserve net-zero measurement witnesses unless current retained functional/replay evidence proves them obsolete and historical reproduction docs are reconciled. No blind reliance on coverage overlap, historical row count, static call graph or projected savings.
- Keep or defer any candidate whose unique proof is not established, including rare causal crash boundaries, exact resource/authorization facts, actual external effects and kernel/cgroup/service evidence. No P2 or any other count-only folds. No production changes, new skips, deselection, coverage or CI policy changes. Do not pursue the unproven ambitious upper bound without separately approved experiments.

## Acceptance criteria
This tracker is not a runnable deletion assignment. Curator-approved implementation tickets define concrete verified removal subsets with current before/after counts, retained tests and required independent proof. Close the story only on reviewed actual reduction and documented disposition of remaining candidates; a lower number than projected is acceptable when necessary proof is unique.

## Required regressions
For each proposed removal, retain/verify the exact relevant independent positive/negative proof, use disposable targeted fault controls where appropriate, verify current collected nodes and comparable focused timings, lint and complete cumulative check; independent hosted exact-checkpoint CI.
