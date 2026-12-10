# Logical resource authorization: implementation work in progress

This document records the relational store foundation and the traced replacement
boundary. **The production substitution is unfinished.** `ResourceBinding` and
the runtime still use the existing dictionary and `intent.json` protocol described
in [resource identity](resource-identity.md). The new store API is not yet called
by production admission, transfer, inspection or packaging. It must not be treated
as evidence that those consumers have switched authority. There is no migration,
history importer or permission to convert an installed instance.

## Store foundation

Fresh schema version 6 adds two operational relations in the existing runtime
database. Older schema versions are refused, not upgraded.

- `resource_intent` is immutable and retained, keyed by generation, with a unique
  reserved execution ID. It contains only the ticket subject, planned effective
  base, repository/worktree/ref, one exact fetch/push endpoint, prior ref/path/
  registration observations, exact resource predecessor and transfer-origin digest.
  A registration is the structured observation from Git's worktree parser, not
  an opaque runtime payload or generic evidence bucket.
- Ordinary intents obtain original assignment facts from `execution` and `cycle`.
  They have no second control/spec/base assignment copy. Their deferred generated
  foreign key requires an actual `resource_admission` link in the same commit.
- A pre-admission transfer intent has immutable reserved control/spec/base
  preconditions. These are not an execution row or a cycle successor. Its source
  must be the exact admitted generation currently bound by the pending operation.
  Superseding a pending target leaves its authorization retained and unlinked.
- `resource_admission` is a separately immutable link. Execution ID and ticket
  equality are constrained against the authorization and actual execution/cycle.
  A reserved assignment must match the actual original control/spec/base on link.
  Its actual admission must belong to the resource source's same cycle; closing
  that cycle cannot turn a pending reservation into a reopened-cycle admission.
  Linking does not rewrite the planned effective base or transfer origin.

`SQLiteRuntimeStore.admit(..., resource=...)` inserts ordinary authorization,
execution/cycle and coordinator state in the existing owner CAS transaction.
`reserve_resource(state, resource, expected_revision=...)` uses that same writer
and transaction implementation without creating an execution. The pending state
names `transfer_progress.active_generation`. Completion calls `admit` against the
already committed reservation; it may link only the still-pending exact target.
Same-admission replay retains the same authorization and admission link.

`resource_for_generation` uses the primary key; `resource_for_execution` uses the
unique reserved-execution index. Both return the authorization with its actual
admission, or an explicitly unadmitted reservation. Missing identities raise;
neither method reads files, creates a database, imports a report or inserts rows.
`resources_for_ticket` uses `(ticket_id, generation)` with bounded keyset pages.
Generation lexical order is pagination only, never chronology or physical custody.
Each read brackets authorization and admission in one SQLite read transaction.
Schema declarations are compared exactly in one bounded schema-inventory query,
retaining the existing schema guard without a separate query per declaration.

**Transitional boundary:** `admit` still allows an admission without a relational
resource for existing production callers. The local TODO in `_link_resource`
must become a refusal after all producers and consumers are replaced together.
No production path currently writes both the new relation and the old resource
dictionary as parallel authorization. Store-level tests call the new API directly.

## Traced production replacement map

