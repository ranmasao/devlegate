# Changelog

This file records notable product changes by release. Entries are ordered from
the current release back to the first working release. Each entry describes
behavior shipped by that release; implementation steps superseded before a
release are not separate product changes.

## 0.5.8 (Unreleased)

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
  manifest and independently proved saved-prompt components.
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

- Integrated scheduler decisions and associated reset progress into status and made ticket,
  execution and workspace inspection readable and evidence-oriented
  while preserving structured JSON/YAML output. Distinguish committed,
  observed, stale, and unavailable information.
- Shared a bounded, commit-attributed workflow projection across scheduling,
  status and cleanup, avoiding repeated graph and ticket parsing
  without replacing fresh mutation-authority checks.
- Retained exact report-publication and review-disposition relations beside the
  admitted execution and cycle: the final lifecycle commit, committed report
  and artifact blobs, reviewed specification, publication kind, and immutable
  ACCEPT/REWORK decisions with their smallest verified applicability state.
  Live rework and accepted-integration selection use these facts instead of
  re-walking report and disposition history; Git keeps the canonical bytes.
- Reduced ordinary ticket inspection to exact requested and direct-dependency
  reads, and execution inspection to canonical report/review attribution without
  historical artifact materialization or default local prompt/intent probes.
  Unified service diagnostics under status; machine output skips human rendering.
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

## 0.5.7 -- 2026-11-17

Safer execution recovery, operator inspection and reset, reviewed abandonment,
and clearer diagnostics and development packaging.

### Added

- Added read-only `devlegate inspect ticket|execution|workspace|service` views
  for specifications, execution and review history, workspace identity, and
  evidence gaps through the running service.
- Added `devlegate reset <ticket-id>` to cancel the ticket's owned worker,
  discard its old workspace, and queue a fresh attempt against current product
  HEAD, preserving the specification and historical execution evidence across
  restart and repeated requests.
- Added `devlegate workspace ls`, bounded `workspace prune` preview/apply, and
  automatic done-ticket worktree and ref cleanup. Cleanup required proven
  resource ownership and integration, retained audit history, and reported blockers.
- Added reviewed abandonment requests and the non-runnable `abandoned` state,
  with evidence analysis, independent review, and resource retirement without
  product integration. Added `devlegate abandonment-recover` for uncertain analyst
  ownership and publication conflicts. Abandoned tickets never satisfied
  dependencies; existing projects required a published `ABANDONED_PATH` directory.
- Added `devlegate upgrade-templates` with read-only `--check` support to update
  unmodified managed role templates while refusing customized conflicts.
- Added private exact-prompt diagnostics and service-log records of prompt
  persistence and delivery to help diagnose worker launches.
- Added `./dev package <target> --ticket <ticket-id>` for local dogfooding from
  a verified worktree snapshot or latest attributable retained checkpoint, with
  the service stopped and execution resources preserved.

### Changed

- Strengthened execution ownership checks before recovery, publication, and
  cleanup, retaining historical resources without independent generation evidence.
  Hardened Git authority and ref updates against observation errors, concurrent
  changes, and shutdown without overwriting retained evidence.
- Strengthened worker, Architect, and Reviewer contracts for whole-ticket
  completion, critical-path priorities, retained work, and truthful outcome claims,
  keeping Git lifecycle and workflow publication under Devlegate ownership.
- Made CLI tables terminal-width-aware with stable redirected output, and log
  selection explicit through `--tail`/`-t`, `--all`, and optional marker suppression.
  Ticket tails shared one budget across executions.
- Made `./dev setup` initialize and synchronize recursive submodules to recorded
  pins without overwriting unsafe local changes. Aligned existing Debian and Arch
  package builds and validation on Git, glibc, and GCC unwind runtime dependencies.

### Fixed

- Preserved immutable, attributed review feedback and dirty rework progress,
  including untracked files, across interruptions without changing specifications or
  duplicating workers. Missing or invalid review evidence, uncertain ownership,
  and altered lineage remained launch blockers; feedback-free fallbacks were removed.
- Allowed proven compatible control and clean product advancement through
  recovery and accepted integration while retaining conflict and publication checks.
- Preserved forced-stop manual-retry intent during concurrent saves and the
  execution base after reconciliation errors. Distinguished cancelled admission
  requests from timed-out requests whose outcome remained unknown.
