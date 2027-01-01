---
"type": "devlegate.ticket"
"title": "Establish isolated cgroup-delegated hosted proof for native worker safety"
"depends_on": ["TASK-288","TASK-245"]
---

## Milestone
0.5.8 test architecture, bounded CI capability validation; separate from test reduction and production behavior.

## Goal
Obtain truthful hosted evidence for currently capability-skipped native process/containment and rejected-launch safety tests, without weakening the existing complete exact-checkpoint CI gate.

## Context
2026-12-31 follow-up: the hosted native capability experiment is now repeatedly successful on the supported GitHub runner. The operator requests a single CI workflow rather than two separately triggered CI runs. Retain the distinct jobs and isolated runners; the experiment's separate workflow is no longer needed. This is a workflow configuration/acceptance presentation change, not a change to native containment or the test cohort.

The independent audit measured 83 skips in CI; 73 need cgroup delegation and all 73 passed in about 3.6 minutes on a disposable local environment with four distinct delegated scopes. Workers sharing one scope collide on the fixed probe directory. The audit mutation changing worker_attempt.py's rejected-launch limit from 2 to 3 passed every test actually run in normal CI but seven gated cases detected the violation. GitHub runner feasibility was not established at the initial audit; subsequent hosted candidate runs established successful delegation and the exact 72-case native proof. Real systemd escalation opt-in remains a separate capability, not a reason to pretend the cgroup job proves it.

## Required behavior

### Reopened scope: one CI workflow

- Consolidate the existing `.github/workflows/native-capability.yaml` jobs into the existing `.github/workflows/ci.yaml` (`CI`); remove the redundant workflow file and update active documentation/references to the old workflow name/path. Preserve the existing push/pull_request/manual triggers, coverage/lint and badge publication behavior, artifact identities, job-level permissions, runners, timeouts, isolated native services, exact cohort and negative-control evidence. Keep the main check and native admission jobs parallel; native proof depends on admission, not on completion of the full suite. Do not duplicate execution or move native tests into the main coverage job.
- Hosted delegation has been demonstrated, so the exact-checkpoint combined CI gate must not silently succeed as complete native proof when admission is unsupported, proof is skipped, incomplete, or fails. Keep explicit unsupported/failure evidence and artifact publication; use a clear non-success disposition for missing necessary native proof, without weakening any native or main acceptance boundary. Preserve separate job evidence. Verify existing CI consumers/acceptance documentation recognize the single workflow and do not treat a skipped native job or green main check alone as full proof.
- Keep this correction narrow: no runtime changes, no test-cohort redesign, no new runner infrastructure, no changes to native proof helper or privileges unless strictly necessary to retain the existing evidence contract. Reuse existing validation, including configuration-level checks where useful and exact-checkpoint hosted verification by the reviewer.

### Retained native capability requirements
- Inspect current genuine containment capability selection and existing CI configuration, collect exact current gated cases and identify the minimal appropriately isolated runner setup. Maintain a bounded separate parallel job lane within CI on ephemeral GitHub runners: cgroup v2 delegation only to isolated per-worker scopes, no use of self-hosted runtime, no modifications to its services or state, no broad permissions or shared writable host cgroup hierarchy. Use supported mechanisms and explicit cleanup. No live model calls and no new runner fleet. Keep the existing full coverage/lint job and its acceptance policy intact.
- The capability lane must verify actual delegation and run the explicit current selected cases, report counts/reasons and no silent skip as successful proof. Reuse existing test gate and scope fixtures; no mocks for real containment. If hosted capability cannot be established safely, report precise admission failure and documented disposable local proof commands; no green claim for an unexecuted proof, no privilege workaround. A separately distinguishable capability probe result may report unsupported, but must not label it as passing native proof or make normal CI pretend it did run. Reviewer owns hosted exact-checkpoint evidence and decides if promotion to mandatory lane is supported. Worker need not invoke or wait for hosted CI.
- Preserve the independently proven two-rejection limit and demonstrably detect mutation 2 -> 3 using appropriate delegated test(s) or an independently adequate existing deterministic semantic witness if needed. Verify scope isolation, finite timeout/teardown and no test leakage; retain real kernel evidence. Do not change product logic or shrink the gated family in this ticket.

## Acceptance criteria
One CI workflow on the exact candidate checkpoint, with parallel main/native admission jobs, dependent native proof, and unchanged coverage publication semantics. Existing coverage/lint and native proof evidence remain independently visible and valid; no second workflow and no silent green for missing mandatory native proof. Verify actual hosted job outcomes and artifacts before acceptance.

Genuine successful hosted delegation evidence, exact non-skipped selected cohort and isolation, or explicit bounded evidence of unsupported hosted capability with reproducible local route and unresolved proof clearly distinguished. Existing CI remains unchanged in authority; no test coverage waiver or skipped proof called success. Reviewer evaluates the actual hosted workflow job evidence.

## Required regressions
Capability probe and ordinary no-delegation behavior, isolated distinct per-worker scopes, exact gating/reason reporting, two-rejection negative control and existing native launch/retirement/containment cohort. Focused validation, lint and complete cumulative check. No provider requests, production changes or managed runtime resources.
