# Owner-held implementation transfer

This describes the G5c.1 aggregate computation boundary. Current fresh databases
use schema 22; older operational schemas and live series attempts are not migrated.
The [in-place installation contract](in-place-installation-work.md) replaces
physical retirement/recreation in `ResourceBinding.install_transfer` and records
dependency effects, process/IPC recovery proof and disposition boundaries.
See [scratch custody](scratch-transfer-work.md) for the current fact/consumer
inventory, interruption cuts and equivalent-route measurements. The earlier
[aggregate computation work](aggregate-transfer-work.md) records the native-route
choice and historical measurements.

`ImplementationTransfer` runs inside the existing serialized repository owner
region using the owner's Git runner. The caller durably admits a unique attempt
token before calling it. `TransferIdentity` binds the attempt to the owner,
ticket, cycle workspace token, and exact commits **A** (original base), **H**
(retained checkpoint), and **B** (target product). There is no CLI entry point.

The caller's `require_source(identity)` proves that H belongs to the admitted
source execution and that A/B are the admitted bases. It also ensures these objects
remain reachable in the canonical object store until downstream custody. Use
the original generation/ref proof or independently owned retention evidence
appropriate to the origin; an object, matching SHA on an arbitrary ref, or
commit trailer is not evidence of the generation. Preparation and resolution
recheck this proof on reopen. The caller excludes editors during owner
operations, keeps them away from Git administration and owner receipts, and
handles worker retirement, target freshness, and publication authorization.

## Result contract

- `TransferReady` names **C**, its tree, net effect, and whether the aggregate was
  externally resolved. C is B or exactly one child of B. `path=None` means C
  is an exact source/target commit already in the canonical store. Otherwise
  `path` is an isolated repository whose detached HEAD is exactly C. After
  fresh owner and source checks the caller can fetch the exact C from this
  local path without updating an execution ref (and verify the resulting object
  before its own CAS and receipt boundaries). Neither kind of ready result is
  semantic approval, an execution checkpoint, or permission to start a worker.
- `TransferConflict` identifies the attempt, workspace, exact A/B/H and original
  unmerged paths. There is no ordinal or next-segment protocol. The editor changes files; the owner can
  stage specified paths with `stage_resolution` and observe the exact fully
  staged tree with `resolution_tree`. Staging alone never constitutes approval.
  `checkpoint_resolution` requires the active conflict and an authorization
  naming that exact tree and the reason for accepting it, including justified
  additional paths. Hidden or unresolved index entries, unstaged/untracked/
  ignored files, changed Git identity, and stale authorizations are refused.
  Checkpointing writes a commit object from the authorized tree and parent,
  without relying on the editor to make commits or change refs. An expected-old
  detached HEAD update roots the authorized C in this same checkout. No second
  checkout, application or external edit is needed after resolution.
- `TransferUnavailable` identifies a missing proof/object, unsafe request, or
  mismatched identity. Do not substitute a different source or candidate.
- `TransferInterrupted` identifies an unsettled effect or changed authorized
  material. Retain the files. The owner's existing shutdown exception may also
  propagate. Reopen the same admitted attempt: unexposed work can be recomputed;
  a changed exposed or authorized checkout cannot be silently replaced.

## Representation and progress

The caller proves source permission independently of Git topology. The computation
then requires H=A or H's complete parent tuple to be exactly `(A,)`; even an
otherwise linear multi-commit A..H series is refused. An unchanged base is refused: ordinary reviewed
continuation uses logical custody instead. If A/H have the
same tree, classify `source-empty` and return B. If H is
already in B's ancestry, return B as `already-ancestor`. These cases need Git
observations and one relational reservation, with no checkout, object copy or ref.

For a real transfer use an isolated Git checkout, index and administration
directory with a private per-attempt object pool. Git's object alternates read
the bound canonical store without copying history. The private checkouts all
write new objects only into their own pool. The indirection avoids a worktree
registration in the canonical repository and a chain of alternates for each
resolution. A linked worktree would share canonical configuration, refs and
maintenance; an independent fetch of A/H/B would copy reachable history just
to isolate Git state. Neither is needed here. Source retention still belongs
to the admitted caller; an alternate is not a canonical GC pin.

