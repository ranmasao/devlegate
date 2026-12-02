---
"type": "devlegate.ticket"
"title": "G0-A1: finish bounded logical custody operation experiments"
---

## Milestone
TASK-213 / G0-A1 — isolated custody experiments; supports TASK-219.

## Goal
Close the few remaining concrete experimental gaps in logical creation, relocation and retirement. Establish sufficient observations or a reproducible negative result; do not inventory the entire runtime or design its replacement.

## Context
Selected H: persistent cycle workspace including surviving staged/unstaged/untracked/ignored WIP, one owner, unique persistent project key, never-reassigned cycle resource names, exclusive managed administrative namespace, shared Git, durable SQLite admission/results. Stopped coherent whole-instance relocation is supported without durable device/inode/timestamp/hardlink continuity. Independent replacement of administrative resources, mixed-time backups and simultaneous active copies are unsupported; refuse observed contradictions. No universal file fingerprint. Worker retirement and exact effect proof are independent. RESET/ABANDONMENT/DONE discard only after their authorized disposition and required consumer release; ordinary REWORK preserves WIP.

Prior TASK-219 executions already observed: committed SQLite admission survives reopen; before Git effect and after create-only ref continuation; absent admission, unknown occupied/unregistered target, wrong ref and same-SHA foreign/detached registration refuse; wrong-old-SHA deletion refused; independent ref survived reflog expiry and GC. Fourth report demonstrated staged/unstaged/untracked/genuinely ignored files, remote observation and unfinished admission after copy, but reviewer found its script did not assert copied Git common directory or new registration. On reviewer Git 2.47.3 old absolute links still resolved into original instance after repair; hiding original old path then repairing worked. Worker used Git 2.56.1; do not generalize version-specific behavior without observation. The task is to close those gaps, not repeat the preceding four executions.

## Required behavior
- Use a compact real Git/SQLite script, adapting this existing recipe: initialize repo with tracked f and .gitignore containing ignored; commit; create bare remote and push HEAD:refs/heads/product; commit a SQLite cycle/admission row before create-only git update-ref refs/heads/cycle-unique HEAD ""; git worktree add <path> cycle-unique (short branch name, not full ref); stage one change to f, append another, create untracked and ignored files; close DB. Copy the coherent stopped instance to a new path with ordinary independent copies; make original old path unavailable, repair from the copied repo with git worktree repair <copied-worktree>. Assert both sides of registration, actual copied common-dir and index, correct symbolic branch/ref, exact staged and working bytes including new/ignored files, same logical identity and unfinished admission after reopening SQLite, and current remote observation. Record changed inode/path and lack of retained cross-copy hardlink continuity; actual device change not required. No claim of arbitrary external software portability or automatic repair.
- Finish a minimal operation-specific create/restart decision table: no effect, ref created only, correct worktree materialized before result, contradiction. State the safe continuation/confirmation/refusal preconditions and why identity/name/SHA alone is insufficient. Reuse earlier refusal/maintenance findings with their reported limits, supply compact commands to reproduce the material cases and rerun only where needed to close the missing proof. Never adopt unknown occupied or mismatched registration.
- Exercise a representative retirement classifier with actual Git registration, expected direct ref and conditional deletion, independent prior worker-retirement, settled effects, consumer/pin retention/release and authorized discard inputs. Show denied retirement preserving WIP and an authorized case removing only the intended resources; retain required pins and observe result. Treat worker retirement as an independently supplied prerequisite, not something Git proves; no new kernel experiment or supervisor. If a partial effect remains ambiguous, demonstrate safe refusal rather than inventing generic recovery.

Research only. Rebaseline on the actual admitted product; use isolated disposable Git repositories and SQLite databases outside the assigned product workspace. Trust documented primitive guarantees; test our use and genuinely discriminating assumptions, not Git/SQLite internals. No product, tests, configuration, managed refs/state or control changes; no retained experiment harness, migration, new owner, service or framework. Deliver a concise self-contained report through ordinary execution/report artifact, with exact source locations/commands, observations, limitations and recommendations. Zero product delta is valid. Run only relevant narrowly scoped existing checks, ./dev lint and git diff --check; report exact commands/results and unavailable capabilities; the curator-authorized system Python/Ruff equivalents remain valid if the helper is not yet available. Exact-checkpoint hosted CI remains required; no synthetic product change to trigger CI.

## Acceptance criteria
A bounded reproducible result closes or precisely bounds copied topology, unfinished creation classification and representative retirement. Evidence separates actual observations, stipulated prerequisites and UNKNOWN. Prior findings are summarized with attribution; not a new whole-program audit, performance study or replacement selection.

## Required regressions
1. Independent copied Git registration/index/common-dir, WIP and SQLite row, current remote ref, changed physical coordinates.
2. Partial creation cuts and representative existing refusal cases; preservation on refusal; confirmed materialization requires actual topology.
3. Allowed/refused retirement, exact conditional ref effects and independently retained pins; no inference of worker death from Git; relevant focused checks and limits.

## Operational end state
Report only; reviewed findings are delivered by Architect to TASK-219. No implementation authorization.
