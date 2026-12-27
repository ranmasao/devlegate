---
"type": "devlegate.ticket"
"title": "Close worker-owned configuration scratch on all pre-launch exits"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 CONFIG / D003. At anchor worker_supervisor.py:1024–1037 creates dedicated mkdtemp before cleanup; early tool/plugin writes and drain refusal around 1100–1107 precede try/finally around 1142. Independent of TASK-012 adapter extraction or no-start routing.

## Requirements
Begin cleanup ownership immediately after dedicated allocation; close it on setup exception, cancellation/refusal and ordinary completion. Distinguish dedicated directory from borrowed externally supplied blackboard/config directory; never delete borrowed or unrelated paths. Keep exact process launch/retirement, report and drain semantics. No scavenger, generic temp store or new lifecycle state.

## Acceptance
Inject each relevant file/setup failure and drain before spawn with inert worker; verify one cleanup attempt per dedicated allocation, no invocation on pre-spawn refusal, borrowed config and outer owner untouched. Verify normal report/cleanup and existing exception behavior. Focused tests, lint, cumulative diff check; hosted exact CI reviewer-owned.
