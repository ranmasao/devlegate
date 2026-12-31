---
"type": "devlegate.ticket"
"title": "Establish isolated cgroup-delegated hosted proof for native worker safety"
"depends_on": ["TASK-288"]
---

## Milestone
0.5.8 test architecture, bounded CI capability validation; separate from test reduction and production behavior.

## Goal
Obtain truthful hosted evidence for currently capability-skipped native process/containment and rejected-launch safety tests, without weakening the existing complete exact-checkpoint CI gate.

## Context
The independent audit measured 83 skips in CI; 73 need cgroup delegation and all 73 passed in about 3.6 minutes on a disposable local environment with four distinct delegated scopes. Workers sharing one scope collide on the fixed probe directory. The audit mutation changing worker_attempt.py's rejected-launch limit from 2 to 3 passed every test actually run in normal CI but seven gated cases detected the violation. GitHub runner feasibility is not established. Real systemd escalation opt-in remains a separate capability, not a reason to pretend the cgroup job proves it.

## Required behavior
- Inspect current genuine containment capability selection and existing CI configuration, collect exact current gated cases and identify the minimal appropriately isolated runner setup. Develop a bounded separate parallel hosted proof lane on an ephemeral GitHub runner, if feasible: cgroup v2 delegation only to isolated per-worker scopes, no use of self-hosted runtime, no modifications to its services or state, no broad permissions or shared writable host cgroup hierarchy. Use supported mechanisms and explicit cleanup. No live model calls and no new runner fleet. Keep the existing full coverage/lint job and its acceptance policy intact.
- The capability lane must verify actual delegation and run the explicit current selected cases, report counts/reasons and no silent skip as successful proof. Reuse existing test gate and scope fixtures; no mocks for real containment. If hosted capability cannot be established safely, report precise admission failure and documented disposable local proof commands; no green claim for an unexecuted proof, no privilege workaround. A separately distinguishable capability probe result may report unsupported, but must not label it as passing native proof or make normal CI pretend it did run. Reviewer owns hosted exact-checkpoint evidence and decides if promotion to mandatory lane is supported. Worker need not invoke or wait for hosted CI.
- Preserve the independently proven two-rejection limit and demonstrably detect mutation 2 -> 3 using appropriate delegated test(s) or an independently adequate existing deterministic semantic witness if needed. Verify scope isolation, finite timeout/teardown and no test leakage; retain real kernel evidence. Do not change product logic or shrink the gated family in this ticket.

## Acceptance criteria
Genuine successful hosted delegation evidence, exact non-skipped selected cohort and isolation, or explicit bounded evidence of unsupported hosted capability with reproducible local route and unresolved proof clearly distinguished. Existing CI remains unchanged in authority; no test coverage waiver or skipped proof called success. Reviewer evaluates the actual hosted workflow job evidence.

## Required regressions
Capability probe and ordinary no-delegation behavior, isolated distinct per-worker scopes, exact gating/reason reporting, two-rejection negative control and existing native launch/retirement/containment cohort. Focused validation, lint and complete cumulative check. No provider requests, production changes or managed runtime resources.
