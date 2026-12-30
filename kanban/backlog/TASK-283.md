---
"type": "devlegate.ticket"
"title": "Extract OpenCode launch configuration and packaged tool materialization"
---

## Milestone
OpenCode adapter epic, independently integrable foundation; 0.5.8.

## Goal
Move OpenCode-specific process preparation and tool materialization out of generic WorkerSupervisor while retaining exactly one existing supervision/owner path.

## Context
The current worker supervisor mixes generic OS-process lifecycle with OpenCode-specific command/environment/config creation and reporting tool materialization. A07 identifies the coupling; configuration lifetime hardening is already separate. The project is self-hosted.

## Required behavior
Introduce a narrow explicit OpenCode adapter module/package selected through the current harness configuration. Move command construction, OpenCode-only configuration/environment preparation and tool materialization to it; move embedded OpenCode reporting/tool JS/TS artifacts that are generated inline into normal packaged resources with deterministic materialization. Preserve actual existing tool interfaces (strict local submission acknowledgement, Change Explorer, Blackboard), configuration ownership, cleanup, access and trust boundaries. Generic supervisor owns spawn/identity, pipe drain, signals, containment, retirement, and generic result delivery. No new process, harness plugin framework, Node/npm dependency, model selector, provider classification, session resume policy, telemetry store or compatibility/migration path. Do not copy predecessor logic; retire the replaced paths. Keep transport decoding as the explicit next slice, not a second implementation.

## Acceptance criteria
The existing OpenCode route uses the extracted preparation seam in all supported hosting forms; static reporting resource is included in all supported packages and materialized correctly. No behavior changes to egress, native launch or process retirement. No runtime schema change.

## Required regressions
Actual installed/package resource preparation and existing command/config/worker tool regressions, malformed and duplicate reporting events, drain/termination/startup and native launch tests at affected seams; packaging fixtures for supported distributions. Final focused checks, lint and complete cumulative check; independent hosted CI. No live inference or production resources.
