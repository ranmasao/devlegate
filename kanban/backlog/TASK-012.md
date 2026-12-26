---
"type": "devlegate.ticket"
"title": "Isolate the OpenCode adapter from worker supervision"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. A07 confirms supervisor/adapter/private-owner coupling; A10 CONFIG is a distinct lifetime defect owned by TASK-270. Preserve the existing sole owner and attempt model. Treat code-navigation exposure (TASK-275) as optional read-only development tooling; no language-specific analysis in the generic supervisor. Reuse the new boundaries when integrated, do not redo their fixes. Deferred milestone remains.

## Post-audit scope and scheduling — 2026-11-28

Phase III does not authorize a separate execution-supervisor process. This ticket remains the OpenCode adapter versus generic worker-supervision boundary, not a process-lifetime redesign. Rebaseline installed runtime and tool contracts when scheduled; preserve current containment, reporting, worker tools and all hosting forms. Do not expand the scope into P2 worker survival or a new supervisor protocol.

## Milestone

Post-0.6 architecture cleanup.

## Goal

Separate OpenCode-specific command, configuration, event, and tool-adapter behavior
from generic worker process supervision, and ship the Devlegate reporting tool as a
static packaged resource instead of an embedded Python string.

## Context

WorkerSupervisor currently owns both generic OS process lifecycle concerns and
OpenCode-specific protocol/configuration details. It also generates
`devlegate_report.ts` inline from Python for every execution.

This is acceptable for 0.6, but it makes the runtime boundary harder to reason about
and obscures the fact that the reporting tool is an OpenCode adapter artifact rather
than Python business logic.

The work is intentionally deferred until after 0.6.

## Required behavior

- Generic worker supervision remains responsible for spawn/termination, process
  identity, signals, drain, logging, and transport ownership.
- OpenCode-specific command construction, environment/config preparation, JSON event
  interpretation, and tool materialization move behind an explicit adapter boundary.
- The Devlegate reporting tool is stored as a normal packaged static resource and
  materialized into the temporary OpenCode config directory at execution time.
- Core worker semantic validation remains owned by Devlegate rather than trusting
  OpenCode-side schema validation alone.
- Do not introduce Node/npm/TypeScript tooling as a Devlegate runtime dependency
  merely because OpenCode consumes a JS/TS tool artifact.
- Avoid designing a generalized multi-agent plugin framework unless concrete
  requirements justify it.

## Acceptance criteria

- WorkerSupervisor no longer contains embedded OpenCode tool source or OpenCode
  protocol-specific construction beyond the connector seam.
- The packaged reporting tool is present in all supported distribution forms and is
  materialized deterministically for OpenCode executions.
- Existing worker egress semantics and trust boundaries remain unchanged.
- Devlegate runtime remains stdlib-only.
- Tests prove packaging/materialization and connector behavior without requiring a
  separate Node toolchain in the normal Python test path.

## Required regressions

- Given an installed/package-resource environment, preparing an OpenCode execution
  materializes the exact packaged reporting tool.
- Given malformed or duplicate OpenCode reporting events, Devlegate still rejects
  them through its own worker-egress validation.
- Given worker termination/drain/recovery paths, extracting the OpenCode adapter does
  not change process ownership or cleanup behavior.
