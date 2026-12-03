---
"type": "devlegate.ticket"
"title": "Keep native-install progress rendering free of asynchronous child output"
---

## Milestone
0.5.8 native packaging usability defect. Independent of the pending upgrade-readiness correctness issue.

## Goal
While native-install is building a package and displaying its TTY progress bar, routine component or background child output must not overwrite or advance its terminal line. Retain the existing detailed diagnostics and real interactive installer behavior.

## Context
Curator observed at least one apparent stage interrupt the progress bar and cause subsequent rendering on another line. At product 1d49d6275b9cc55a20824cbc9713a2859f820f3e, tools/native_install.py:580–586 starts asynchronous devlegate stop clients before the build (around 815–825) with inherited stdout/stderr. Their CLI emits normal stop/drain messages. tools/build_distribution.py:1405–1446 redirects Python stage streams into build evidence for TTY, but cannot redirect already inherited child OS descriptors. This is a concrete leak path, not a confirmed reproduction of the curator's exact line. ProgressReporter owns the semantic display already.

## Required behavior
- Close the asynchronous stop-client stdout/stderr leak while preserving parallel graceful drain and package build, actual stop exit/receipt/retirement verification, and failure/restoration semantics. Direct child output to existing install diagnostics or per-client files under the existing native-install output directory; keep diagnostics discoverable on failure. No unread PIPE that could block a child, no global fd redirection affecting renderer or interactive commands.
- Check actual native build component subprocess output boundaries; close any other concrete bypass during progress rendering, not hypothetical broad refactoring. Routine stage output goes to evidence; semantic events go to the existing renderer. Keep final result, actionable error messages and deliberate confirmations/sudo/package-manager interaction outside the active progress line. Preserve existing non-TTY line/evidence behavior.
- If reproduction demonstrates a renderer line-width/wrapping defect, correct the narrow cause as well. Do not redesign progress infrastructure, change the frozen plan/stage counts, hide failures, modify product runtime or add a new lifecycle/update protocol.

## Acceptance criteria
Actual background child stdout/stderr cannot interrupt active TTY build progress. Details remain retrievable, including nonzero child diagnostics. Existing concurrency, installer/restore outcomes and progress semantics are unchanged. Keep diff proportional to this small UI defect.

## Required regressions
Adapt existing tests/test_native_install.py (real stop client and build overlap) to demonstrate a real delayed child writing stdout/stderr during a progress render without direct terminal leakage, including retained diagnostics and unchanged exit/stop proof. A small disposable subprocess or an adapted existing fixture is sufficient; do not perform a full native build/install solely for this regression. Retain existing tests/test_distribution_graph.py TTY success/failure, narrow width and noninteractive output checks; add only missing targeted coverage. Run affected focused tests, lint, diff check and exact-checkpoint hosted CI. No unrestricted local suite.