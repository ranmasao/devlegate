# Immutable candidate publication — transitional implementation

**This is incomplete implementation work.** The candidate Git boundary and
native relations exist, but `ServiceEngine` does not call them. Ordinary service
runs still use the admitted mutable work-branch/ACK protocol. This document does
not describe a completed replacement or authorize enabling both protocols.
The local TODOs in the new modules end when the coordinated production consumer
replacement is complete.

## Implemented native boundary

Fresh schema 10 adds `candidate` and `execution_source` alongside the existing
admission, custody, report/review and delivery relations. Older databases refuse;
there is no importer, historical row synthesis, or state conversion.

| Relation/field | Meaning and writer | Reader/retention |
| --- | --- | --- |
| `candidate.creating_execution`, `checkpoint`, `ref` | Exact H and globally nonreassigned identity; ref is `refs/heads/devlegate/candidate/<ticket>/<creating-execution>` | `CheckpointCandidate`; immutable even after closure/release |
| `absent_before_create` | Explicit eligible absent precondition and create intent, inserted with the creator's association under owner revision CAS before push | Recovery can settle an exact expected ref only after this intent exists |
| `confirmed` | Actual exact remote create result observed and committed | Later absence/replacement is contradiction; no creation replay after confirmation |
| `retirement_kind`, `retirement_control` | Operation-specific authorization, committed before conditional expected-H deletion | Unknown/foreign refs hold; authorization is immutable and retained |
| `absent` | Observed exact absence after authorized retirement | Replay only observes absence; a later occupant cannot be deleted |
| `execution_source.execution_id`, `checkpoint`, `effective_base` | Distinct execution's exact H/A association | Immutable, including same-SHA attempts; not a report or review verdict |
| `candidate_execution` | Retained candidate attribution, independent of the current workspace/execution | FK binds exact H; indexed open-cycle consumers prevent retirement |
| `product_ref`, `product_tip` | Alternative actual canonical product reachability observation | No pretend candidate identity or push; subsequent observations never overwrite the admitted tip |
| `validation_execution` | Exact retained review publication offered for reuse assessment | FK plus exact checkpoint/base/source relation checks; policy assessment is still required |

The candidate's configured endpoint comes from its creator's immutable
`resource_intent`/`resource_admission`, without copying endpoint lists into a
progress document. Current fetch and push endpoints must each be exactly that
one admitted endpoint. Git validates the generated branch name before any intent.

`SQLiteRuntimeStore.advance_candidate` uses the existing `_replace` transaction
and owner revision CAS. Creating the candidate and its source association is
atomic; a deferred composite FK requires the creator's source to name its own
candidate and exact H, not merely an existing execution ID. Admission also refuses
a creator already bound to a product or reused source, including conflict-mode
inserts. SQL rejects
reassignment, regression, conflict replacement (including `INSERT OR REPLACE`
with ordinary recursive-trigger settings), and deletion of retained identities.
Open creator/consumer cycles block retirement. DONE retirement additionally
requires completed native delivery for every creator/consumer cycle. That final
delivery can name a different candidate or a product-reachable source; it does
not assert that an intermediate rejected H was itself integrated.
Reset/DROP/abandonment disposition and
non-cycle source dependencies must be proved by their actual operation owner.

`CheckpointCandidate` receives the owner's lock assertion and scalar commit
callback. It does not create another owner or journal. Its effect algorithm is:

1. Prove admitted checkpoint provenance independently of local worktree lifetime.
2. Observe the exact remote ref. Before intent, *any* occupancy, including H,
   refuses adoption; unavailable observation is not absence.
3. Prove local reachability before a create; commit intent and association.
4. Push only H with an exact absence lease, then observe the actual remote result.
5. On restart, an exact ref with committed intent can settle without another push
   or the original workspace. A pending absent create still needs its local root.
6. Confirmed candidates are observed, never recreated. Retired ones cannot publish.
7. Retirement resolves a pending create intent by actual observation: an expected
   H confirms the lost result before retirement, absence cancels an unexecuted
   intent without creation, and foreign/UNKNOWN holds. Confirmed disappearance
   before retirement authorization remains a contradiction.
