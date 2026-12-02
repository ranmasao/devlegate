---
"type": "devlegate.ticket"
"title": "G0-B3: establish observable Git hook refusal and commit effect boundaries"
---

## Milestone
TASK-213 / G0-B3 — hook effect attribution research; supports TASK-220.

## Goal
Determine whether a minimal factual distinction between known project commit-hook refusal and unknown/other technical failure is possible, and how actual hook effects can be observed without losing WIP. This is the principal uncertain Git mechanism; no QA feature implementation.

## Context
Curator selected known veto after valid worker report as automatic QA REWORK, regardless of hook purpose. Nonzero commit exit alone is insufficient. Successful commit must match actual publishable source/index state after hooks; leftover publishable changes block publication, preserve candidate/WIP and diagnostics; no automatic amend or hook rerun. Ignored artifacts survive and do not prevent publication. Technical/unknown failures do not replace latest known refusal, count/refill refusal budget or create fabricated worker questions/reviews. Latest settled known hook-failure report only, exact attempt binding, actual available output and capture limits, PREHOOK/POSTHOOK references; shared read-only viewer for retry and diagnostic reviewer, not a new log archive. Budget/escalation policy already selected, implementation out of scope. Trace2 plus observed HEAD/index/effect is a hypothesis, not proof.

## Required behavior
- On admitted source locate commit invocation, error handling, output/diagnostic capture and independent checkpoint/source proof consumers relevant to hook effects. In disposable Git repos exercise pre-commit/commit-msg refusal, hooks that modify index/files/message, successful consistent commit, successful commit leaving publishable changes, non-vetoing post-commit behavior, and representative non-hook failure or unknown effect. Keep actual stdout/stderr/exit, HEAD/index/tree/worktree observations and survival of WIP.
- Investigate actual Git Trace2 child events and effect observations as a candidate factual classifier. Test representative missing/incomplete traces, nested subprocess ambiguity, launch failure/signals or other technical failure where feasible; do not equate any nonzero exit, hook-like output or missing trace with veto. Show positive/negative cases or candidly conclude insufficient proof and identify the smallest remaining blocker.
- Sketch only minimal capture, binding and durable replacement of the latest known failure report using existing diagnostic/log/inspection facilities, including why unknown failure cannot overwrite it and why hook success with inconsistent source is not refusal. No viewer/retry/escalation implementation, generic hooks protocol, semantic QA classification, scheduler or role framework. Candidate ancestry/no-op and source snapshot alternatives are B2/B1; no repeat of their experiments beyond what is necessary to distinguish a hook effect.

Research only. Rebaseline on the actual admitted product; use isolated disposable Git repositories and SQLite databases outside the assigned product workspace. Trust documented primitive guarantees; test our use and genuinely discriminating assumptions, not Git/SQLite internals. No product, tests, configuration, managed refs/state or control changes; no retained experiment harness, migration, new owner, service or framework. Deliver a concise self-contained report through ordinary execution/report artifact, with exact source locations/commands, observations, limitations and recommendations. Zero product delta is valid. Run only relevant narrowly scoped existing checks, ./dev lint and git diff --check; report exact commands/results and unavailable capabilities; the curator-authorized system Python/Ruff equivalents remain valid if the helper is not yet available. Exact-checkpoint hosted CI remains required; no synthetic product change to trigger CI.

## Acceptance criteria
Reproducible observed commit/hook outcomes, factual classifier supported by evidence or specific negative result, exact source/index/candidate and diagnostics boundaries, no fabricated success or veto attribution. Honest limits and narrow proposed technical mechanism.

## Required regressions
1. Known veto versus non-hook/unknown failure; actual Git exit, trace and current effect evidence.
2. Hook changes to files/index/message, consistent success versus leftover publishable source; non-vetoing post-commit case and surviving WIP.
3. Missing/ambiguous attribution refuses classification, prior known failure not superseded by unknown; targeted existing checks and measured representative operation costs/limits.

## Operational end state
Report only; Architect delivers reviewed results to TASK-220.