- Kept superseded failures in history without obscuring current or unrelated
  failures, and exposed cleanup freshness, blockers, and partial removal outcomes
  with less frequent idle history scans.
- Kept log follow bound to the selected execution until its report, or to the
  selected ticket through later attempts and integration until done, without
  interference from unrelated malformed reports.
- Bounded redundant OpenCode LSP diagnostic metadata without disabling LSP or
  changing agent-visible tool output.
- Fixed initial control bootstrap with absent refs and orphan-worktree creation
  on supported Git versions before 2.42. Kept packaging failure diagnostics visible
  even with redirected output.

## 0.5.6 -- 2026-10-13

Safer lifecycle recovery and complete distribution proofs.

### Added

- Added an execution-scoped manual-retry barrier for explicitly forced service
  stops, while keeping ordinary shutdown and process loss distinct from operator
  abort.
- Added deterministic Arch-family x86_64 package assembly and validation from
  the validated standalone payload.
- Added source/submodule preflight before distribution builds and direct
  standalone build and proof paths with deterministic package validation.

### Fixed

- Preserved safe continuation intent across forced service interruption and kept
  recovery fail-closed when ownership, provenance, generation, or workspace
  identity cannot be proven.
- Kept recoverable workspace-preparation failures visible to the service instead
  of terminating the hosted runtime.

## 0.5.5 -- 2026-09-28

Operationally hardened self-hosting, recovery, observability, and distribution
for reliable local agent orchestration.

### Added

- Added a safe automatic retry when zero-delta execution detects verified
  descendant product drift, while preserving the original report and machine
  provenance.
- Added human-readable generated commit history without losing machine
  provenance, plus coherent live status, active execution-log access, and
  accurate scheduler blocking diagnostics.
- Added worker and service-host environment isolation and diagnostics for
  externally supervised readiness and hosting.
- Added detailed semantic package-build progress and hardened Debian/package
  metadata, while excluding vendored NanoYAML from Devlegate coverage metrics.
- Added universal worker handoff through review and accepted finalization,
  including zero-product-delta accepted completion and durable long-form
  reports.
- Added bound pre-worker execution-workspace recovery, durable standalone launch
  identity, bidirectional managed-systemd and host representation
  reconciliation, and end-to-end operator-recovery continuation with coherent
  recovery status.

### Fixed

- Kept no-drift, divergent-history, unpublished-worker, and ticket-state races
  on fail-closed or reconciliation paths while hardening recovery boundaries.

## 0.5.4 -- 2026-09-26

Operational project hosting, durable lifecycle compatibility, and release-proof tooling.

### Added

- Added explicit service and execution log access, registered project addressing, and per-user host installation.
- Added systemd user supervision with automatic project hosting and
  standalone/Debian distribution proof tooling. Binary asset publication was a
  release-policy decision for the 0.5.4 release line, not a claim that the
  proof tooling was unavailable.

### Changed

- Made service relaunch identity distribution-neutral and systemd unit authority compact, while retaining compatibility with legacy persisted units.
- Hardened reproducible standalone and Debian packaging, including direct installation of the Debian executable at `/usr/bin/devlegate`.

### Fixed

- Fixed lifecycle/systemd compatibility and error handling so managed stop and restart use authoritative units and report operational failures without tracebacks.

## 0.5.3 -- 2026-09-23

Checkpoint-aware service lifecycle, explicit execution retirement, and distribution hardening.

### Added

- Added checkpoint-aware `devlegate restart` for self-managed services, preserving service authority through graceful worker completion and replacement startup.
- Added `devlegate drop` to explicitly retire blocked executions without applying them while preserving worker reports and checkpoint provenance.

### Changed

- Made graceful service stop and restart respect worker checkpoint boundaries and durable lifecycle ownership before relinquishing service authority.
- Hardened licensing and package-distribution boundaries for Devlegate core, copyable default templates, and the vendored NanoYAML dependency.

### Fixed

- Fixed lifecycle response and wakeup ordering so completed lifecycle state cannot regress and accepted stop or restart requests cannot be delayed by a lost wakeup until the next polling interval.
- Hardened execution-drop recovery and cleanup, including submodule worktrees and restart recovery after partially completed retirement.

