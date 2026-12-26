---
"type": "devlegate.ticket"
"title": "Reconcile loaded systemd unit on equal-file installation retry"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 RELOAD / D009. systemd supervisor install/classify has an equal-file shortcut; file equality cannot prove daemon-reload succeeded after a previous replacement. A09 observed the distinct manager boundary; recheck actual current host installation/CLI callers.

## Requirements
After normal exact owned-unit and manager checks, equal-file installation retry must issue required daemon-reload and propagate failure. Do not rewrite unchanged unit, start/restart services, infer readiness, weaken foreign refusal or change registry lock semantics. TASK-267 separately owns mixed-schema native-install.

## Acceptance
Fake manager replacement then reload failure; retry equal content reloads once, repeated failure remains failure, successful retry reconciles. Foreign unit refuses without effects; no start/restart implied, no extra replacement. Test scoped manager and install paths, lint/cumulative diff; reviewer CI.
