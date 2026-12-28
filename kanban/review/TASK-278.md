---
"type": "devlegate.ticket"
"title": "Deduplicate scratch-transfer release persistence against exact relational facts"
"depends_on": ["TASK-266"]
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

Post TASK-265/266 residual slice of TASK-258. Inspect implementation_transfer.py intent/release and current installation/transfer/resource relations; earlier audit is schema 20 and does not prove redundancy on schema 21.

## Requirements
Enumerate actual scratch transfer writers/readers, immutable source+target+result+release and independent native object/worktree/registration/dependency-root witnesses, lifetime, authority and external cuts. First remove unjustified facts and duplicate durable release metadata where exact existing relations/native proofs suffice. If unique required fact survives, introduce smallest coherent typed transition only with exact reasoning; no generic journal/blob or dual authority. Preserve cycle workspace custody, source/target retention and conditional effects, recursive gitlink roots, WIP, RESET/DROP/replay/inspection, foreign/unknown HOLD. Remove obsolete serialization/discovery/fixtures and retain justified content/handoff exceptions. Do not reopen worker/pin/formation/native installation protocols or migrate DB.

## Acceptance
Prove ordinary scratch path and real interruption before/after release/effect/ack/reopen; no repeated unauthorized mutations and no loss of roots. Inventory remaining families for TASK-258 closure; compare actual worker-file/Git/SQL/scandir/fsync counts on equivalent routes, separate cross-boundary native proofs and startup/background. Focused relevant regression cohorts, lint, cumulative check, reviewer exact CI. If existing facts insufficient for bounded coherent change, return exact evidence and proposed scope rather than new generic persistence.
