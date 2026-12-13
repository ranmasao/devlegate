# Exact accepted delivery — implementation boundary

This is the G3 relation/effect design and consumer audit. Fresh schema 9 installs
the native delivery relation. It refuses incompatible databases; there is no
migration, JSON mirror or admission reconstructed by scanning historical reports.

## Small relation

`delivery.execution_id` is both its primary key and a foreign key to the existing
`review_disposition`. Its cycle is obtained through `execution`; admission must
require that execution to be the latest execution of its still-open cycle and
the disposition to be the exact applicable ACCEPT. A unique cycle association
and a partial unique index on outstanding delivery enforce one per cycle and at
most one outstanding obligation for the serial owner.
The admission trigger explicitly refuses any existing pending row before unique
index resolution, including `INSERT OR REPLACE` with recursive triggers disabled;
implicit conflict replacement cannot discard the retained subject or its progress.

The immutable admission scalar `accepted_control` bounds initial applicability.
Ticket identity, review decision, publication commit/blob, reviewed checkpoint H
and effective base A come from existing execution/publication/disposition rows.
They must not be copied into a mutable delivery document. A/H refer to commit
identities, not tree equality. Resource generation remains bound by the exact
immutable report and existing resource authorization.

Necessary effect facts are nullable scalar columns: `product_expected_old`,
`product_settled_tip`, `control_parent`, `done_commit`, and `completed`. Before a
product push, owner revision CAS commits the exact eligible expected-old tip.
Before a control effect, CAS commits the validated parent; the exact resulting
commit is retained before publication. Nullability/order checks and monotonic
update constraints prevent rewriting settlement or completing without both
effects. Completion and closure of that exact execution's cycle share the
existing owner SQLite transaction. Completed attribution is retained.

An unsatisfied expected-old lease is not a new admission. Revalidate the exact
subject and forward history before changing an unexecuted precondition. A
settled tip must remain an ancestor of every subsequent admitted product
observation. Missing objects, failed ancestry reads and contradictory observations
are uncertainty, never a negative ancestry proof or a permission to replay.

## Effect-boundary table

| Boundary | Required independent proof | Durable fact before effect | Settlement |
| --- | --- | --- | --- |
| Admit delivery | Exact current execution/cycle, retained immutable report publication and exact applicable ACCEPT | One delivery row, accepted control boundary, owner revision CAS | No Git effect |
| Observe product already contains H | Fresh configured canonical P; A ancestor of H and P; H ancestor of P | Existing exact delivery admission | Commit observed P as product settlement; no push or commit |
| Publish product H | Same exact subject; A ancestor of P and P ancestor of H; exact independently proved checkpoint publication/availability | Exact P expected-old under owner CAS | Push only H with exact lease; freshly prove H in admissible forward canonical history; persist settlement before DONE |
| Synchronize local product checkout | Independent branch/index/worktree safety; actual fetched target extends the observed settled product lineage | Product settlement is independent of local HEAD | Safe optional FF to the proved exact fetched commit only; unknown/rewritten fetched history refuses before checkout/control effects |
| Create local DONE | Product settlement still valid; exact applicable ACCEPT over the entire interval, dependencies and expected canonical predecessor | Validated control parent under owner CAS | Sole-parent exact-path move preserving blob; actual commit must have exactly the modern execution/checkpoint attribution before target admission/publication |
| Publish local DONE | Exact retained parent/target, publication identity, current canonical control history | Exact target/parent obligation | Conditional push or observe exact historical DONE in canonical history, including after reopen; no second DONE |
| Complete locally | Exact canonical DONE and product settlement | Both settled facts | Atomically complete delivery and close only its cycle |
| Retire resources | Independent G2 custody, worker retirement, actual occupancy, exact generation and conditional release | Existing resource retirement obligation | Optional cleanup; refusal cannot reopen delivery or replay effects |

## Production consumers

- `runtime._run_iteration_body`: admission writes `delivery` through owner CAS;
  pending work takes precedence even in idle phase.
  `_integrate_accepted`, `_complete_accepted`, `_acknowledge_done` and
  `_recover_accepted_control_predecessor` own effect advancement and closure.
- `recovery_workflow.recover_accepted_integration` synchronizes observations and
  calls the same owner advancement; `control_git_workflow.sync_control` recognizes
  an exact unpublished local DONE against the retained control parent.
- `_published_accepted_execution_report` is removed. Live replay reads the exact
  delivery execution and target, rather than selecting a report or historical
  DONE by ticket/SHA. `_find_accepted_integration_commit` remains read-only
  historical/cleanup inspection, including evidence outside relation coverage;
  it never creates a live obligation.
- Scheduler/status planning, service drain, startup validation, reset, DROP,
  abandonment and cleanup dependency checks consume pending integration,
  directly or through state snapshots. All must query the single relation;
  absence from coordinator phase is not absence of work.