Apply H once with native `cherry-pick --no-commit` on detached B. Its sole parent
is the explicitly admitted A, so Git cannot silently choose another merge base
for a same-parent product replacement or an authorized non-linear target. Native
Git's default merge strategy handles binary content, attributes, modes,
renames/deletions, symlinks and gitlinks using Git trees. No submodules are
initialized or fetched in a candidate. Divergent gitlinks Git cannot merge
remain conflicts; downstream materialization still verifies recursive pins.
Compare the computed tree to B. An incorporated aggregate returns C=B without
writing an empty commit. Otherwise one deterministic technical commit object
has parent B and exactly the computed or authorized tree. Its detached HEAD root
survives until import and installation custody. Technical object formation does
not invoke review hooks or signing; fresh worker completion uses ordinary
aggregate candidate formation with its unchanged hooks/signing policy. C is
never a reviewed candidate or publication authorization.

The supported Git minimum remains 2.31. The useful tree-producing
`merge-tree --write-tree` interface is newer (2.38), and exact explicit-base
computation needs an interface beyond its legacy three-tree textual output.
Adopting it would require a new minimum or another algorithm/configuration
authority plus a separate conflict materializer. The single isolated native
application is the smaller supported route: one init, checkout and pick, with a
private object pool and one local import. It reuses existing retention/import
consumers rather than adding canonical object writes or private object-copy
protocols. Default native strategy selection also avoids requiring `ort` on
older Git. No merge/index engine or automatic semantic resolver is introduced.

The durable inventory is:

| Record | Evidence and replay boundary |
| --- | --- |
| `transfer_scratch` | Installation-attempt PK/FK, nullable random storage name, and checked cleanup disposition. A/B/H, owner, ticket, generation and canonical object location are not copied. Reservation publishes atomically; an unpublished random directory is never opened by replay. |
| `transfer_aggregate` | One immutable SQL outcome keyed/FK-bound to `workspace_installation.attempt`: checkout name, Git configuration digest, computed tree/HEAD and native conflict marker. A joins the source execution; B and H join the installation's exact target/checkpoint. The owner checks revision, live cycle/custody, open scratch and latest operation before the transaction. A lost unpublished outcome leaves unknown scratch retained; reopen computes afresh instead of adopting it. |
| `transfer_unmerged` | Original native index entries as scalar path/stage/mode/object-ID rows, keyed by attempt/path/stage and FK-bound to the outcome. These are native index stages, not transfer ordinals. Outcome and entries publish atomically. |
| `transfer_resolution` | At most one immutable decision, FK-bound to the aggregate attempt: staged tree, source-byte digest and justification. It precedes deterministic object formation and expected-old HEAD update. Reopen revalidates the tree/source and observes or settles this same result without another checkout or staging an already-authorized edit. |
| Scratch disposition | `open` becomes `retain` for unknown contents, or `remove` after exact native result and settled installation proof. `remove` becomes `removed` after rename/removal and directory sync; reappearing occupants after that acknowledgement HOLD. The native grave permits partial removal replay. No separate release file or repeated C/identity/entries claim remains. |

Candidate directories are outside ordinary execution checkout/ref discovery;
ordinary Git worktree prune cannot remove them. Unsettled and exposed conflict
material has no automatic release. The owner releases a ready result only after
the lifecycle has taken durable custody of C and any still-needed source
evidence. Abandoned scratch is retained for explicit disposition; it does not
prevent a fresh private computation or the downstream handoff of a proved C.
The attempt/release JSON writers, readers, serializers and test-only legacy file
fixtures are retired. `require_unlaunched_install` uses exact retained installation
and worker-admission absence, independently of scratch deletion. The per-segment
outcome/approval files and all their writers/readers are also retired.

## Shared lifecycle transaction

Both active update-base and **advanced-base** reviewed REWORK use `TransferTransaction` and
`ResourceBinding.install_transfer`. A distinct `workspace_installation.attempt`
identifies installation over the existing cycle workspace; it is not that
workspace's token or a new custody subject. SQLite `transfer_progress` owns the pending decision and
the installed result used for release; the candidate and binding journals prove
the individual effects. The old checkpoint, report, control admission and, for
REWORK, review binding remain origin evidence. The owner retains the original
worktree and work ref until a candidate is ready. The candidate location, A/B/H
appear in the service's blocked status and logs. Restart
reopens the same candidate and installation attempt.

Same-base reviewed REWORK uses the existing cycle workspace instead; see
[cycle workspace custody](cycle-workspace-work.md). It creates no transfer
intent, installation receipt or handoff recovery pin.

Edit the source files at the displayed candidate path, including any necessary
new files. Do not stage, commit or change Git administration. To confirm the
edits to the running owner, use:

