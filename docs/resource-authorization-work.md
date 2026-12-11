# Logical resource authorization: replacement and evidence

Historical preceding-slice record: schema version 7 and the physical proof
described below are the measured authorization baseline. The in-progress G2
implementation uses schema version 8 and logical custody; see
[resource custody](resource-identity.md) and [implementation status](logical-custody-work.md).

The production owner now writes resource authorization through its existing
SQLite transaction. ResourceBinding projects that committed subject for physical
and operation proofs; no full intent is retained in coordinator or reset state.
Generation `intent.json`, its publication/replay protocol and directory discovery
are retired. See [resource identity](resource-identity.md). This document also
retains the earlier inventory and isolated measurements as historical research.
There is no migration, history importer or permission to convert an installed instance.

## Store foundation

The resource foundation introduced two operational relations in the existing
runtime database. Current fresh schema version 7 stores registration observations
as scalar columns; older schema versions are refused, not upgraded.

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

`admit` refuses a missing relational resource. Exact replay can omit a new plan
only because the same committed subject already exists. The owner accepts a new
ResourceBinding plan explicitly as transaction input, stores only its generation
reference, and validates existing subjects by indexed lookup. It never repairs
missing authorization from a runtime dictionary or effect receipt.

Manual `reconcile-authorize-product` retains its typed plan only in the pending
operator command. `_record_operator_admission` commits the target reservation,
generation-only progress and exact mutable-request acknowledgement together.
Automatic reconciliation uses `TransferTransaction.save` at the same store boundary.
The store refuses a new pending target without its atomic reservation and refuses
reuse of a superseded reservation, even when its old immutable fields still match.
Completion is the only production link to successor execution chronology.
Worker, checkpoint and ordinary publication journals require actual execution
admission; a reserved target can perform only its separately authorized transfer
publication operation before that link. A failed link preserves the installed
target and replays its same reservation without permitting a worker launch.

Read-only SQLite connections use `mode=ro`; they never refresh runtime facts or
write the database/WAL. SQLite may update transient WAL reader marks in the shared
memory (`-shm`) file. Read-only tests retain database/WAL bytes, revisions and
effect-file snapshots, excluding only that transient lock metadata. They do not
use `immutable=1`, which would incorrectly ignore an active owner's WAL.

## Historical inventory used for the replacement

The table below records the former mechanisms and the planned substitutions;
those production substitutions are now implemented. Validation results must be
read from the current worker evidence, not inferred from this inventory.

Current transaction map:

| Producer | Owner/store boundary | Subject after commit |
| --- | --- | --- |
| Fresh, exact retry, reviewed REWORK | `_run_iteration_body` → `_save_state_locked` → `admit(resource=...)` under owner lock/revision CAS | Authorization, actual execution/cycle and generation-only coordinator reference are visible together. Review origin and immediate resource predecessor remain separate. |
| Exact same-admission replay | Same owner `admit`, resolving the committed reference | Same immutable authorization/link; no new execution or copy publication. |
| Superseding stale REWORK | `ReworkTransfer.advance_stale` → same admission transaction | New token with exact installed resource source (or original reviewed source before installation); original review remains independently attributed. |
| Automatic active target | `TransferTransaction.save` → `_save_state_locked` → `reserve_resource` | Authorized reserved target and pending operation; no execution row/cycle advance. |
| Explicit product authorization | Typed `OperatorCommand.transfer_plan` → `_record_operator_admission` → same `reserve_resource` | Target reservation, pending generation reference and mutable acknowledgement commit together. |
| Active installation completion | `ActiveTransfer.complete` → owner `admit` of the reserved execution | Existing authorization links to the actual successor in its existing cycle only after installation proofs; source/target effect receipts remain independent. |

Current consumers use the same relation: runtime/recovery resolve the coordinator's
exact generation; reset stores exact current/disposal references; cleanup, DROP,
abandonment and their pin helpers use indexed execution/generation lookup plus
their existing physical/effect proofs. Optional prompt inspection selects the
report's exact execution/generation, without owner state or resource refresh.
Standalone packaging uses bounded ticket pages and the exact pending-operation
reference to refuse an unsettled target. Retained superseded reservations are
not admitted source candidates. Report-only export remains separate and never
imports a historical report into the relation.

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

`ResourceBinding.for_execution` now uses the unique execution index;
`for_generation` uses the generation primary key. `_validate_intent` validates the
ephemeral projection against that relation plus fresh repository/endpoint facts.
`record_intent` and `intent_pending` are removed. Preparation no longer publishes
or repairs an independent authorization file. `tools/ticket_source` uses bounded
ticket queries rather than enumerating directories; orphan directories are inert.
Reset pins a generation reference, including its retained prior execution reference.
Its prior-execution record retains only execution/generation and the frozen phase
needed for launch/retirement classification. The independently obtained launch-root
observation is retained separately when containment retirement needs it; assignment,
base, path/ref, endpoint and prior topology are looked up rather than copied.

Packaging also has a distinct report-only branch: when no binding remains,
`resolve` can select an exactly attributed committed checkpoint only after
refusing live ticket paths, registrations and local refs. This exports historical
source objects without granting live resource eligibility. Preserve that explicit
distinction; do not import historical reports into resource authorization. Existing
prompt/report historical inspection has an analogous availability distinction.

## Independent witnesses that must remain

The relational subject is authorization, not evidence that an effect happened.
Read-only pre-worker classification enforces exclusive fresh creation as well:
an unchanged prior observation of a foreign branch, upstream ref, path or
registration is not adoption authority. A branch registered at a different path
also blocks fresh preparation. Exact predecessor handoff and reviewed transfer
retain their separate preparation and retirement proofs. A later preparation
refusal cannot justify advertising a foreign fresh workspace as runnable.
The following mechanisms remain live and are not retired by this foundation:

