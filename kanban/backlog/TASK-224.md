---
"type": "devlegate.ticket"
"title": "G0-B1: establish minimal Git-native source snapshot boundaries"
---

## Milestone
TASK-213 / G0-B1 — source snapshot research; supports TASK-220.

## Goal
Determine the smallest Git-native representation of exact active-cycle source views, separate editable state from publishable tree, and identify current source-view consumers that need it. No candidate commit/hook classification research.

## Context
H keeps one mutable workspace per cycle and all surviving WIP, including ignored artifacts, without full directory copying by default. START, admitted BASE, PREHOOK, POSTHOOK and live WORKTREE are semantic views, not frozen APIs; technical source snapshots do not become product ancestors. Ignored/non-publishable local artifacts survive but are not ordinarily archived as source trees. Shared Git, one owner, bounded inspection; Git-native index/tree/blob/technical commits are candidates. Current landmarks: resource_binding.py, change_revisions.py, change_explorer.py, change_channel.py, recovery_workflow.py and actual tests; rebaseline. Candidate ancestry/reuse and hook refusal are separate B2/B3 outcomes.

## Required behavior
- Trace actual source capture/read consumers, current index/worktree/tree observations and independently required attribution. Identify which source contracts can be represented by native Git objects or a temporary index, which require live observations or separate metadata, and why. Do not design a new snapshot subsystem.
- In disposable real Git repositories compare only necessary capture alternatives, with staged vs unstaged tracked source, eligible untracked vs ignored, executable modes/symlinks, attributes/filters and representative submodule gitlinks. Preserve original index/workspace and show the actual captured tree and differences. Do not flatten unavailable filters/LFS or nested submodule state; state the limits and safe refusal where necessary.
- Show how exact START/BASE/PREHOOK/POSTHOOK/WORKTREE attribution can be supplied and retained at needed boundaries without archiving all ignored files or creating per-hook commits. No assumption that one tree represents every editable source state. Record representative native operations and timings, source/test consumer landmarks and minimal candidate options; leave cross-domain selection to TASK-220.

Research only. Rebaseline on the actual admitted product; use isolated disposable Git repositories and SQLite databases outside the assigned product workspace. Trust documented primitive guarantees; test our use and genuinely discriminating assumptions, not Git/SQLite internals. No product, tests, configuration, managed refs/state or control changes; no retained experiment harness, migration, new owner, service or framework. Deliver a concise self-contained report through ordinary execution/report artifact, with exact source locations/commands, observations, limitations and recommendations. Zero product delta is valid. Run only relevant narrowly scoped existing checks, ./dev lint and git diff --check; report exact commands/results and unavailable capabilities; the curator-authorized system Python/Ruff equivalents remain valid if the helper is not yet available. Exact-checkpoint hosted CI remains required; no synthetic product change to trigger CI.

## Acceptance criteria
Reproducible source-view evidence and a clear minimal representation or bounded blocker for each necessary view, with preserved WIP/index, actual tree semantics and current consumers. No claim of candidate ancestry, signing or hook-veto proof.

## Required regressions
1. Staged/unstaged/untracked/ignored capture comparison and original state unchanged.
2. Modes/symlinks, attributes/filters and representative gitlinks, with honest unsupported limitations.
3. Exact view attribution and focused existing source-inspection/checkpoint checks; report operation counts/timings and limits.

## Operational end state
Report only; Architect delivers reviewed results to TASK-220.
