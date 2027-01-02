---
"type": "devlegate.ticket"
"title": "Consolidate worker tool IPC into service-owned runtime endpoints"
"depends_on": ["TASK-301","TASK-310"]
---

## Milestone
First independently useful capability-isolation slice; after the current operational-proportionality refactor.

## Goal
Replace per-attempt Blackboard, Change Explorer and evidence/tool socket and configuration-directory allocation in host /tmp with stable, short, project-scoped service-owned runtime endpoints, without changing role capabilities or tool behavior.

## Context
Host listing on 2027-01-01 contained 3,309 devlegate-board-* directories, 3,310 devlegate-explorer-* directories and 458 .devlegate-sockets-* directories; 68 board/explorer directories were dated that day. Top-level listing cannot prove the particular exit paths; inspect actual producers, consumers and crash fixtures. Blackboard authority is SQLite; revisions and evidence remain scoped to exact active worker. Existing test contract requires deterministic teardown outside pytest temporary trees.

## Required behavior
- Use a bounded project runtime directory, preferably validated XDG_RUNTIME_DIR, with short deterministic addresses independent of deep repository/state paths, safe ownership/mode and explicit supported fallback when unavailable. Keep operator/admin IPC separate from worker-tool IPC; do not expose admin methods through the worker endpoint. Prefer one stable worker-tool endpoint per running service; separate stable endpoints only where current distinct transport requirements make consolidation unsafe; explain any exception. No per-worker or per-tool randomly allocated host /tmp directory, no generic broker framework.
- Register/revoke the exact admitted worker capability on the existing owner/supervisor lifetime boundary, with independent peer/process identity, execution/cycle/generation and capability/tool checks; preserve current bounded request, token, revision, evidence, budget and unavailable semantics. Cross-attempt/stale/foreign clients cannot acquire authority; future multiple workers must not be conflated. No shared mutable latest-worker guess, nor permission based solely on a path or same UID. Ensure close/drain/cancellation/partial startup/restart revocation, exact stale socket recovery and absence of unrelated deletion. Preserve operator IPC status/retry/priority/receipts and cgroup lifecycle.
- Generated OpenCode configuration belongs to existing owned preparation/attempt scope, outside shared /tmp; borrowed vs dedicated cleanup remains correct. Keep packaged tools and existing install modes working. Remove superseded per-attempt channels, allocation/cleanup routes, wrappers, fixtures, old path assumptions and tests that only assert obsolete mechanics. Reuse existing independent semantic/lifetime tests, port meaningful assertions, no duplicated matrices or new generic storage.
- Fix attributable host-side test fixture leaks touched by this replacement, including service-kill cases: owning test process reaps its own runtime resources after the test; no global /tmp scanning/deletion, production migration, periodic janitor or schema change.

## Acceptance criteria
Repeated executions, orderly stop, failed preparation, cancellation and service crash/restart do not accumulate tool socket directories in host /tmp; stable endpoints are exact project-scoped and safe when service changes owner. No predecessor path alive, obsolete code/test obligations removed. Existing tool outputs and independent authority/retirement guarantees preserved. Document actual temporary path inventory before/after, measured collection delta and retained witness mapping.

## Required regressions
Extend real socket and worker tool lifecycle witnesses: two successive worker registrations and restart, stale token/foreign peer and conflicting project/tool rejection, administrator requests refused by worker endpoint, normal tools usable after resume with same logical execution. Include known owned crash/partial startup cleanup and test fixture teardown, no unrelated deletion. Test short/long path and unavailable runtime directory only at distinct behavior boundaries. Focused surviving cohorts, lint, complete cumulative check; independent hosted exact-checkpoint CI.
