---
"type": "devlegate.ticket"
"title": "Populate the 0.5.8 unreleased changelog through integrated L2"
---

## Milestone

Devlegate 0.5.8 release documentation. Small documentation-only task, independent of the architecture epic.

## Goal

Populate the empty `## 0.5.8 (Unreleased)` section of CHANGELOG.md with a release-level summary of the completed work, not a worker execution or REWORK log.

## Context

The curator requested a draft for the work already integrated. The reviewed snapshot spans published v0.5.7 (`66dbe291ec01ccf0983e17222443276e775f480c`) through integrated TASK-209 (`4e7fccdcb85133a554d6fa35bc27019a9cc82dad`). The Architect reviewed the product history and current documentation. TASK-210 and later work are intentionally outside this snapshot; they can be added to the unreleased section separately when integrated. The existing CHANGELOG convention summarizes final behavior, not superseded intermediate implementations.

## Required behavior

Insert the following prepared draft immediately under the existing 0.5.8 heading, before 0.5.7. Check it against the pinned integrated source/history and documentation and correct only demonstrable factual errors or wording inconsistencies. Preserve older release entries byte-for-byte, the unreleased heading, and the version. No code, test, release-tag, packaging or workflow changes. Do not include pending or later work in this snapshot. Do not claim an operational test or deployment not established by evidence.

Safer and simpler execution recovery, richer worker tools and operator
diagnostics, Git-native ticket evolution, and improved local distribution.

### Added

- Added worker-side Change Explorer tools for virtual checkpoint history,
  bounded path inventories, single-file diffs, and whitespace/conflict
  diagnostics, including live staged, unstaged, and eligible untracked changes.
  Observations are execution-scoped, read-only, and refuse unproved history.
- Added the optional ticket blackboard for bounded, immutable research and
  handoff notes across attempts, resets, and service restarts. Notes remain
  local to the project instance and grant no workflow authority.
- Added Git-native specification amendments and curator-authorized reopening
  of completed ordinary tickets under the same ID. Preserved historical
  reports, reviews, and integrations, with fresh cycle/admission boundaries
  and review against the current specification.
- Added exact retained-prompt inspection through `inspect execution --prompt`,
  with validated assignment and project-document attribution, a component
  manifest, and local execution-log status.
- Added reset lifecycle journal messages for admission, retirement, requeue,
  and actual fresh execution start.
- Added source-only `./dev package native-install` for local Debian and Arch
  package replacement: build while registered services drain, verify the
  installed payload, and restore previously running persistent services only
  after proven shutdown. Record the restart inventory and report exceptional
  or attached sessions requiring operator action.
- Added iteration-scoped coverage badges and a maintainer-controlled,
  create-only release-branch publication helper.

### Changed

- Integrated scheduler decisions into human-readable status and made ticket,
  execution, workspace, and service inspection readable and evidence-oriented
  while preserving structured JSON/YAML output. Distinguish committed,
  observed, stale, and unavailable information.
- Shared a bounded, commit-attributed workflow projection across scheduling,
  status, inspection, and cleanup, avoiding repeated graph and ticket parsing
  without replacing fresh mutation-authority checks.
- Rebuilt worker prompts around a concise universal protocol, project
  instructions pinned to the admitted product commit, and available tools.
  Require proportionate focused worker checks, Ruff and whitespace checks,
  with independent exact-checkpoint hosted CI before acceptance.
- Unified reviewed REWORK and active product-drift transfer around isolated
  candidates, retained source checkpoints, explicit conflict confirmation,
  and owner-held generation installation with exact ref updates and replay.
  Eligible linear product advancement and proved same-base continuation
  proceed automatically; exceptional product/control lineage decisions and
  operator-abort retry holds remain explicit.
- Strengthened worker containment and retirement using an execution-specific
  delegated Linux cgroup v2 subtree, including retirement of remaining
  descendants after leader exit. Hosted workers require usable containment;
  uncertain ownership or retirement blocks continuation.
- Updated the bundled standalone interpreter to CPython 3.12.16 from pinned
  Python Build Standalone release 20261124, with exact runtime and pip license
  inventories and package validation.

### Fixed

- Preserved original execution and review attribution through in-place ticket
  amendments, repeated deferral/rescheduling, and amended continuation.
  Refused ticket-path discontinuity, stale review authority, and retry across
  an incompatible reopening boundary.
- Kept ticket log follow continuous across retry, reset, and REWORK through
  committed control observations, delayed logs/reports, and service restart.
  Execution-scoped follow does not switch attempts or wait indefinitely for
  a known ended, reportless attempt.
- Hardened reset retirement for named submodules and exact reset generation
  identity; completed resets no longer act as current authority or stale
  inspection blockers.
- Hardened stop/restart admission and terminal acknowledgement, including
  graceful-to-force escalation, exact managed-service recipient identity,
  durable manual-retry intent, and refusal of unproved worker retirement.
  Late or lost acknowledgements do not authorize duplicate or unsafe actions.
- Required current independent generation, worker retirement, report/start
  identity and applicable checkpoint/publication receipts before normal or
  replayed checkpoint/publication effects. Preserved exact remote
  acknowledgement, lost-acknowledgement recovery and retained work.
- Required explicit pre-worker ownership absence and current generation
  intent before pending continuation. Stranded normalization and forced
  retry refuse missing or conflicting ownership/generation evidence and
  remote drift, including a foreign ref where absence was expected.
- Fixed CLI broken-pipe handling to exit with status 141 without Python
  shutdown diagnostics; corrected coverage attribution for byte-identical
  wheel and extracted-package execution and native installed-payload
  recognition.

### Removed

- Removed the redundant public `plan` command and IPC endpoint; scheduler
  decisions remain available through status.
- Removed routine reconciliation stage commands and in-place execution
  rewrite paths. Retained explicit `reconcile resolve`,
  `reconcile authorize-product`, and `reconcile control` for decisions
  that require operator intent.
- Removed unbound live checkpoint/publication fallbacks and obsolete
  stage-less/pre-checkpoint stranded normalization, legacy retry projection,
  and implicit pre-worker ownership-marker migration. Historical settled
  evidence remains readable; unsupported active states must be settled with
  the old runtime before upgrading.

## Acceptance criteria

CHANGELOG.md is the only modified file, the previously empty 0.5.8 section is populated with the supplied release-level draft (or narrowly justified factual corrections), and the earlier release history is unchanged. No final release date or claims of L3/L4 completion.

## Required regressions

Documentation-only: verify the changed-file list, exact preservation of all earlier entries, no obsolete/superseded feature claims, and git diff --check. Follow the normal focused validation and Ruff contract; no new tests or redundant local full suite. Exact hosted CI remains the independent review gate.

## Operational end state

No runtime or state changes, migration, version bump or release publication. Normal Devlegate review and integration.