```sh
devlegate reconcile resolve T-1 /absolute/candidate/path
```

The CLI captures the current source bytes. One runtime write records their
digest against the waiting conflict and records the mutable request receipt.
The acknowledgement means confirmation was recorded; the owner processes it
after admission. A retry with the same request ID returns that acknowledgement
even if the candidate has advanced. The owner re-observes source, attempt and
authority before approving the exact staged tree in the transfer journal. If
the owner stops between these writes, it resumes from whichever evidence is
durable. See service status for the result. Correct the edits and confirm
again if the owner reports unresolved markers or changed content. A new
attempt/target cannot reuse that confirmation. A stale target or assignment blocks handoff
and keeps the candidate. A gitlink conflict cannot be resolved by source edits.
In either origin, `devlegate reset T-1` can explicitly discard a waiting
transfer before installation if the exact source generation is safe to retire.
For active reconciliation this includes exact native candidate intent/availability
and independent source/worker/custody proofs. An absent unexecuted create intent
can be cancelled; a confirmed disappeared/replaced candidate cannot be recreated
or treated as reset authority. Reset refusal leaves
the conflict and checkpoint available for inspection. A successful
technical resolution requires worker validation: REWORK injects the bound
review, while active update-base admits RESUME on B with a fresh execution ID.
The source report is not published as a successful report on B. Change Explorer
can show the displaced H against A and the installed contribution against B.

Before local installation, the owner pins H locally and publishes immutable
evidence. The exact operation intent binds C to the source before
effects; proved native index/raw application, conditional ref update and exact
dependency validation precede transactional installation settlement. Actual execution
admission remains separate. No inode reservation or generation lock is used.
Installation changes workspace contents, not cycle custody or a remote publication slot.

The serialized owner advances proved reconciliation before ordinary scheduling.
Same-base active reconciliation retakes the checkpoint/publication path. A
renewed forward product advance before publication preserves H for transfer;
an already admitted publication settles its exact journal before that transfer.
A linear product advance can fast-forward the clean product checkout to the fresh
remote HEAD, then admit that exact agreed target. An immutable review candidate
is retained while transfer still needs it. The independently pinned source,
binding's origin digest and transfer progress prove local installation authority
before execution-ref effects. A same-parent
replacement or non-linear descendant requires `reconcile authorize-product`
with the exact pending execution and agreed local/remote product commit.
Arbitrary product rewrites are not eligible. The zero-delta automatic retry
retains its own retirement and admission path. Aggregate computation never omits
an input commit based on patch equivalence. Origin-specific no-effect eligibility
remains separate from exact computation: REWORK may consume incorporated C=B;
active reconciliation retains its existing eligibility hold where required.

Before installation, a new linear target can supersede an untouched mechanical
attempt. The owner retains old attempt evidence and assigns a fresh installation attempt;
an old confirmation cannot authorize it. Exposed conflicts, manual resolutions
and ambiguous edits stay available for a decision. Once installation has an
intent, the owner finishes that exact candidate and lease first. An installed,
unlaunched mechanical result can become the next source with its own installation
proof; earlier checkpoints, reports, and review inputs remain attributed to
their original generations. Reset of a later waiting conflict and abandonment
authority through a replaced installation use the same proof of a completed
install with no worker launch. Missing launch metadata alone is not that proof.
The owner advances one transaction per pass and
does not schedule a worker against a stale target.

Checkpoint publication uses the native immutable
[candidate protocol](candidate-publication-work.md). Normal publication and crash
replay retain the current generation, durable start HEAD, worker retirement,
report identity and checkpoint receipt proofs. Before a create-only push, the
owner records exact H/ref intent and execution attribution after observing absence.
An exact remote H can settle a lost result only with that committed intent.
Confirmed disappearance or replacement blocks; it never permits recreation.
No remote execution-branch update or acknowledgement ref is produced. Transfer
source/installation pins remain independent and do not become candidate authority.

### Clean upgrade boundary

Stop the owner at a quiescent boundary. Settle any old in-place update-base
rewrite (including its follow-up revalidation), pending REWORK, or worker/lifecycle
recovery with the runtime that admitted it before upgrading. Do not delete
journals, repair native rebase state, or recreate bindings by hand. The new owner
does not migrate old transfer progress or publish a retained checkpoint without
its report, independent generation proof, and retained exact source attribution.
Immutable reports, evidence pins, and settled resource
journals remain usable as historical evidence, including older REWORK predecessor
records and receipted rewrite, rollback, and rewrite-publication operations.
