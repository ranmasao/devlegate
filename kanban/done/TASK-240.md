---
"type": "devlegate.ticket"
"title": "Isolate package metadata and stdout regression tests under parallel CI"
---

## Milestone
TASK-213 early independent test-infrastructure correctness, 0.5.8; not the final TASK-168 suite audit.

## Goal
Remove the shared-environment instability exposed by the real CLI stdout regression without weakening the stdout contract or adding redundant tests.

## Context
At integrated product edf7b3d65ac63f370948a8acc5b4215626453693, CI run 47197884033 attempt 1 job 144580981543 failed only tests/test_cli_broken_pipe.py::test_consuming_pipe_preserves_output[console-args0]; attempt 2 passed unchanged. Both subprocesses exited 0; first JSON distribution fields direct_url/editable/installer were unknown, second present/yes/pip. The test compares independent version observations byte-for-byte, with ROOT/src in PYTHONPATH. runtime_identity._package_identity uses importlib.metadata.distribution and rejects metadata not bound to the imported package. Competing source egg-info versus installed dist-info is a hypothesis, not a proved writer. Existing test_status_consuming_pipe already compares real stdout paths with an isolated project.

## Required behavior
Trace actual shared packaging/build/cleanup writers and lookup paths; attempt a bounded causal reproduction using disposable inputs and explicit synchronization where appropriate. Ensure tests do not mutate a shared checkout's or active test interpreter's package metadata in a way that changes other tests' observations. Fix identified isolation defects at their source. Keep sufficient real module/console stdout tests for closed reader exit 141, buffered/unbuffered paths, successful consuming output and unrelated error propagation. Prefer deleting redundant version comparisons if remaining coverage proves the same stdout guarantee, or use stable isolated input if a distinct guarantee exists. Do not mask failures with retries, ignored JSON fields, sleeps, increased timeouts, disabled xdist or blanket serialization. Do not change runtime identity behavior unless an independently established product defect requires separate review; report such a defect rather than broadening this task. No general test rewrite, new packaging architecture, runtime deployment or migration.

## Acceptance criteria
- Report exact cause if reproduced, otherwise distinguish source-confirmed hazards from unknown incident causation; show actual before/after isolation boundary and why remaining tests prove stdout semantics.
- No identified test writer changes shared metadata across parallel workers; remove obsolete/redundant coverage rather than duplicate it.
- Focused real subprocess checks and representative parallel execution pass; exact checkpoint hosted CI required by existing review policy. A green rerun alone is not causal proof.

## Required regressions
- Real module and console entrypoints: closed reader produces 141 without spurious stderr; consuming reader and file output agree for the same stable input; unrelated I/O and command errors remain visible.
- For any identified shared metadata writer, exercise concurrent or explicitly interleaved packaging/metadata observation and verify the writer's changes remain isolated, without mutating actual developer installation. Prefer existing tests and fixtures; add only distinct causal proof.
- Preserve existing independent runtime identity and packaging validation coverage.
