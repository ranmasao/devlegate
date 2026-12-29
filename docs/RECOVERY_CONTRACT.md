# Recovery Contract

Recovery has four separate decisions. Observation reads Git, worktrees, runtime
state, and worker containment without changing them. Validation proves the
immutable admission and the side effect at the current WAL boundary. Resolution
performs one lease- or CAS-guarded repair only after validation. Final
disposition is resume, complete, quarantine, or fail-closed investigation; there
is no unbound operator repair route. A failed observation is not a final
disposition when a later validation can resolve it.

## Durable Boundaries

| Phase / completed effect | Minimum proof for continuation | Resolution | Unsafe result |
| --- | --- | --- | --- |
| `idle`, `merge_pending` | Exact recorded product/control coordinates and clean owner checkout | Complete or replay the exact fast-forward | Stop before another merge |
| `agent_pending` | Ticket id, title, body, dependencies, immutable control admission, base, execution binding, registered worktree, and explicit `worker_identity: null` | Adopt only an ancestor-descendant control update with unchanged ticket meaning; prepare or reuse only an exactly bound generation | Keep evidence and stay blocked; never launch a worker |
| Rework preparation | Valid review/source binding, previous checkpoint and independent source/target custody and pins | Repeat only a proved missing installation action | Reject foreign or missing source evidence |
| Rework installed, unlaunched | Registered workspace, exact installed HEAD/custody, valid review binding and explicit worker non-admission proof | Preserve permitted WIP and continue preparation | Do not clean, reset, remove, or replace dirty files |
| `worker-launch`, `worker-running` | Exact persisted worker identity and an absent containment/process observation | Normalize only after absence proof, then apply retry policy | Quarantine while live or indeterminate; no duplicate launch |
| `post-worker` | Worker is retired and no durable report exists | Normalize as lost worker outcome | Never invent a report |
| Checkpoint/publication | Bound report, exact checkpoint receipt, native source/create intent; local clean source before create | Create H only under absence lease, or settle exact pending candidate result | Preserve state for reconciliation; no ref rewrite or confirmed candidate recreation |
| `lifecycle` | Bound report plus product and control lineage | Apply or recognize the exact lifecycle effect | Offer drop only after exact evidence and absent worker proof |
| Accepted integration | Exact ACCEPT, A/H/P, native delivery and exact control/product topology | Publish only reviewed H or recognize canonical inclusion, then settle exact DONE | HOLD incompatible product; no post-review transformation |

For settled no-start versus unknown launch, the exact bounded continuation and
immutable manual dispatch grant are specified in
[launch recovery](launch-policy-proposal.md). Ordinary historical mutable
receipts do not inherit that grant. The remaining IPC admission/ACK/lost-ID cuts
and proposed bounded coordination follow-up are documented in the
[D004 research and design](ipc-admission-recovery-design.md); that proposal is
not implemented recovery policy.

There is no live workspace-repair backend and no automatic SHA repair.
`recovery_workspace.py` only inspects a persisted pre-worker binding read-only;
a topology that cannot be proved reusable is reported as `UNSAFE` and blocked.
The only current bound preparation is `ResourceBinding.prepare`/`prepare_handoff`
and `ReworkTransfer` in `ServiceEngine._prepare_execution_workspace`, each driven
by committed relational authorization and independent effect receipts. No CLI, IPC, startup route,
matching path, ref, or SHA creates generation authority.

Immutable admission identity includes the admitted control revision, ticket
meaning, execution id, product base, branch, and worktree path. Mutable
observations include a later control descendant and remote heads. A control
descendant is adopted only after ancestry and unchanged title, body,
dependencies, state, and runnable eligibility are proved; it never rewrites the
immutable admission revision. Unknown review fields, invalid review digests, or
invalid attribution remain rejected. Local persisted review bindings require the
exact current fields (`content`, `path`, `publication`, `transition`, `sha256`);
obsolete compatibility markers are unknown fields, not recovery authority.

### Failed execution after review

A transport-failed execution is not a reviewed generation, even when it emitted
a valid worker claim. Its report and checkpoint must remain distinct from the
earlier immutable review binding. A report's branch name, path and checkpoint
do not prove that a currently observed worktree or ref is still owned by that
execution: a ref can be deleted and recreated at the same object ID. A clean
worktree and matching remote SHA alone do not establish that missing ownership.

The runtime refuses automatic continuation when a failed execution follows an
earlier potentially reviewed generation. Preserve both reports, review
artifacts, checkpoints, refs and worktrees for investigation. Resuming such a
historical execution requires generation-bound ownership evidence; a matching
path, ref or SHA and a historical operator receipt cannot create it. The
ordinary rework preparation and bound pre-worker preparation must not be used
to replace the failed generation on that basis.

## Blocking And Isolation

`blocked` and `UNSAFE` diagnostics name the missing proof and preserve the
observed state. They do not authorize a mutation. A blocked lifecycle execution
can be isolated with `devlegate drop <ticket-id>` only when the exact execution,
checkpoint, report, and absent worker ownership are proven. Drop pins evidence,
records a durable disposition, retires only proven clean resources, and returns
the service to `idle`; future eligible tickets can then proceed. The owner
automatically advances proved same-base and linear product reconciliation.
Unsafe or ambiguous evidence stays blocked; explicit reconciliation cannot
bypass ownership checks.

The recovery matrix and crash-boundary test coverage are maintained in
`tests/RECOVERY_MATRIX.md`. Runtime gates are centralized in
`recovery.py`, `recovery_workspace.py`, `recovery_transactions.py`, and
`recovery_workflow.py`; their mutations repeat their immediate precondition
checks in `runtime.py`.
