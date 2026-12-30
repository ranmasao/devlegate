---
"type": "devlegate.ticket"
"title": "Eliminate obsolete skipped tests and make capability-gated validation explicit"
"depends_on": ["TASK-283"]
---

## Milestone
Post-audit test-suite debt reduction; independent bounded follow-up before the broader requirement-first test-proof audit.

## Goal
Remove tests and collected parameter combinations that have no distinct current proof purpose; make every retained skip explainable and make meaningful production-boundary validation visible rather than silently absent from normal CI.

## Context
A recent full hosted run on the OpenCode adapter candidate reported 3955 passed, 14 failed and 83 skipped over approximately 57 minutes. The failed adapter/packaging checks are handled separately. The CI summary did not print skip reasons or counts by reason. Static inspection found a large real delegated cgroup gate in tests/test_no_start_retry.py (13 collected cases using the gated held fixture plus 21 admission-cut cases), tests/test_launch_policy_evidence.py (12 cases), tests/test_ticket_reset.py, tests/test_worker_retirement.py, tests/test_worker_attempt_store.py and other native-boundary tests; explicit systemd and OpenCode gates also exist. These static counts are leads, not measured per-reason hosted results. In tests/test_rework_handoff.py::test_reviewed_route_effect_measurement, five same-base combinations are deliberately skipped because material installation measurement requires an advanced base; these are candidates for removal from collection rather than runtime skips. Check whether the measurement itself still has a maintained proof or reproducibility purpose. Rebaseline on the current integrated product.

## Required behavior
- Inventory collected skip decisions by concrete node/family, reason, required behavior/proof, condition, and actual validation route. Use collection and focused runs with pytest skip summaries; avoid rerunning the whole suite solely to inventory it. Enable short skip-reason reporting (e.g. -rs) in the existing hosted check without changing the exact-checkpoint acceptance policy or suppressing tests. Distinguish proven observations from static estimates.
- Remove unreachable/inapplicable parameter combinations from the actual case list (including the five material-measurement combinations if still present); delete obsolete or genuinely redundant tests only with a concrete requirement/proof rationale. Retain the applicable cases and meaningful assertions. Do not simply replace skip with deselection, xfail, blanket mocks or ignore flags to achieve a lower count.
- Distinguish environment-required kernel/systemd/OpenCode/locale/Git capability proof from ordinary semantic proof that can reliably run with existing deterministic fixtures. Where a bounded change can preserve the same independent semantic guarantee using existing fixtures, remove needless environment gating and retain representative genuine real-boundary proof. For meaningful tests requiring capabilities unavailable in ordinary CI, document their exact supported validation route and missing proof; use existing opt-in/capability mechanisms. No new runner fleet, external model requests, production changes, broad CI redesign, or wholesale test rewrite in this slice. If full proof requires independently provisioned infrastructure, state that gap and propose a separate bounded follow-up; do not claim a green default run proved it.
- Reconcile findings with the broader requirement-first test audit; do not repeat the audit or introduce another permanent historical test-statistics document. Update concise current test guidance only when necessary.

## Acceptance criteria
Actual retained skip classes are attributable, with CI reasons visible and a clear execution route for each material retained proof or explicit unresolved capability gap. Invalid collection cases and demonstrably obsolete tests are removed, not hidden. Meaningful production-boundary and safety assertions remain intact. Record before/after collected cases, skip disposition, evidence and focused actual results in the structured report.

## Required regressions
- Verify valid combinations of the measurement case family remain collected and run, while impossible combinations are no longer collected (or explain the justified replacement/removal of the whole measurement).
- Demonstrate the affected capability-gated groups' retained semantic cases, including real Git/SQLite/reopen behavior where required; preserve real kernel and systemd proof independently of deterministic providers. Verify no hidden unconditional skip or false passing result.
- Verify skip reasons are visible on normal hosted test failure/summary and exit behavior stays unchanged. Applicable focused tests, lint, complete cumulative check; independent hosted exact-checkpoint CI remains the acceptance gate.