## 0.5.2 -- 2026-09-21

Service runtime consolidation, diagnostics, and authority hardening.

### Added

- Exposed the loaded version and informational PID of the running service in ping and status output, including client/service mismatch warnings.
- Persisted the latest terminal service failure for offline status reporting.

### Changed

- Unified background, foreground, and single-iteration operation around one service-host execution model.
- Scoped retry and automatic-resume authorization to individual scheduler iterations.
- Simplified status projections to expose scheduler eligibility and one structured blocking reason per todo ticket.
- Routed hosted repository authority through the service owner thread and published read-only IPC views.
- Declared Linux as the supported platform for hosted 0.5 execution.

### Fixed

- Hardened background service startup against managed-checkout import shadowing.
- Removed obsolete runtime and compatibility seams after the service-host refactor.

## 0.5.1 -- 2026-09-20

Status, lifecycle, and test hardening.

### Changed

- Improved finite CLI output and status reporting, including concise human output
  and YAML/JSON machine formats.
- Added parallel test/coverage execution and reduced repeated Git setup in the
  test suite.

### Fixed

- Prevented managed repositories from shadowing Devlegate's bundled NanoYAML
  dependency and updated the bundled version to NanoYAML 0.2.1.
- Hardened accepted-ticket integration and recovery so dependent work cannot
  start before integration completes.
- Fixed automatic-resume authorization leaking into later scheduler iterations
  and terminating the service after successful recovery.

## 0.5.0 -- 2026-09-17

Persistent service execution, separated runtime state, and reproducible source distribution.

### Added

- Added a persistent service that owns workflow execution, with CLI clients using local IPC for status and supported operations.
- Added the final service commands: bare `devlegate`, `devlegate foreground`, `devlegate once`, and `devlegate stop`.
- Added SQLite-backed runtime state separate from product history and workflow control history.
- Added interruption recovery, explicit retry, product-base reconciliation, and same-base resume for retained execution progress.
- Added NanoYAML 0.2.0 flow-sequence support for managed workflow data.
- Added CI coverage reporting and publication of the coverage badge.
- Added an explicit distribution model covering Devlegate core, copyable default templates, and the separately licensed NanoYAML dependency.
- Added deterministic full-source release packaging and validation for source trees containing gitlinks.

### Changed

- Separated product, control-plane, and per-ticket execution state and workspaces while keeping Devlegate responsible for lifecycle ownership.
- Routed service-owned status, planning, retry, reconciliation, and shutdown operations through the local service boundary.
- Made full-source archives reproducible and provenance-bearing, with normalized metadata and pinned recursive submodule content.
- Finalized public CLI and service terminology and made repeated service startup requests idempotent when a healthy owner already exists.

### Fixed

- Hardened service ownership, IPC lifecycle, shutdown, retry, reconciliation, and restart handling so recoverable interruptions do not duplicate or lose execution state.

### Removed

- Removed the public `run` and `daemon` service command forms and retired obsolete compatibility seams.

## 0.4.0 -- 2026-09-01

Control-plane isolation and Devlegate-owned execution lifecycle.

### Added

- Added an independent control branch and Devlegate-owned control worktree outside the product checkout.
- Added isolated per-ticket execution worktrees and durable execution branches with lineage binding to product and control revisions.
- Added a typed worker report boundary and durable execution evidence owned by Devlegate.
- Added the `accepted` workflow state and serialized ancestry-only integration of accepted checkpoints into product history.
- Added explicit failed-execution retry with stale-attempt and current-admission validation.
- Added project bootstrap and rendering commands, project-context routing, and packaged Architect and Reviewer protocol artifacts.

### Changed

- Moved canonical workflow state and Git lifecycle ownership off the worker and out of the product checkout.
- Made review and accepted work serial boundaries, and made only `done` work satisfy dependencies.
- Made bootstrap adapt to project-owned documentation and templates instead of overwriting them.

### Fixed

- Failed closed on invalid control topology, worker mutations, publication races, unsafe execution workspaces, malformed reports, divergent integration, and invalid bootstrap state.

### Removed

- Removed obsolete automatic recovery phases, generated-artifact staging, and dead compatibility state from the earlier single-checkout workflow.

