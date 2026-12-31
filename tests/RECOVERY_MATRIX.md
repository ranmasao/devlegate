# Recovery Matrix

The process boundary is real: the acceptance tests kill the foreground service
with SIGKILL and start a new service against the same SQLite database, Git
repositories, and worktrees.

| Boundary | Durable evidence | Process B action | Same execution | Worker rerun | Result / fail-closed rule |
| --- | --- | --- | --- | --- | --- |
| idle / before sync | idle plus handled generations | Re-observe Git and continue polling | N/A | No | Restart is inert; invalid Git state blocks |
| merge_pending before effect | A, B, changed paths, control head | Verify A/B and fast-forward exactly to B | N/A | No | Divergence or rollback is fatal |
| merge_pending after effect | Same coordinates; local HEAD is B | Recognize local B and finalize synchronization | N/A | No | Unexpected local generation blocks |
| agent_pending | Ticket, title, body, dependencies, A, immutable control admission, execution id, explicit no-worker marker, workspace binding | Revalidate and adopt a compatible control descendant, then resume the admitted workspace and launch once | Yes | One | Divergent history, changed ticket meaning, omitted ownership marker, or unsafe workspace ownership blocks |
| worker-launch | agent_running, no worker identity | Keep service alive and blocked | No | No | Ownership cannot be proven absent |
| worker-running, matching live | Exact worker identity is live | Keep service alive and blocked | No | No | Never signal or duplicate the live worker |
| worker-running, absent | Exact identity is absent | Normalize process loss and use RESUME policy | No | One RESUME | Product/control generation must still match |
| first durable worker return | Exact native return/boundary and pending result; optional immutable terminal interruption | Prove exact retirement before normalizing the result or held continuation | Yes | Only an eligible exact-session continuation | Before this transaction, existing process-loss rules apply; interruption observation alone never authorizes launch |
| post-worker | Worker retired; first-return result durable | Reprove integrity and continue checkpointing the same result | Yes | No | Never fabricate a report or grant continuation without exact START/custody; integrity failure preserves WIP |
| checkpointing | Worker result, independent generation/retirement and relational formation | Form the retired worker's aggregate on A before admission, or replay an exact completed formation | Yes | No | Incomplete admission, including a durable native return without settlement, holds without rerunning hooks; exact explicit disposition remains separately authorized |
| post-checkpoint | Report and exact H durable | Re-observe product and continue publication | Yes | No | Product movement triggers reconciliation |
| publishing before push | H and expected remote R durable | Atomically push H and its exclusive acknowledgement | Yes | No | Unexpected remote history blocks |
| publishing after push | Exact publication intent, remote H and its atomic acknowledgement | Settle the effect and continue | Yes | No | Matching branch SHA without the acknowledgement is insufficient |
| post-publication | Remote equals exact H | Re-prove H and enter lifecycle | Yes | No | Remote drift blocks |
| lifecycle before side effect | Report and lifecycle binding durable | Apply one exact lifecycle commit | Yes | No | Invalid report/control lineage blocks |
| lifecycle after side effect | Exact lifecycle commit exists locally/remotely | Observe and reuse the existing commit | Yes | No | Contradictory control history blocks |
| pending reconciliation | A/H, recorded interruption and independent source evidence durable | Resume same-base publication or transfer to the exact observed linear B | For same base | Only after transfer | Interrupted executions require explicit recovery; ambiguous ownership, stale edits and unauthorized history changes block |
| resolved reconciliation | Effective B and resume_required durable | Preserve RESUME requirement | Future new execution | No during restart | Stale H is never published as normal work |
| accepted integration before effect | ticket + H + R durable; local=R, remote=R | Derive and prove exact C from R, then integrate | N/A | No | Missing evidence or intervening control generation blocks |
| accepted product effect | ticket + H + R durable; product effect is published/proven | Re-prove control lineage from R independently | N/A | No | Product success never weakens control-lineage proof |
| accepted control commit effect | ticket + H + R durable; local=R--C, remote=R | Verify exact C and publish its SHA | N/A | No | Only exact C rooted directly at R is publishable |
| accepted control push effect | ticket + H + R durable; remote=R--C | Recognize exact C as already published and clear intent | N/A | No | Remote contradiction blocks |
| mutable receipt after ACK | Receipt is admission evidence only | Preserve receipt; do not dispatch it | N/A | No | New request id is required for liveness |

