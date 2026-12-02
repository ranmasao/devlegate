---
"type": "devlegate.ticket"
"title": "Eliminate redundant owner-triggered full status reconstruction"
---

## Milestone
Devlegate 0.5.8 — post-audit Wave 2 O-status, direct simplification; TASK-213.

## Goal
Use already known committed runtime state and attributed observations to publish service progress without repeatedly reconstructing the entire Git/status projection on owner-only phase changes or duplicating a still-valid iteration observation. Reduce real owner overhead while keeping actual scheduling/mutation proofs and truthful status.

## Context
A4 historical fresh-to-review count 714 Git calls, including 352 status-refresh calls; idle 99 including 35 loop-tail calls. These are historical measurements, not the current baseline. Product 43311b02af6c6ab34eed37c66f2d1a3ccec6ed0c: runtime.py:2712–2936 already provides service_snapshot, _publish_service_snapshot, _publish_status_snapshot and _refresh_published_status (calls full status_view). Numerous owner phase transitions invoke it. The loop after releasing owner work (:10120–10203) reconstructs status_view again; :12037–12055 collects stable full observations with SnapshotChanged handling. O1 TASK-206 separately replaces committed inspection routing; this task is not O1 or O2. Recheck actual admitted baseline, especially if O1 integrated first.

## Required behavior
- Trace current full refresh call sites and distinguish owner-known durable phase/lifecycle/worker updates from operations requiring new Git/control/queue/failure/cleanup observations. Replace unnecessary full reconstructions with existing cheap detached published-state path and reuse an already attributed equivalent observation only within its valid scope. Preserve coherent exact revision/identity, lifecycle blockers, retry/drop candidates, counts, live evidence and freshness/unknown semantics; never present stale product/control observations as fresh or current authority. If full view still required at a boundary, retain and explain it.
- Remove demonstrated duplicate loop-tail/full refresh work; preserve external change discovery and ordinary polling with bounded progress, service startup/status readiness, graceful drain/force and mutation responsiveness. No generic mutable cache, new daemon/thread service or extra authoritative store; no broad SQLite WAL, planner or read API redesign. No timeout inflation, no bypass of mutation-time reobservation, owner/retirement, current Git or IPC checks. Do not change resource/candidate architecture, O1/O2 scope or review rules.
- Establish bounded comparable before/after actual Git calls, full status collection count, owner busy time and operator query/lifecycle responsiveness for representative fresh execution progress and idle iteration, held worker where relevant. Count separately external explicit status reads, scheduling observations and owner-generated refresh. Use existing fixtures and focused instrumentation, no permanent benchmark framework. Remove superseded paths/tests only when no independent contract remains. Report limitations and any retained costs; no prescribed speedup or LOC quota.
- Use existing independent durable state and snapshot synchronization; if status-only state publication can avoid a redundant durable write, prove it is genuinely identical committed semantics first; do not expand to general no-op SQLite suppression. Preserve existing error/refusal handling and last coherent generation with honest staleness. No synthetic freshness from failed observations.

## Acceptance criteria
Actual owner-generated progress and duplicate same-sample refreshes no longer incur unnecessary full Git reconstruction, with measured reduction on equivalent scenarios and no loss of scheduler, service/status, diagnostic, mutation and recovery semantics. Each retained expensive refresh has a demonstrated reason. Existing independent observation API remains usable. Complete self-hostable replacement; no second status implementation or new authority.

## Required regressions
1. Real Git/SQLite normal worker lifecycle and idle iteration: observe phase/worker changes and exact Git/status call counts, no redundant reconstruction where data unchanged, correct new control/product discovery on subsequent poll.
2. Held worker/slow Git status observation plus stop/reset/service query, correct detached snapshot attribution, no unnecessary blocking from owner-only publication, independent mutation-time revalidation intact.
3. External control amendment/reopen, product drift, missing/unavailable Git and concurrent observation: no mixed revisions or false freshness; retry/drop/blocked diagnostics not lost or used as stale mutation authority.
4. Existing recovery, shutdown/drain/force, startup, read-only status/inspection and relevant IPC/CLI tests; compare actual before/after counts and timing. Keep O1/O2 unaffected.

## Operational end state
Focused tests, ./dev lint, git diff --check and exact-checkpoint hosted CI; document affected upgrade/readiness boundary. No production migration, runtime reinstall or product-side permission change. If disposable experiment scratch is needed, create unique independent fixture directory inside authorized execution workspace, explicitly target only fixture repositories, clean exact owned scratch and report commands/results; no external-directory bypass or retained harness. Do not run unrestricted local full suite.
