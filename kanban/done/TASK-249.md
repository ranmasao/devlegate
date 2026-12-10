---
"type": "devlegate.ticket"
"title": "Align worker cumulative change validation with Change Explorer"
---

## Milestone

Worker prompt and validation policy cleanup following information-model consolidation.

## Goal

Make Change Explorer the preferred means of performing the required worker-side cumulative whitespace/conflict-marker check when available, instead of directing workers to an incomplete ordinary git diff --check comparison.

## Context

The generic Change Explorer prompt currently describes check as advisory, while .devlegate/worker.md and docs/DEVELOPMENT.md explicitly require git diff --check. This encourages workers to use a command that ordinarily omits staged changes, eligible untracked files and previous task checkpoints. Change Explorer supports the semantic BASE -> WORKTREE cumulative comparison, including current editable contents and retained task changes. HEAD -> WORKTREE is the incremental comparison. The tool can be unavailable or return incomplete results; its live observations do not establish immutable post-session QA evidence.

## Required behavior

- Align the project worker instructions, development documentation and conditional Change Explorer prompt: where project/assignment policy requires a final whitespace and conflict-marker check, prefer check(BASE, WORKTREE) when Change Explorer is available. HEAD -> WORKTREE may be used during editing, but does not replace the final cumulative check.
- Clearly distinguish a complete clean result from partial, unavailable or paginated observations. Complete the applicable comparison, follow necessary continuation pages, resolve actual required findings and repeat affected validation after relevant edits. If the tool or cumulative comparison is unavailable, use a permitted equivalent covering the actual cumulative assignment changes, including applicable staged, unstaged and eligible new files. Report unavailable or incomplete required validation honestly; a narrower git diff --check alone is not equivalent.
- Preserve project-specific validation policy in the project instructions, not a universal mandatory lint/check policy in the generic core contract. The optional tool section must still be omitted when unavailable. Preserve advisory tool semantics and the distinction between worker validation and independent hosted CI on the exact checkpoint. Do not introduce automated checks, change tool implementation or permissions, require workers to access private Git history, or add a new QA gate.
- Update relevant current Change Explorer and worker-prompt documentation; keep historical prompt-size comparisons explicitly historical or refresh them if represented as current. Remove obsolete unconditional command requirements and inconsistent test expectations. Keep changes narrowly scoped to guidance and its existing tests.

## Acceptance criteria

The rendered prompt and this project's worker instructions consistently prefer cumulative Change Explorer validation when available, specify meaningful permitted fallback, and never treat partial/unavailable output as clean. An execution without Change Explorer still receives a coherent project validation requirement without an unavailable tool section. No new runtime mechanism, dependency, or mandatory global policy. Run relevant focused tests, lint and the applicable final change check and report actual results and limitations.

## Required regressions

- Render with and without Change Explorer for applicable worker directives; verify the preferred cumulative and incremental comparisons, truthful incomplete-result handling, conditional section and project-specific policy isolation.
- Preserve existing prompt authority, evidence attribution, omission and composition tests. Update superseded expectations of the literal git diff --check requirement rather than retaining stale instruction text solely for tests.
