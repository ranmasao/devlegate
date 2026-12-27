---
"type": "devlegate.ticket"
"title": "Preserve final processed control observation after recovered integration"
"depends_on": ["TASK-272"]
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 DONE / D007. recovery_workflow.py:217–241 stores pre-integration control sample after integration returns a new snapshot; runtime.py:13837–13842 discards _integrate_accepted return at anchor. Stale sample risk, not proof of product rollback. TASK-272 external recorder first.

## Requirements
Propagate explicitly processed actual control HEAD and matching todo fingerprint from integration through recovery. Preserve exactly attributed delivery and independently later unseen work; do not infer processed state merely from descendant ancestry. Handle later observations truthfully, no extra Git mutation or suppressed scheduler input, no idle save optimization here.

## Acceptance
Reproduce A09 D007 schedule classes (normal recovered DONE, already processed descendant, independently advanced descendant, interruption before settlement, conflicting/unknown observation). Use second-owner effect recorder and physical reopen before idle refresh; verify exact remote product, DONE and control/scheduler tuple, future unseen work eligible, no redundant push. Focused tests, lint/cumulative check; exact hosted CI.
