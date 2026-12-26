---
"type": "devlegate.ticket"
"title": "Eliminate standalone filesystem persistence of operational facts"
"depends_on": ["TASK-265", "TASK-266", "TASK-278"]
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. TASK-265 and TASK-266 are DONE. Their worker/pin JSON families are historical, not remaining debt. TASK-278 owns the bounded scratch-transfer intent/release deduplication against current relations; dependency list now includes TASK-278. Do not fold A10 D004 mutable command receipts into this filesystem slice: that is conditional on explicit retry/cleanup frame policy and measured rewrite cost. Preserve independently justified host diagnostics, lifecycle/containment handoffs, actual content/logs and native observations. This umbrella becomes final conformance/closure after the slice, not an additional implementation of it.

## Milestone

Mandatory post-audit architecture conformance. BACKLOG umbrella and final remaining-scope/closure assignment after the separately admitted first implementation slice TASK-265. No automatic promotion. G5 is integrated at product 6a73d2c92fa174109ed94f7708cabbafcea98c84. Do not repeat TASK-265 or retired formation/installation journals. Rebaseline remaining families after its integrated inventory and decide additional bounded slices before admission.

## Goal

Eliminate unjustified standalone filesystem persistence of durable local operational facts owned by Devlegate. Git remains authoritative for committed product/control evidence and object reachability; the native SQLite relational model is the canonical local operational authority. Independent effect evidence does not require independent physical storage.

## Context

The immutable candidate publication replacement removes publication intent/result and ACK-pin metadata files, but its measurement inventory identifies retained worker intent/result/retirement, checkpoint intent/result, source-pin intent/local/remote-intent/remote receipts and transfer/release records. These are starting points, not a complete or immutable inventory. G5 may remove some of their underlying responsibilities. Examine the actual integrated baseline, docs/sqlite-representation.md, docs/candidate-publication-work.md and docs/candidate-protocol-costs.md, plus actual writers/readers and process boundaries.

## Required behavior

- Inventory remaining durable operational filesystem records, their producers, consumers, lifetime, authority and necessary independent effect observations. For each fact, first eliminate unnecessary facts, then eliminate duplicates of Git or SQLite facts, then represent necessary unique local facts through native relational data and existing owner transactions. Do not mechanically mirror JSON files into columns or introduce a generic journal, serialized blob store or second authority.
- Replace actual writers, readers, recovery, inspection, retirement and tests together. Preserve intent-before-effect, independently observed outcomes, conditional Git/OS effects, exact attribution, WIP, worker containment and single mutation owner. SQLite records are not proof of current external effects; retain necessary Git refs/objects and current observations.
- Preserve justified filesystem resources: working trees, logs, actual content artifacts, sockets/locks, SQLite internals and ephemeral technical files. A separate durable interprocess/external record requires a concrete technical justification, explicit authority/lifetime and a bounded handoff; do not grant an untrusted worker database write access to eliminate a file. Distinguish handoff transport from enduring operational storage.
- Remove superseded file serialization, directory discovery, atomic-write/receipt validation machinery and obsolete tests where no independent consumer remains. Reuse existing relations and constraints where sufficient. No production migration, historical synthetic authority, compatibility layer, new runtime dependencies or unrelated optimization. If remaining responsibilities require multiple coherent slices, obtain explicit architect/curator scope disposition before admission or expansion.

## Acceptance criteria

- Actual post-G5 inventory maps every remaining durable operational file family to removal, deduplication, relational replacement or specifically justified exception. No unjustified standalone operational file persistence remains in the selected complete scope; any necessary follow-up slice is explicitly tracked for epic acceptance.
- Native relations and actual external observations provide the required guarantees without parallel legacy authority. Demonstrate ordinary and recovery paths, including relevant process boundaries. Document removed/retained facts, files, consumers and measured metadata/Git/SQLite effects on equivalent applicable scenarios; distinguish changed outcomes.
- Applicable focused behavioral tests, lint and complete cumulative whitespace/conflict check pass. Independent hosted exact-checkpoint validation remains reviewer-owned.

## Required regressions

- For each retained effect contract whose persistence changes, exercise real intent-before-effect and interruption before/after effect and before settlement; recover from committed facts and current observations, refusing foreign/unknown outcomes without losing WIP or repeating unauthorized effects.
- Verify ordinary launch/checkpoint/publication, continuation/transfer and terminal cleanup paths affected by the replacement do not create or read retired metadata families. Retain independently required source reachability and exact committed evidence.
- Verify untrusted worker/process handoff cannot mutate owner authority and supported restart/read-only inspection remains truthful. Test actual relational constraints and transaction rollback where changed; retain distinct meaningful safety regressions, remove obsolete format-only tests.

## Post-G5 scoping — 2026-12-21

TASK-265 is the first bounded slice, replacing only worker operation journal authority (worker intent/result, retirement, stall and duplicate launch admission) and mapping remaining families. Actual source inspection also confirms pin intent/local/remote receipt families in abandonment_refs.py and scratch transfer intent/release in implementation_transfer.py; those remain implementation obligations subject to actual post-slice inventory. Prompt payload/manifest, logs, containment handshake, Git resources and other genuine content/transport are to be classified, not blindly moved. Checkpoint/formation and native installation facts are already relational; do not redo them. No claim of completed TASK-258 until every remaining justified/removed fact is accounted for and the applicable substitutions integrated. The parent stays in backlog until that scope decision.

## Post-worker scoping — 2026-12-22

TASK-265 is integrated at product c2e5de4d716dcaddaf1b680d1f3e399c21219a98 (schema 20). TASK-266 is the second bounded implementation slice, covering only exact pin ownership/local/remote publication evidence and removal of the standalone pin receipt protocol. Require actual simplification and no redundant authority, not mechanical relocation. The proposed subsequent slice is scratch-transfer intent/release deduplication against existing relational facts, followed by final producer/consumer conformance and justified content/host handoff exceptions. Rebaseline after TASK-266 before admitting that subsequent slice. TASK-258 remains BACKLOG; no automatic promotion. TASK-267 separately tracks native-install upgrade/diagnostic issues; it does not block this epic.
