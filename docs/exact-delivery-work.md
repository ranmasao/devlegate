# Exact accepted delivery — implementation boundary

This is the G3 implementation design and consumer audit. The relation below is
the replacement target, **not an assertion that it is installed**. Until the
coherent owner replacement is complete, the existing accepted-integration owner
remains the only operational authority. Do not introduce a second journal or
populate delivery rows by scanning historical reports.

## Small relation

`delivery.execution_id` is both its primary key and a foreign key to the existing
`review_disposition`. Its cycle is obtained through `execution`; admission must
require that execution to be the latest execution of its still-open cycle and
the disposition to be the exact applicable ACCEPT. A unique cycle association
and a partial unique index on outstanding delivery enforce one per cycle and at
most one outstanding obligation for the serial owner.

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
| Synchronize local product checkout | Independent branch/index/worktree safety and canonical ancestry | Product settlement is independent of local HEAD | Safe optional FF only; local HEAD never proves canonical settlement |
| Create local DONE | Product settlement still valid; exact applicable ACCEPT over the entire interval, dependencies and expected canonical predecessor | Validated control parent under owner CAS | Sole-parent exact-path move preserving blob and existing trailers; retain exact local commit |
| Publish local DONE | Exact retained parent/target, publication identity, current canonical control history | Exact target/parent obligation | Conditional push or observe exact historical DONE in canonical history, including after reopen; no second DONE |
| Complete locally | Exact canonical DONE and product settlement | Both settled facts | Atomically complete delivery and close only its cycle |
| Retire resources | Independent G2 custody, worker retirement, actual occupancy, exact generation and conditional release | Existing resource retirement obligation | Optional cleanup; refusal cannot reopen delivery or replay effects |

## Production paths requiring coherent replacement

- `runtime._run_iteration_body`: admission currently writes
  `accepted_integration`; pending work takes precedence even in idle phase.
  `_integrate_accepted`, `_complete_accepted`, `_acknowledge_done` and
  `_recover_accepted_control_predecessor` own effect advancement and closure.
- `recovery_workflow.recover_accepted_integration` independently synchronizes and
  calls the owner; `control_git_workflow.sync_control` classifies exact local and
  canonical control effects. These must use the same delivery advancement rule.
- `_published_accepted_execution_report`, `_find_accepted_integration_commit`
  and their callers mix historical inspection, cleanup proof and live recovery.
  Preserve explicit read-only historical evidence outside relation coverage;
  never use it to create a live obligation.
- Scheduler/status planning, service drain, startup validation, reset, DROP,
  abandonment and cleanup dependency checks consume pending integration,
  directly or through state snapshots. All must query the single relation;
  absence from coordinator phase is not absence of work.
- Hosted `published_status_payload` also decodes `runtime_state.payload` directly
  inside its read transaction, rather than going through the owner's state
  accessors. `_admission_barrier` and `_make_status_snapshot` read snapshots;
  failure supersession/pruning scans pending markers to withhold retry authority.
  Updating only `_has_pending_accepted_integration` would miss these readers.
- Immediate integrated cleanup and later cleanup cohorts retain exact report,
  generation and DONE identity. `execution_ref_retirement` remains independent:
  delivery history cannot prove current ref ownership, worker retirement or
  occupancy. Its replacement belongs to a later resource-effect boundary, not
  to delivery completion.

## Transitional safety work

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

The coherent relation/owner replacement must still remove the old aggregate,
duplicate control recovery/selection and product-transition progress together.
Installing a new relation while retaining that aggregate as operational authority
would violate this design. No production migration or synthetic historical
admission is authorized.