## 0.3.0 -- 2026-08-25

Immutable planning, read-only observability, and stricter product boundaries.

### Added

- Added read-only `status` and `plan` commands for workflow, repository, runnable-work, and blocked-work observations.
- Added immutable execution plans carrying the observed repository identity and exact selected-ticket authority into execution.
- Added GitHub Actions CI using the repository-local setup and validation path.

### Changed

- Made observation, planning, and execution use consistent workflow and Git snapshots, including managed-directory state.
- Kept polling alive for blocked workflows while refusing unsafe execution and bounded worker event input before parsing.

### Fixed

- Hardened pending-execution reconciliation, snapshot freshness, runtime branch validation, recovery admission, and unknown-state handling.

### Removed

- Removed the legacy shell runtime, implicit command forms, unbound pending compatibility, and obsolete launcher scaffolding.

## 0.2.4 -- 2026-08-24

Structured tickets, deterministic dependency scheduling, and worker-output safety.

### Added

- Added restricted NanoYAML ticket metadata with canonical ticket identity and explicit backlog, todo, review, and done workflow paths.
- Added dependency validation, cycle detection, and deterministic selection of one runnable ticket whose dependencies are done.
- Added persisted selected-ticket identity and body binding for restart and recovery.

### Changed

- Switched worker execution to headless structured events and rendered worker output as inert terminal data.
- Restricted worker input to the selected assignment and required execution context.

### Fixed

- Prevented terminal-control injection and invalid ticket or dependency graphs from reaching worker execution, and hardened selected-ticket recovery across restart.

## 0.2.3 -- 2026-08-22

Observability and work-generation hardening.

### Added

- Added work-generation identity derived from the observed remote revision and todo contents.
- Added richer dirty-tree and divergent-history diagnostics with persisted generation handling.

### Changed

- Allowed valid local-ahead pending executions to survive restart when their ancestry remained provable.
- Made remote changes and todo changes independently produce new work generations.

### Fixed

- Prevented repeated dispatch of unchanged blocked work, hardened pending-revision reconciliation, and restored exact terminal state after worker execution.

## 0.2.2 -- 2026-08-22

Recovery, synchronization, and preflight hardening.

### Added

- Added side-effect-free preflight checks, user-level state defaults, and deterministic interruption handling during recovery.

### Changed

- Bound pending synchronization to exact persisted revisions and replaced message heuristics with ancestry-based Git reasoning.

### Fixed

- Prevented stale revisions and ambiguous history from being reused, and hardened restart, state-directory, and startup validation before side effects.

## 0.2.1 -- 2026-08-22

Persistent execution state and recovery.

### Added

- Added atomic per-repository state for synchronization and execution intent, including persisted merge-to-agent handoff.
- Added bounded dirty-work recovery, configurable recovery prompts, prompt-variable substitution, and state-directory configuration.

### Changed

- Distinguished normal and recovery execution in durable lifecycle state.

### Fixed

- Preserved synchronization intent across interruption, made state writes atomic, and improved recovery and startup failure visibility.

## 0.2.0 -- 2026-08-22

Python runtime and package distribution for the original bootstrap behavior.

### Added

- Added an installable Python package, `devlegate` console entry point, and `python -m devlegate` support.
- Added the repository-local `dev` helper for setup, checks, linting, execution, and cleanup.
- Added parity tests, Ruff configuration, and explicit development dependencies.

### Changed

- Replaced the shell runtime with Python while preserving polling, synchronization, locking, and OpenCode delegation behavior.
- Kept the shell entry point as a compatibility wrapper and moved development to a local editable environment.

### Fixed

- Hardened helper launchers and added parity coverage for synchronization, agent failures, environment files, and single-pass execution.

## 0.1.0 -- 2026-08-21

First working bootstrap release.

### Added

- Added a foreground polling orchestrator for a configured Git checkout with remote revision observation and fast-forward synchronization.
- Added automatic OpenCode execution for actionable todo work and a single-pass `--once` mode.
- Added project-local `.env` configuration, an example configuration, and per-checkout instance locking.

### Changed

- Made polling the default mode and kept workflow transitions, implementation commits, and publication owned by the implementation agent.

### Fixed

- Hardened synchronization and agent launch conditions and clarified project-local environment-file ownership.