The generic launch and mutable-receipt rows above have a specific current
exception: proved settled no-start uses the native bounded continuation and exact
immutable manual dispatch grant described in
[`docs/launch-policy-proposal.md`](../docs/launch-policy-proposal.md). Unknown
ADMITTED remains HOLD; ordinary historical receipts remain non-dispatchable.
The scoped [D004 decision map](../docs/ipc-admission-recovery-design.md) records
the remaining ordinary admission, lost-ACK and lost-ID gaps and proposed tests.

The `checkpointing` and `publishing` rows have no unbound live implementation.
Normal execution and replay first prove the one current generation, valid
durable start HEAD, retirement of every launched handoff generation (or install
proof for an unlaunched transfer), report identity, independent intent, settled
relational formation outcome, handoff-proved upstream predecessor and, when
pending, the exact publication and marker acknowledgement intents plus a valid
remote branch/acknowledgement pair. No pin, push or report write precedes those
proofs. A legacy active state without that authority refuses before any fetch or
push; it is resolved only at the quiescent upgrade boundary, never by SHA
inference or state conversion.

## Rework Preparation Replay

Every newly admitted execution also has the independent generation evidence
described in `docs/resource-identity.md`. Missing/replaced witnesses block all
of the execution-resource rows above. A pre-effect SQLite-only admission can
finish its independent intent only with wholly absent recorded/current resources;
an existing or partially written evidence directory is not repaired. The
generation proof API only observes these conditions and cannot finish admission.

`test_resource_binding.py` covers local replacement and creation-effect faults.
`test_resource_binding_owner.py` exercises real owner admission, handoff receipts,
worker group retirement, relational formation settlement, concurrent owners and
native conflict/abort/continue with a second rewrite after restart.
The CLI topology tests distinguish completed formation from an admitted native
commit interrupted before acknowledgement; the latter holds without repeating
the mutation. `test_aggregate_formation.py` also exercises interruption after a
durable native return: explicit RESET requires the same exact base, message and
source-tree attribution as a lost return, and preserves unattributable sources.
Historical unbound runtime coordinates cannot be converted into fresh generation
ownership, even if a legacy repair operation previously reconstructed the path.

Rework preparation records each completed installation side effect. Replay proves
the retained exact report/source association, independently retained source pin,
worker retirement and local source/target custody before installation. It never
replaces a remote workspace predecessor. Candidate creation and retirement replay
use native exact intent/confirmation/authorization in `test_checkpoint_candidate.py`
and real owner paths in `test_candidate_owner.py`.

A dirty workspace at this final pre-worker stage is reusable only when it is
registered at the deterministic execution path, has the proved installed
HEAD/custody, has validated rework provenance, and has independent durable
worker non-admission proof. The edits are preserved; no reset, clean,
or replacement occurs. All other dirty or ambiguous workspace states remain
unsafe and blocked for investigation; a path, ref or SHA match is not repair
authority.

## Interrupted Fast-Forward Command Traces

The product and control paths intentionally have different interruption
authority. `resolve` and status/identity commands below are local observations
(Tier 1); `merge` is a local checkout/ref mutation (Tier 3). No command in this
recovery path writes a remote repository; a fetch, if present, is a Tier 3
remote read that also writes local objects and tracking refs.

| Path | Before interruption | After interruption | Decision |
| --- | --- | --- | --- |
| Product, normal | `rev-parse remote-ref` (observe target), `merge --ff-only expected-new`, then `branch`, `worktree root`, `status`, `rev-parse HEAD` | No retry | Complete only after exact target and clean checkout are re-observed |
| Product, interrupted before effect | Same commands through interrupted `merge`; then `branch`, `worktree root`, `status`, `rev-parse HEAD`, WAL coordinate checks, `rev-parse remote-ref` | One bounded `merge --ff-only expected-new`, then the same identity/status/HEAD observations | Retry only for exact product `merge_pending` coordinates and unchanged target; never merge the tracking ref |
| Product, interrupted after effect | Same commands through interrupted `merge`; then identity/status/HEAD observations | No merge retry | Complete from the observed exact target |
| Control, normal | `fetch --prune origin/control`, resolve remote and HEAD, ancestry checks, `merge --ff-only origin/control`, then resolve HEAD | No retry | Control sync may complete normally |
| Control, interrupted | Same commands through interrupted control `merge` | No merge retry in the product transport or WAL path | Propagate interruption; a later fresh control sync must establish its own admission |

