---
"type": "devlegate.ticket"
"title": "Strengthen cross-owner replay witnesses and negative controls"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 WITNESS / D010. tests/test_candidate_owner.py restart spy and tests/test_cli_topology.py descendant wait use first-owner or already-present file observations that can miss skipped recovery/duplicate effect. Rebaseline exact affected parametrizations.

## Requirements
Test-only change. External recorder installed before both owners captures every request separately from accepted native mutations; require actual reopened second-owner recovery and exact remote OIDs/delivery/DONE. In disposable local repos with inert workers, prove negative controls falsify tests when second recovery is skipped and when redundant successful push is injected. Avoid wall-clock-only assertions, preserved first-owner events as sole oracle or broad new framework.

## Acceptance
Replace the two weak oracles, show both negative controls fail for intended reasons, normal recovery passes, first DONE and descendant correctly attributed, second owner independently observed. Focused checks/lint/cumulative diff; no product change. This is prerequisite for TASK-276.