| Producer / boundary | Existing path and required substitution |
| --- | --- |
| Ordinary, retry and reviewed REWORK | `ServiceEngine._run_iteration_body` plans an intent, adds the immediate resource predecessor or reviewed transfer origin, and passes its dictionary through `_save_state`. `ResourceBinding.record_intent` then publishes the second copy. Pass one typed authorization and a generation reference through `_save_state_locked` to `admit`, removing that publication. Keep the existing admission request and owner revision boundary. |
| Same-admission replay | The pending execution reuses its execution ID and original admission. `_prepare_execution_workspace` has extra `intent_pending` and reviewed-source branches solely for publishing the second copy. Replace those branches with committed lookup, retaining predecessor retirement, pre-effect source validation and preparation receipts. |
| Active reconciliation reservation | `plan_transfer` reserves a fresh execution ID and target generation, setting `transfer_origin`; `planned_progress` copies the full dictionary into `transfer_progress.active_binding`; `TransferTransaction.save` commits owner state. Replace that copy with `active_generation` and atomically reserve before any candidate/install effect. |
| Active reconciliation actual admission | `ActiveTransfer.complete` prepares/installs, proves its authority and pins installed C before `_save_state(admission=...)`. Link the existing reservation here, in the existing cycle, without admitting anything at reservation. `_admission_request` currently derives original admission base from the planned target, not the source execution. Preserve that existing boundary when constructing reserved assignment preconditions. |
| Stale REWORK target | `ReworkTransfer.advance_stale` plans a new successor and admits it via `_save_state`. Preserve the installed intermediate resource as the explicit resource source; reviewed provenance and chronological predecessor have different meanings. |
| State and recovery | `_validate_admission_binding`, `_execution_generation_binding`, `execution_resource_proof`, `runtime_state_validation` and `recovery_workspace` read the full bound dictionary. Replace them with exact generation/admission lookup and fail closed on missing/conflicting subjects. Do not hydrate and retain a second full state dictionary. |
| Reset | `ticket_reset` reads current and prior dictionaries, copies a binding into the pending disposition, reads active-transfer targets and reconstructs bindings during replay. Pin exact generation references for current, pending and retained subjects; keep independent disposition observations and effect receipts. |
| Cleanup, DROP, abandonment | Runtime cleanup/drop readers, `abandonment_admission` and pin helpers use generation identity, report identity and physical/effect proofs. Switch the identity lookup, preserving independent retirement, report, pin, ref-lease and cleanup ordering. A generation lookup is not permission to delete a reused ticket path. |
| Exact inspection | `inspection._execution_prompt` uses `ResourceBinding.for_generation` for the report's exact generation and checks assignment/repository bindings. Use a read-only relation lookup. Missing historical authority may make prompt proof unavailable without invalidating independently committed report/review evidence. |
| Standalone packaging | `tools/ticket_source.resolve` walks all binding directories and intent files before selecting a ticket source. Replace only this authorization discovery with bounded ticket-local relation queries under its existing absence guard. Preserve committed publication history, source lineage, worker retirement, WIP and submodule proofs. |

`ResourceBinding.for_execution` currently scans `bindings/*/intent.json`;
`for_generation` reads an independent intent file; `_validate_intent` compares it
to the in-memory dictionary. All three are still live and need replacement.
`record_intent`, `intent_pending` and their dedicated tests/fixtures are still
present. No removed-mechanism or material net-simplification claim is made yet.

Packaging also has a distinct report-only branch: when no binding remains,
`resolve` can select an exactly attributed committed checkpoint only after
refusing live ticket paths, registrations and local refs. This exports historical
source objects without granting live resource eligibility. Preserve that explicit
distinction; do not import historical reports into resource authorization. Existing
prompt/report historical inspection has an analogous availability distinction.

## Independent witnesses that must remain

The relational subject is authorization, not evidence that an effect happened.
The following mechanisms remain live and are not retired by this foundation:

- Exclusive worktree directory creation, `reservation.json`, the generation
  reflog anchor, expected-old `update-ref`, and `receipt.json`. An interrupted
  creation or an absent receipt cannot be adopted from an equal path or SHA.
- Git admin generation marker, hard-link `witness-marker`, `witness-checkout`,
  `witness-registration` and `witness-reflog`, inode identities and reflog-prefix
  digest/size. `_record_creation` writes the full intent to the marker and
  `require_local`/`require_ref` and handoff readers check it. Replace the marker
  payload with minimal generation identity only after tracing every reader;
  retain its hard-link continuity and stale-owner refusal.
- Operation-specific worker/checkpoint/publication journals and receipts, process
  identity/containment, launch admission and worker retirement. A committed
  generation does not establish process absence or publication success.
- `handoff-intent.json`, handoff/rework/transfer-started observations,
  `transfer-reservation.json`, isolated candidate preparation/install receipts,
  candidate confirmation, pin journals and local/remote ref leases. These record
  independent effects and frozen preconditions, not copies to erase by filename.
  In particular, pin subdirectories' `intent.json` files in `abandonment_refs`
  are operation journals, not the duplicate generation authorization file.
- Fresh endpoint, topology/occupancy, cleanliness, ignored/untracked/staged WIP,
  submodule, publication and cleanup proofs. Read-only inspection/packaging must
  not refresh or repair these resources.

