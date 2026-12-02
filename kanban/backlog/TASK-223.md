---
"type": "devlegate.ticket"
"title": "G0-A2: map current custody authority producers and consumers"
---

## Milestone
TASK-213 / G0-A2 — static source inventory; supports TASK-219.

## Goal
Identify the concrete independent purposes of current custody proof layers and the consumers that must change together for a complete logical-custody replacement. No experimental protocol, performance benchmark or full architecture audit.

## Context
Same selected H, one owner, shared Git, persistent initialized project key, exclusive cycle-unique administrative identities, SQLite for modest local operational metadata and Git for native topology/ref effects. Quiescent coherent relocation must not depend on inode/device/timestamps/hardlinks/reflog continuity. Preserve actual surviving WIP, exact effect/worker retirement/review/integration authority, historical execution/cycle attribution, and refusal of observed contradictions. Do not replace physical witnesses with a universal content manifest. Current product a4674ab36b94029c239fb5bc94284ad59f044b16 is the initial source reference; rebaseline.

Prior TASK-219 reports found path-hash locator and SQLite state key; resource_binding intent/reservation/marker/receipt, inode/hardlink/reflog witnesses and independent operation/worker receipts; workspace prepare/create_reserved/retire; transfer/recovery, abandonment pin witnesses; packaging tools/ticket_source.py currently reads independent generation receipts without opening runtime SQLite, and historical report attribution remains necessary. These were incomplete landmark lists, not a disposition.

## Required behavior
- Trace actual definitions, writers/readers/callers and independent proof consumers for project key/addressing (runtime_locator, runtime_store, registry/config, host/IPC/lock/socket/log), workspace creation/registration and retirement (execution_workspace, resource_binding), physical/generation evidence (intent, reservation, marker, receipt, inode/device, hardlink, reflog/pin), and transfer/recovery/runtime validation, inspection, reset/clean/abandonment and accepted integration where consuming these contracts. Include packaging ticket_source and historical execution/prompt/inspection consumers; separate live authority from immutable attribution, and production from obsolete/test-only paths.
- Produce a compact disposition table grouped by independent semantic contract, with exact source location, producer, direct/transitive consumer(s), independent purpose/failure class, RETAIN / REMOVE / REPLACE / UNKNOWN under selected trust boundary and dependency/necessary companion change. Distinguish logical admission, current topology, effect/result, worker retirement, WIP preservation, pin reachability/retention, historical evidence and operator-local addressing. Explain independently necessary checks versus redundant witnesses; do not claim a consumer can disappear without tracing its actual purpose. Flag unresolved proof rather than inventing implementation.
- Identify test/fixture families coupled to removed or retained proofs, approximate source/test scope where useful, and coordinated boundaries for Architect. Do not implement replacements or attempt to measure a proposed protocol. Separate packaging's current no-runtime-SQLite contract from the necessary historical attribution; identify what would have to be changed/retained without assuming a second owner.
- No repeated Git/SQLite primitive experiments from A1, no broad C/I/R/W design. Read existing source/tests/docs; targeted existing checks only as needed for this inventory.

Research only. Rebaseline on the actual admitted product; use isolated disposable Git repositories and SQLite databases outside the assigned product workspace. Trust documented primitive guarantees; test our use and genuinely discriminating assumptions, not Git/SQLite internals. No product, tests, configuration, managed refs/state or control changes; no retained experiment harness, migration, new owner, service or framework. Deliver a concise self-contained report through ordinary execution/report artifact, with exact source locations/commands, observations, limitations and recommendations. Zero product delta is valid. Run only relevant narrowly scoped existing checks, ./dev lint and git diff --check; report exact commands/results and unavailable capabilities; the curator-authorized system Python/Ruff equivalents remain valid if the helper is not yet available. Exact-checkpoint hosted CI remains required; no synthetic product change to trigger CI.

## Acceptance criteria
Source-grounded disposition accounts for all live authority consumers in the stated scope, with concrete dependencies and honest unknowns. Architect can tell which mechanisms and tests are candidates for removal, what must remain and which consumers have to move together. No replacement selection or measured speedup claim.

## Required regressions
1. Trace representative creation, ordinary continuation, recovery/transfer and retirement/cleanup consumer chains back to their actual producers.
2. Account explicitly for independent packaging/historical attribution, worker retirement, pin and locator/host/IPC contracts.
3. Cross-check inventory against relevant current tests and documentation; report focused checks and limitations.

## Operational end state
Report only; Architect synthesizes A1/A2 findings and supplies them to TASK-219.
