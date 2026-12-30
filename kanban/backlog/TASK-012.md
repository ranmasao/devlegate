---
"type": "devlegate.ticket"
"title": "EPIC: Isolate OpenCode adapter and make interrupted worker continuation reliable"
"depends_on": ["TASK-283","TASK-284","TASK-246","TASK-285","TASK-245","TASK-286","TASK-214","TASK-287"]
---

## Milestone
OpenCode adapter architecture and operational recovery, pulled forward from the previously deferred post-0.6 milestone in response to real self-hosted incidents.

## Goal
Complete the adapter boundary, trustworthy same-session recovery and basic operational telemetry through independently integrable prerequisites; retain generic process supervision and core authority separate from OpenCode/provider observations.

## Context
The prior monolithic adapter extraction combined command/config/tool preparation and event interpretation. Actual quota interruption and repeated validation in a new OpenCode session establish the need to pull forward these slices. Native worker admissions and sole owner remain existing architecture; there is no separate supervisor process. Minimal operational telemetry collection (TASK-214) and its read-only inspect presentation (TASK-287) are distinct prerequisites within this epic. Devlegate Lab is a separate external project, not a component, deliverable or dependency of Devlegate. Layered config and ordinary failed-ticket requeue stay separate.

## Required behavior
This is an umbrella/closure ticket using ordinary Devlegate dependency metadata. Prerequisites own preparation/resource extraction, event decoding/session observation, provider normalization, exact same-execution/session continuation, quota suspension, bounded unknown-stall policy, minimal telemetry storage and inspect presentation. Do not repeat their implementations or add framework/compatibility glue. At closure verify actual integrated producers and consumers use the single adapter and normalizer seams, generic supervisor has no superseded OpenCode-specific behavior, core owns admission/retirement/recovery policy, strict semantic egress and all packaging/hosting remain intact. Reconcile only stale current documentation or concrete missing cross-slice proof; report remaining contradictions to Architect. Do not implement another telemetry store or presentation at closure. Verify observational telemetry cannot authorize effects. No model selector, new process, migration or Lab.

## Acceptance criteria
All prerequisites DONE (not just review or accepted); integrated code/docs satisfy original extraction/static-resource goal and explicit continuation/availability and telemetry contracts, with no duplicate authority or stale paths. Preserve immutable original specifications/evidence in Git history.

## Required regressions
Independently verify dependency acceptance evidence and applicable cross-slice inert OpenCode/worker owner/packaged resource checks; add only genuinely missing integration proof. Final lint, cumulative check, hosted CI as applicable, no broad repeated audit or live inference.