- Exclusive worktree directory creation, `reservation.json`, the generation
  reflog anchor, expected-old `update-ref`, and `receipt.json`. An interrupted
  creation or an absent receipt cannot be adopted from an equal path or SHA.
- Git admin generation marker, hard-link `witness-marker`, `witness-checkout`,
  `witness-registration` and `witness-reflog`, inode identities and reflog-prefix
  digest/size. The marker now contains only `generation`. Its readers are
  `_record_creation`, `_validate_local_identity` and `require_unlaunched_install`;
  all compare that exact token and retain hard-link continuity and stale-owner refusal.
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

## Historical store-only proof and isolated cost observation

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
production runtime at that intermediate checkpoint the old publication and scan
costs still occurred. These are not measurements of the completed production wiring.

## Registration representation

The former `prior_registration` JSON column is retired. The fixed Git parser
record is stored in nullable `registration_path`, `registration_head`,
`registration_branch`, `registration_bare`, `registration_detached`,
`registration_locked` and `registration_prunable` columns. An absent observation
has all seven NULL; a present one requires path, head and branch/bare/detached.
The actual parser emits strings, including empty strings for flags without a
reason. NULL means absent, so empty locked/detached/bare flags round-trip exactly.
The previous description of null-valued parser flags was inaccurate.

Actual consumers still compare the transient projection with
`ExecutionWorkspaceManager._registrations()` in untouched creation, retry handoff
and transfer installation. SQL constrains complete observations and disallows
branch plus detached, and the existing immutable resource trigger covers every
column. No second registration interpretation or JSON representation remains.
See [the SQLite audit](sqlite-representation.md).

## Production-path cost comparison

A disposable comparison ran `python3 tests/_resource_cost_experiment.py` against
the admitted baseline `a1f4ed9b9fb3dda71da9c3bb2f5dc1fcafc7f248` and this replacement,
using Python 3.14 and the same real Git/owner fixture. The one-off experiment was
removed after retaining this method and output. It extracted only baseline `src`
with `git archive`, and supplied the already present NanoYAML dependency after
verifying both baseline gitlink and current checkout were
`31e946ff0af442d333b80ace6d8344a383a3920a`. No installed instance was accessed.

Reproduction:

1. In separate Python processes, import the selected product source and the shared
   `git_support`/`_control_support` fixture helpers. Prepare disposable Git baselines,
   call `control_fixture`, construct the real `Devlegate`, and initialize control
   with its `control_init()` method. Keep setup outside measured regions.
2. Wrap the owner's actual `_save_state`: enable counters when an `admission`
   argument arrives. Stop counters and inject a BaseException at entry to
   `_prepare_execution_workspace`. Run `run_test_iteration` twice. The first
   region includes actual owner admission and BASE's subsequent `record_intent`;
   the second is exact same-admission scheduler replay, with no first effect.
3. Then measure actual `ResourceBinding.for_generation` and `for_execution` for
   that execution. Wrap Python `os.stat/lstat/open/mkdir/fsync/scandir`, runtime
   `_git`, and every store `_connect` with a SQLite trace callback. Count only
   while each region is enabled; report elapsed `perf_counter` milliseconds.

| Actual region | BASE / replacement Git | Python metadata calls, BASE → replacement | traced SELECTs | elapsed ms |
| --- | ---: | --- | ---: | ---: |
| Owner admission through pre-preparation | 0 / 0 | stat 6→6; lstat 21→0; mkdir 4→2; open 4→0; fsync 4→0 | 56 / 17 | 121.123 / 64.661 |
| Same-admission owner replay | 0 / 0 | stat 6→6; lstat 0→5; mkdir 2→2; open/fsync 0→0 | 60 / 26 | 64.806 / 63.405 |
| Exact generation binding lookup | 0 / 0 | lstat 11→0; open 1→0 | 0 / 6 | 0.575 / 2.462 |
| Exact execution binding lookup (one generation) | 0 / 0 | lstat 21→0; open 1→0; scandir 1→0 | 0 / 6 | 0.859 / 2.445 |

Both admissions and replays traced one COMMIT. Admission traced 3/7 INSERT and
3/3 UPDATE events; replay 0/0 INSERT and 1/1 UPDATE. Trigger callbacks can repeat
statement text, so these are not physical write counts. SQLite's native syscalls
are invisible to the Python metadata wrappers: zero Python fsyncs does not mean
SQLite durability was removed. Queries use a read transaction and existing schema
guard. One warm, single-generation sample with instrumentation and variable sync
latency establishes removed metadata work, not end-to-end speedup. Full scheduling,
planning, creation, worker execution and publication are outside these regions.

The removed mechanism is one generation intent file, its exclusive publication,
directory discovery and interrupted-copy recovery/ordering states. Four BASE
Python-level fsync calls leave the measured admission region; two directory
durability calls remain at first receipt-storage allocation in `_effect_directory`.
The authorization-copy file fsync and post-write parent fsync are eliminated;
directory allocation is still required for independent effect evidence. Pin journals
and independent physical/effect/process witnesses remain.

At the production-substitution checkpoint, cumulative `git diff --numstat`
against that admitted baseline reported
production +795/-271 lines across the eight touched source modules and packaging:
binding +136/-108; runtime +96/-59; store +440/-11; validation +9/-33;
active transfer +15/-11; transfer transaction +13/-2; reset +43/-29;
recovery workspace +8/-5; packaging +35/-13. Tests/fixtures are +828/-199,
including the new 375-line resource store regressions. These are measured sizes,
not an acceptance quota. The constraints and projection add code while removing
one durable authorization representation, its scan and its copy-recovery boundary.
Meaningful owner, physical/effect, reset, transfer and packaging proofs remain.