8. Retirement proves consumer completion, records exact authorization, deletes only
   with an H lease, then observes absence before local settlement. Authorization
   of an unexecuted intent is followed by another absence observation; it never
   permits deleting a later occupant, even at H. Recovery shares this boundary
   and never deletes an occupant after settled absence. Cancellation retains
   `confirmed=0`, rather than inventing a creation result.

Reuse requires current exact candidate availability, retained exact publication
attribution and an independent policy callback; equal SHA is insufficient.
Product-source association similarly requires policy assessment and fresh remote
A→H, A→P and H→P proof, with Git replacement objects disabled. Tracking refs are
not canonical observations. Neither case publishes another report or decision.

## Admitted producer/consumer audit and remaining substitution

The following paths are still live. **None of these old fields, refs, receipt
families or tests has been retired by this transitional work.**

| Existing authority/effect | Actual production path | Necessary replacement |
| --- | --- | --- |
| Mutable execution upstream plus atomic generation ACK | `abandonment_refs.publish_checkpoint` called by `runtime._publish_execution_branch`; local ACK pin and two remote refspecs | Candidate relation/create-only branch; remove ACK pin/intents/results and publication WAL only after all consumers switch |
| Upstream slot and predecessor fields | `resource_intent.upstream_ref`, `prior_upstream`; `ResourceBinding` projections `remote_ref`, `prior_remote`; coordinator `execution_remote_head` | Separate local work address/custody from source availability; remove mutable slot authority with its real consumers |
| Remote receipt chain | `ResourceBinding.latest_remote`, `_remote_authority`, `require_publication_predecessor`, handoff/unlaunched-install checks, `prove` | Independent checkpoint/worker/custody proof plus exact candidate/product association; no recursive predecessor remote proof |
| Publication normal/restart advancement | `runtime._require_checkpoint_authority`, `recovery_publication_proved`; `recovery_workflow.recover_checkpoint_publication`, `recover_lifecycle_report` | Same native intent/confirmation authority at normal and restart cuts; allow independently available H without disposable workspace when safe |
| Transfer predecessor push | `TransferTransaction._prepare` → `install_transfer` → `publish_predecessor` → `save_installed`; `ReworkTransfer.require_source`, `advance_stale`; `ActiveTransfer` source checks/admission | Remove pre-worker mutable remote replacement and `predecessor-publication` receipts; keep source/target proofs and independent installation custody |
| Report/control/review selection | `ExecutionReport`, `execution_provenance`, `runtime._report_publication_facts`, `_published_report`, accepted report selection | Emit an explicit committed candidate/product locator and bind it to `execution_source` and actual report publication; no SQLite-only discovery or historical synthesis |
| G3 candidate availability | `runtime._integrate_accepted` reads checkpoint/publication receipts and freshly probes `report.execution_branch` before a new product push; `_prove_published_product_checkpoint` separately proves product inclusion for cleanup | Keep exact A/H/P, fresh independent source availability before new product effect, and canonical-DONE ACK independence |
| Cleanup/terminal effects | `_retire_integrated_workspace`, `_retire_execution_refs`, `_assert_cleanup_has_no_execution_dependency`, `_revalidate_cleanup_retirement`, `_retire_drop_workspace`; `clean_reset.retire_ticket_generation`; abandonment admission/disposal | Candidate consumer-driven authorization/retirement distinct from worktree and local-ref retirement; finish exact pending effects before releasing custody |
| Inspection/export | `tools/ticket_source.resolve` local custody/report-only route; runtime revision namespace/report selection and independent inspection | Retained exact candidate/product locator without mutable workspace fallback; truthful historical unavailability |
| Indirect operational consumers | Resource proof previews, startup/state validation, retry/reconciliation selection, cleanup cohorts, status plans and drain | Consume one replacement authority; preserve existing human/structured rendering semantics |

### Independently retained mechanisms

- Local work ref/worktree naming, worker admission and custody remain independent.
  Checkpoint formation and hooks/signing policy are not candidate effects.