The later custody slice needs exact logical source/target custody to replace any
physical witness. Expected path, equal SHA, current cycle latest or report time
alone is insufficient. This work has not changed workspace lifetime, checkpoint
formation, candidate/ref protocols or integration policy.

## Store proof and isolated cost observation

`tests/test_resource_authorization_store.py` exercises real SQLite transactions:
visibility from a second connection before/after commit, exact replay, rollback
at ordinary admission/reservation/link, reservation without execution/cycle
advance, original-versus-effective base, assignment mismatch, stale CAS,
superseded target refusal, immutable/unique/foreign-key constraints, absent
database/schema/identity, indexed exact queries and bounded ticket pagination.
These are store proofs, not real runtime/IPC/transfer or packaging substitution
proofs. The latter must be adapted and run when the production paths switch.

An isolated disposable experiment used admitted BASE
`a1f4ed9b9fb3dda71da9c3bb2f5dc1fcafc7f248`, Python 3.14.10 and Git 2.56.1.
The BASE store was loaded from the accessible `HEAD` file (HEAD equalled BASE),
and the unchanged actual `ResourceBinding`/Git planner was used for both arms.
The relation arm called the new API directly; it was **not a replacement service**.
The one-off experiment was removed; the useful method and observations follow.

Reproduction procedure:

1. In a disposable repository, create one committed file, a bare local remote
   called `origin`, and separate pre-initialized BASE/replacement state databases
   and resource roots. Exclude repository/schema setup from measured regions.
2. Plan an actual `ResourceBinding` with the exact repository HEAD as control/base
   and the committed file blob as specification. Count calls through its injected
   Git runner. Both arms use the same repo and absent ticket ref/path.
3. BASE admission calls its actual `SQLiteRuntimeStore.admit`, storing the binding
   dictionary in coordinator state, then actual `binding.record_intent()`.
   Relation admission calls `admit(resource=ResourceAuthorization(...))` with
   only `execution_resource_generation` in coordinator state. Include the
   `observe()` revision read and admission commit in both regions.
4. Repeat same-admission `admit` with the observed revision for replay. Separately
   measure `ResourceBinding.for_generation` / `for_execution` for BASE and the
   two corresponding exact relation queries for the replacement.
5. Wrap Python `os.stat/lstat/open/mkdir/fsync/scandir`, count injected Git runner
   calls, and record SQLite trace callback statement prefixes on store connections.
   SQLite trace includes repeated trigger invocations; it is not a count of
   distinct physical writes. Python wrappers do not see SQLite's C-level syscalls.

Final local sample, after batching exact schema validation:

| Region | BASE / relation Git | BASE / relation Python metadata calls | BASE / relation traced SELECTs | BASE / relation elapsed ms |
| --- | ---: | --- | ---: | ---: |
| Plan | 5 / 5 | both: 16 lstat, 5 stat | 0 / 0 | 13.644 / 13.743 |
| Admission | 0 / 0 | BASE: 15 lstat, 4 stat, 5 mkdir, 4 open, 4 fsync; relation: 4 stat, 1 mkdir | 38 / 13 | 111.493 / 44.221 |
| Same-admission replay | 0 / 0 | both: 4 stat, 1 mkdir | 42 / 17 | 61.090 / 257.543 |
| Exact generation query | 0 / 0 | BASE: 8 lstat, 1 open; relation: none observed | 0 / 6 | 0.575 / 1.052 |
| Exact execution query, one generation | 0 / 0 | BASE: 15 lstat, 1 open, 1 scandir; relation: none observed | 0 / 6 | 0.791 / 0.998 |

Admission/replay each traced one COMMIT in both arms. BASE admission traced four
INSERT callback events; the relation arm traced eight including triggers, not
eight newly inserted rows. Relation queries traced one BEGIN and one PRAGMA in
addition to the six SELECTs. The ordinary intent publication creates one
generation `intent.json`; its four Python-level fsync calls and its directory/file
opens are absent from the relation-only experiment. SQLite durability costs are
retained and not measured by those fsync counters. Reused roots, warm OS caches,
one generation and highly variable sync latency limit this experiment. There is
no claimed latency speedup or end-to-end resource-effect improvement. In the
current production runtime the old publication and scan costs still occur.