Product target resolution before mutation and post-interruption branch,
worktree-root, status, HEAD, and target observations are local proofs, not
effects. The product retry, when authorized, invokes the exact
admitted commit object once; it cannot follow a tracking ref advanced from B
to C. The control path has no retry invocation: its interrupted merge is
propagated, and the next fresh sync re-observes and performs one normal merge.

Stage-less and `pre-checkpoint` active rows are not recovery inputs. They are
blocked with the current state unchanged and no worker, Git or migration effect;
the normal worker path persists `worker-running` and then `post-worker`. Only a
current generation with its matching worker receipt, an absent worker for
`worker-running`, or a retirement receipt for `post-worker` may be normalized,
and retry candidates remain failed executions only.

## Accepted Integration R/H/C Model

The accepted-integration section uses local terminology that is distinct from
the product reconciliation A/B/H coordinates:

* `R` is the exact control HEAD persisted at accepted-integration admission.
* `H` is the accepted product checkpoint persisted with the ticket intent.
* `P` is the durable, observed control predecessor for `C`; fresh intents set
  `P == R`, while verified recovery can advance only `P` once.
* `C` is the exact accepted-to-done control commit, with `parent(C) == P`.

The durable intent is `ticket_id + H + R`. Recovery starts from that exact
persisted provenance. `C` is not discovered by arbitrary history search. A
valid `C` somewhere in ancestry does not authorize publishing any descendant;
automatic unpublished recovery is valid only for exact `C` rooted directly at
the durable predecessor `P`.

Replay can adopt a descendant `P` only before the done effect, after
proving `R` is its ancestor, local and remote both equal `P`, the accepted
ticket and its execution-evidence tree are byte-identical at `R` and `P`, each
completed dependency has the same identity at both revisions, and the ticket
remains accepted with all dependencies done. It writes `P` to the
intent before creating `C`; `R` and the execution admission identity remain
immutable. Control publication always leases the observed `P`; a failed push
is accepted only when re-observation proves the exact `C` was published.

| Control topology | Recovery rule |
| --- | --- |
| local=P, remote=P, before control effect | Create and prove exact C from P; no intervening control generation is allowed |
| local=R--C, remote=R | Publish exact SHA C, never generic HEAD |
| local=R--C--X, remote=R | Fail closed; valid C does not authorize descendant X |
| local=R--X, remote=R | Fail closed |
| remote=R--C | Recognize exact C as already published; do not create a second integration commit |
| remote=R--C--D | Prove first transaction descendant C from R; accept integration and do not rewrite or republish history |
| remote=R--X--C | Fail closed because parent(C) is not R; no rebase, cherry-pick, or merge |
| local=C, remote=X, with divergent histories from R | Fail closed; never force push |

Delivery settlement and scheduler observation are distinct. Integration returns
the explicitly processed `(handled_control_head, handled_todo_fingerprint)` pair;
normal scheduling and recovery save that pair without resampling the checkout.
When the clean checkout is exactly the proved DONE commit, acknowledgement saves
that HEAD and its matching todo fingerprint atomically with delivery completion.
When the checkout is later, historical acknowledgement preserves the prior
explicit pair: ancestry does not mark the descendant's todo work processed.

`test_recovered_delivery_processed_control_pair` uses the external second-owner
Git recorder, kills recovery after its final save but before status/idle refresh,
and physically reopens SQLite. Its schedules cover exact DONE, an explicitly
processed descendant, an independently unseen descendant with runnable future
work, and interruption before acknowledgement. The unknown-control-effect test
also records the second owner's refusal and absence of product/control pushes.