- `TransferTransaction` pins its source H before retiring the source checkout.
  `ImplementationTransfer` reads A/H/B through canonical object-store alternates;
  those alternates do **not** pin objects against GC. Its import, exact installed
  C, source-retired flag, worker retirement and release tombstone must survive the
  remote authority substitution. Review candidate immutability cannot replace them.
- Active reconciliation and reportless/unlaunched installed transfers can have
  required source H/C with no review candidate. Keep their specifically owned
  source pins and independent publication receipts until their consumers finish.
- RESET/DROP/abandonment execution pins have their own disposition/source readers;
  they are not generation ACKs. Their retirement must be decided by those actual
  readers, not by namespace-wide deletion or ACCEPT alone.
- Immutable report/artifact/review publication, exact native delivery, local
  expected-old deletion, actual occupancy and dirty/ignored-WIP checks remain
  independent. Candidate availability cannot authorize resource disposal.
- Active-cycle revision inspection needs the appropriate intermediate roots.
  Terminal product ancestry can retain sufficient endpoints after exact DONE;
  it does not prove availability of every older intermediate source.

The inspected transfer implementation does not establish a need to change
workspace formation. It establishes a coordinated substitution requirement:
removing its remote predecessor push alone leaves live source, installed-transfer,
retry, reset and cleanup readers expecting that receipt. The new boundary remains
disconnected rather than creating duplicate live authority.

## Validation evidence and limits

The candidate regression file exercises real bare-remote Git effects and real
SQLite admissions/CAS/constraints. It is intentionally a boundary test, **not**
proof of actual worker admission/retirement, owner IPC, committed report integrity,
service transfer/rework, or complete lifecycle integration. Callback substitutions
in that file do not claim those independent proofs.

Reproduce the candidate boundary and existing native relation checks with:

```sh
./dev test -q --basetemp=/tmp/opencode/candidate-effect-final tests/test_checkpoint_candidate.py
./dev test -q --basetemp=/tmp/opencode/candidate-store-final tests/test_runtime_store.py
./dev lint
```

The initial candidate boundary run passed 22 cases, including exact lost-create
and lost-delete cuts, absent/pre-intent/foreign/UNKNOWN observations, create lease
rejection, confirmed disappearance/replacement, distinct same-SHA candidates,
reuse attribution and H=A/forward-product no-push. Subsequent cases extend rollback,
retention, policy refusal, tracking-ref rewind and post-release identity coverage.
The existing runtime-store file passed all 64 cases after the fresh schema change.
Final command outcomes belong to the structured worker report.

Rework adds direct fresh-schema tests for prior product/reused creator sources,
`INSERT`, `INSERT OR IGNORE` and `INSERT OR REPLACE`, exact creator H/association
and deferred orphan rollback. Multi-execution native delivery tests cover changed
final H, product-reachable final H=A, retained independent inspection and a reused
open cycle. Real bare-remote retirement cuts cover unexecuted and lost-result
create intents, RESET/abandonment authorization, foreign/UNKNOWN observations and
same-H occupancy after cancellation. These remain relation/effect-boundary tests;
the callback proofs are not owner/CLI/reset/abandonment lifecycle integration.

`.github/workflows/ci.yaml` has a branch-push `check` job with only `badges`
excluded. It checks out recursive submodules and runs the configured coverage
suite plus Ruff. Candidate branches match this trigger; the separate coverage
publication job remains limited to default/release branches. The disposable
candidate regression verifies ordinary `ls-remote` branch visibility. No hosted
CI run was requested, invoked or monitored.

There is **no complete BASE-to-replacement cost comparison yet**. Counting this
disconnected boundary as a replacement owner run would omit transfer, report,
delivery, cleanup and indirect SQLite/Git effects. No whole-protocol speedup,
metadata elimination, report-locator delivery, or end-to-end acceptance is claimed.
The final coordinated replacement still needs equivalent disposable publication,
reuse/no-op, rework/transfer, delivery and retirement/replay traces counting actual
Git/remote launches, SQL connections/reads/transactions/row effects, ref/file
inventory and timings. Existing log-follow cadence and bounded-reader contracts
have not been changed.