- Hosted `published_status_payload` also decodes `runtime_state.payload` directly
  inside its read transaction, rather than going through the owner's state
  accessors. `_admission_barrier` and `_make_status_snapshot` read snapshots;
  failure supersession/pruning scans pending markers to withhold retry authority.
  Hosted status now reads `delivery` in that same read transaction. Other snapshot
  consumers use its joined read-only projection; the projection is excluded from
  `runtime_state.payload` and cannot admit or update delivery.
- Immediate integrated cleanup and later cleanup cohorts retain exact report,
  generation and DONE identity. `execution_ref_retirement` remains independent:
  delivery history cannot prove current ref ownership, worker retirement or
  occupancy. Its replacement belongs to a later resource-effect boundary, not
  to delivery completion.

## Exact effects and retained boundaries

The descendant-merge producer and its nested progress decoder are removed: they
created and published a new product commit after ACCEPT. Incompatible product
advance now HOLDs the original accepted subject and preserves WIP. No
automatic reconciliation/requeue protocol is introduced here. Existing
pre-acceptance transfer/rework remains separately authorized.

Exact product eligibility checks A→H and A→P, then observes H→P or publishes only
H when P→H. The postcondition also requires the initially observed P to remain
in the resulting forward history. Identity shortcuts avoid repeated ancestry
queries, and a local checkout already at the observed canonical tip needs no
additional synchronization. Missing/contradictory checkpoint or publication
receipts refuse even when the original checkout is absent. A fresh exact
candidate upstream observation is required before a new product push.
When synchronization fetches a newer target, that actual observation must contain
the just-observed settlement tip, not only A or a same-tree commit. The merge uses
the proved commit identity rather than rereading the mutable tracking ref.

`DeliveryUpdate` supplies only the exact execution and a native effect boundary.
SQLite enforces immutable admission, one execution per cycle, one outstanding
delivery, ordered effect facts and monotonic settlement. Completion closes that
exact latest cycle in the same transaction. Both product intent and settled
lineage survive restart; subsequent observations must be descendants of the
retained tip, even if a rewind would otherwise permit a fresh FF to H.
Local DONE creation, local-commit recovery and canonical settlement share exact
modern attribution proof; missing, wrong or conflicting execution/checkpoint
trailers cannot authorize a native delivery. Trailerless inference remains only
historical read-only inspection. A lost ACK of an independently proved canonical
DONE can close its original subject despite a later product contradiction; this
does not authorize new product/control publication. Optional cleanup still proves
current product inclusion and independent custody before any retirement.

Checkpoint formation and immutable report/review publication retain their existing
formats. The subsequent [candidate cutover](candidate-publication-work.md) replaces
publication operation receipts with native source/intent/confirmation and adds
explicit report source locators. Missing disposable
refs and checkout cannot veto an independently included H, but missing or
contradictory checkpoint/source evidence still refuses. An unpublished H
requires current exact upstream candidate availability before product intent.
G2 retirement still proves worker retirement, actual custody/occupancy and
conditional release independently. These publication/retirement effects are the
later replacement boundaries, not extra delivery statuses.

## Validation and measurement limits

The focused real-Git regressions cover exact A/H/P positions, unpublished
candidate availability, absent disposable resources, incompatible/unknown
history, stale owner revision, product intent and settlement, local DONE and
canonical DONE cuts. The service crash driver now cuts native scalar boundaries;
the descendant-merge replay and synthetic legacy-aggregate fixtures are retired.
SQL regressions exercise exact admission, duplicate and competing admissions,
cycle association, monotonic settlement and rollback of atomic cycle closure.
Real commit-msg hooks exercise message-only corruption of otherwise exact local
DONEs, including replay. Bare-remote sync-fetch cuts cover a rewind, an incompatible
descendant, unknown ancestry and an eligible later forward tip after durable
settlement. Canonical-DONE versus local-unpublished cuts followed by product rewind
separate historical ACK from new-effect permission, with clean and dirty resources.
The reopening fixture loses the actual ACK rather than recreating an obligation
after a completed cycle. Existing status/domain rendering is preserved; hosted
SQL and snapshot parity checks use the native pending projection.

The [bounded BASE-to-replacement cost comparison](exact-delivery-costs.md)
records actual Git/remote-class, SQLite, binding-file and time observations for
normal FF, H=A, already-forward H, incompatible history and interrupted effects.
The admitted BASE source was reconstructed with complete reverse admitted diffs
after a workspace-local archive; it is not the first retained safety checkpoint.
Git counts are mixed after the required fetched-lineage and exact DONE proofs;
SQL work increases for native effect-boundary CAS and retained attribution.
No overall speedup, SQL
reduction or global metadata-file reduction is claimed. Residual time is an
upper bound on orchestration-only work; the comparison documents its limits.
