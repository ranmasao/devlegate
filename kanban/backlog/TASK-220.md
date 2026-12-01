---
"type": "devlegate.ticket"
"title": "G0: prove source snapshot, candidate and commit-hook effect boundaries"
---

## Milestone

TASK-213 / G0-B — bounded technical research for net simplification and later QA capabilities; no production implementation authorization.

## Goal

Find smallest sufficient Git mechanisms for exact active-cycle source views and policy-compliant squashed review candidates, including known hook refusal versus unknown technical effects. Establish evidence needed to simplify checkpoint preparation and safely support subsequent QA REWORK.

## Context

Curator selected one mutable workspace per cycle, separate local technical source states from the final squashed review candidate, and review/required CI on exact candidate before integration. Distinguish START, admitted BASE, PREHOOK, POSTHOOK and live WORKTREE observations; semantic boundaries, not frozen API. Preserve all surviving WIP, including ignored artifacts, without full directory copying by default. Technical snapshots do not become product ancestors. Normal commit policy and inherited Git signing apply to new candidates; no extra signing mode. Reuse an eligible unchanged candidate; if aggregate publishable tree equals admitted base A, use H=A without empty commits or artificial hooks. Successful commit with inconsistent publishable worktree/index blocks publication; preserve diagnostic evidence, no automatic amend. Known hook veto after valid report can authorize bounded automatic QA REWORK; generic nonzero exit is not proof of veto. Successful review-eligible result including no-op ends that sequence. Latest failure report only, shared read-only Hook Failure Viewer for retry workers and diagnostic Reviewer. These are selected forward contracts, not current implemented behavior.

## Required behavior

- Research only. Rebaseline actual checkpoint/commit creation, snapshot and Change Explorer consumers (resource_binding.py, runtime.py, change_revisions.py, change_explorer.py, change_channel.py, recovery_workflow.py and actual tests). Inventory current input/index/tree observations and independent proof/effect consumers; identify duplicated contracts.
- In disposable real Git repositories compare minimal source capture using native index/tree/blob/technical commits as appropriate, including staged vs unstaged, eligible untracked vs ignored, modes/symlinks, attributes/filters and representative submodule gitlinks. Distinguish editable contents from actual candidate tree; report LFS/nested submodule/unavailable filter limitations rather than silently flattening them. Do not archive all ignored files or create per-hook checkpoints. Demonstrate exact source attribution and candidate ancestry without local-only technical parents.
- Exercise project hooks that refuse, mutate files/index/message, and succeed with staged or leftover source changes; include pre-commit/commit-msg versus non-vetoing post-commit behavior and representative non-hook commit failure/unknown-effect cuts. Investigate actual Git Trace2 child events plus observed HEAD/index/effect as hypothesis for factual veto attribution, including missing/incomplete traces, launch failures or signals and nested subprocess ambiguity. No semantic QA-hook classification or new hook protocol. Test ordinary configured signing where available; report unavailable backend honestly.
- Demonstrate no-op and eligible existing candidate reuse without new commit/hook invocation; distinguish execution delta from cycle delta, ordinary review eligibility from semantic ACCEPT and validation applicability. Sketch minimal capture and safe replacement of latest known failure report (actual output and honest attribution/limits) and how existing inspection tooling could serve viewer; no implementation of viewer, retry scheduler, diagnostic agent or generic role framework.
- Recommend bounded checkpoint/QA preparation slices with current consumers, removed vs retained code/proof/test families, representative cost/operation measurements and honest estimates. Flag unproven alternatives and decisions needing further experiments. Publication lease/replay, remote retention, reconciliation/COW and project identity are separate research boundaries.
- All mutation experiments in isolated disposable repos outside assigned product worktree. No modifications to product, project policy, managed refs/state or control history; no committed experiment framework. Deliver reproducible findings in ordinary execution report/report artifact. Valid zero product delta research is reviewed normally, not a new task type.

## Acceptance criteria

Source-grounded evidence establishes differences between worker source state, hook effects, index/tree and exact candidate identity, and identifies a sufficient minimal candidate preparation/proof mechanism or specific blockers. Concrete hook-veto classification proposal supported by observed positive/negative cases, or candidly rejected as insufficient; no success inferred from missing trace. Reuse/no-op and successful-hook inconsistency remain consistent with chosen policy. Separate measurements and estimates; no product edits or new services.

## Required regressions

1. Real disposable source snapshots and candidate tree comparisons across staged/unstaged/untracked/ignored and representative modes, symlinks, attributes/filters and gitlinks.
2. Known hook refusal, hook mutation, success with consistent candidate, success with leftover publishable source, and non-hook/unknown failure observation; actual exit/trace/Git state recorded with limitations.
3. Reused exact candidate and H=A zero cycle delta with no synthetic product commit; distinguish changed tree/identity and no new hook.
4. Focused existing checkpoint/change inspection checks appropriate to findings, ./dev lint and git diff --check; report commands, Git/environment, timings and unavailable cases. Normal exact-candidate CI policy remains.

## Operational end state

Ordinary report and review; no product change. Implementation scope only after independent review and G0 selection.
