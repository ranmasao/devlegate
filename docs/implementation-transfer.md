# Owner-held implementation transfer

`ImplementationTransfer` runs inside the existing serialized repository owner
region using the owner's Git runner. The caller durably admits a unique attempt
token before calling it. `TransferIdentity` binds the attempt to the owner,
ticket, source generation, and exact commits **A** (original base), **H**
(retained checkpoint), and **B** (target product). There is no CLI entry point.

The caller's `require_source(identity)` proves that H belongs to the admitted
generation and that A/B are the admitted bases. It also ensures these objects
remain reachable in the canonical object store until downstream custody. Use
the original generation/ref proof or independently owned retention evidence
appropriate to the origin; an object, matching SHA on an arbitrary ref, or
commit trailer is not evidence of the generation. Preparation and resolution
recheck this proof on reopen. The caller excludes editors during owner
operations, keeps them away from Git administration and owner receipts, and
handles worker retirement, target freshness, and publication authorization.

## Result contract

- `TransferReady` names **C**, its tree, net effect, and whether any step was
  externally resolved. C is B or a proved descendant of B. `path=None` means C
  is an exact source/target commit already in the canonical store. Otherwise
  `path` is an isolated repository whose detached HEAD is exactly C. After
  fresh owner and source checks the caller can fetch the exact C from this
  local path without updating an execution ref (and verify the resulting object
  before its own CAS and receipt boundaries). Neither kind of ready result is
  semantic approval, an execution checkpoint, or permission to start a worker.
- `TransferConflict` identifies the attempt, workspace, series ordinal,
  source commit, and parent at the stop. The editor changes files; the owner can
  stage specified paths with `stage_resolution` and observe the exact fully
  staged tree with `resolution_tree`. Staging alone never constitutes approval.
  `checkpoint_resolution` requires the active conflict and an authorization
  naming that exact tree and the reason for accepting it, including justified
  additional paths. Hidden or unresolved index entries, unstaged/untracked/
  ignored files, changed Git identity, and stale authorizations are refused.
  Checkpointing writes a commit object from the authorized tree and parent,
  without relying on the editor to make commits or change refs. The next
  segment starts from that commit in a fresh checkout. A subsequent conflict
  has its own identity and needs its own authorization.
- `TransferUnavailable` identifies a missing proof/object, unsafe request, or
  mismatched identity. Do not substitute a different source or candidate.
- `TransferInterrupted` identifies an unsettled effect or changed authorized
  material. Retain the files. The owner's existing shutdown exception may also
  propagate. Reopen the same admitted attempt: unexposed work can be recomputed;
  a changed exposed or authorized checkout cannot be silently replaced.

## Representation and progress

`commit_range`, `commit_parents`, and `prove_linear_lineage` verify the ordered
single-parent A..H contribution. Same base returns H exactly. If A/H have the
same tree, classify `source-empty` and return B (or H for same base). If H is
already in B's ancestry, return B as `already-ancestor`. These cases need Git
observations and one immutable intent, with no checkout, object copy or ref.

For a real transfer use an isolated Git checkout, index and administration
directory with a private per-attempt object pool. Git's object alternates read
the bound canonical store without copying history. The private checkouts all
write new objects only into their own pool. The indirection avoids a worktree
registration in the canonical repository and a chain of alternates for each
resolution. A linked worktree would share canonical configuration, refs and
maintenance; an independent fetch of A/H/B would copy reachable history just
to isolate Git state. Neither is needed here. Source retention still belongs
to the admitted caller; an alternate is not a canonical GC pin.

Cherry-pick each source commit with Git's `ort` strategy on detached HEAD,
preserving order, author/message and empty picks. This handles binary content,
mode changes, renames/deletions and gitlinks using Git trees. No submodules are
initialized or fetched in a candidate. Divergent gitlinks Git cannot merge
remain conflicts; downstream materialization still verifies recursive pins.
Compare the actual B and C trees for `changed` or `target-tree-unchanged`, even
when different commit IDs already incorporated the change. Mechanical replay
recomputes the same contribution; unpublished rewritten commit IDs need not
survive recomputation (Git can assign a new committer time). A published C is
exact and is never selected by ancestry alone.

The previous transfer implementation used directory/repository/import/
materialization receipts and private A/H/B refs, then intent/done records per
pick plus conflict/approval records. A lost checkout, ref or pick acknowledgment
could wedge every replay. The replacement's durable inventory is:

| Record | Evidence and replay boundary |
| --- | --- |
| Attempt intent | Binds exact A/B/H and caller identity to the source object store and, only for a real transfer, the filesystem identity of the private volume and pool. Reservation publishes atomically; an unpublished random directory is never opened by replay. |
| One outcome per segment | Binds an owned private checkout, start, exact HEAD and ready/conflict position (including the original unmerged paths) to the attempt. In a clean N-commit transfer this is one checkout, N native picks and one outcome, with no per-pick writes, fetches or pins. Immediate native Git results, parents and cleanliness are checked before publication, without durable physical identities or reflog continuity. If publication was lost, replay creates a fresh scratch from the admitted start and never adopts, resets or overwrites the previous scratch. |
| One authorization per exposed conflict | Records the exact resolution tree and justification before writing its deterministic commit object. Repeating that write is safe; HEAD and conflict files stay in place. Revalidate the staged tree before continuing. The next outcome seals progress beyond that conflict. |
| Release tombstone | Records downstream custody of exact C before removing attributed, unchanged storage. Native candidate checks and the exact reserved storage name permit interrupted rename/removal settlement. If there is unpublished scratch, retain the whole volume, including its object pool; it may contain edits and is never an adoption or automatic deletion target. |

Candidate directories are outside ordinary execution checkout/ref discovery;
ordinary Git worktree prune cannot remove them. Unsettled and exposed conflict
material has no automatic release. The owner releases a ready result only after
the lifecycle has taken durable custody of C and any still-needed source
evidence. Abandoned scratch is retained for explicit disposition; it does not
prevent a fresh private computation or the downstream handoff of a proved C.

## Shared lifecycle transaction

Both active update-base and reviewed REWORK use `TransferTransaction` and
`ResourceBinding.install_transfer`. The new execution's resource generation is
its transfer attempt. SQLite `transfer_progress` owns the pending decision and
the installed result used for release; the candidate and binding journals prove
the individual effects. The old checkpoint, report, control admission and, for
REWORK, review binding remain origin evidence. The owner retains the original
worktree and work ref until a candidate is ready. The candidate location, A/B/H
and conflict step appear in the service's blocked status and logs. Restart
reopens the same candidate and installation generation.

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
again if the owner reports unresolved markers or changed content. A subsequent
conflict needs its own confirmation. A stale target or assignment blocks handoff
and keeps the candidate. A gitlink conflict cannot be resolved by source edits.
In either origin, `devlegate reset T-1` can explicitly discard a waiting
transfer before installation if the exact source generation is safe to retire.
For active reconciliation this includes an absent upstream or one still at H;
an upstream at an older checkpoint is not reset authority. Reset refusal leaves
the conflict and checkpoint available for inspection. A successful
technical resolution requires worker validation: REWORK injects the bound
review, while active update-base admits RESUME on B with a fresh execution ID.
The source report is not published as a successful report on B. Change Explorer
can show the displaced H against A and the installed contribution against B.

Before local installation, the owner pins H locally and publishes immutable
evidence. The exact pending logical custody subject binds C to the source before
effects; observed source retirement, conditional ref update and native target
materialization precede the transactional custody switch. Actual execution
admission remains separate. No inode reservation or generation lock is used. A remote
predecessor replacement is lease guarded. Replay can settle an exact observed
remote outcome only with the corresponding independent publication intent.

The serialized owner advances proved reconciliation before ordinary scheduling.
Same-base active reconciliation retakes the checkpoint/publication path. A
renewed forward product advance before publication preserves H for transfer;
an already admitted publication settles its exact journal before that transfer.
A linear product advance can fast-forward the clean product checkout to the fresh
remote HEAD, then admit that exact agreed target. A published execution ref
may be replaced only by a transfer retaining its source and proving the exact
owned ref and predecessor lease. The binding's origin digest and transfer
progress record that authority before execution-ref effects. A same-parent
replacement or non-linear descendant requires `reconcile authorize-product`
with the exact pending execution and agreed local/remote product commit.
Arbitrary product rewrites are not eligible. The zero-delta automatic retry
retains its own retirement and admission path. A mechanical replay cannot omit
a contributing commit merely because its change already exists in B.

Before installation, a new linear target can supersede an untouched mechanical
attempt. The owner retains old attempt evidence and assigns a fresh generation;
an old confirmation cannot authorize it. Exposed conflicts, manual resolutions
and ambiguous edits stay available for a decision. Once installation has an
intent, the owner finishes that exact candidate and lease first. An installed,
unlaunched mechanical result can become the next source with its own custody
proof; earlier checkpoints, reports, and review inputs remain attributed to
their original generations. Reset of a later waiting conflict and abandonment
authority through a replaced generation use the same proof of a completed
install with no worker launch. Missing launch metadata alone is not that proof.
The owner advances one transaction per pass and
does not schedule a worker against a stale target.

Checkpoint publication uses an atomic Git push of the leased execution ref and
an exclusive `refs/devlegate/publication/<ticket>/<execution>` acknowledgement.
Normal publication and crash replay share one authority guard over the current
generation, valid durable start HEAD, retired workers on every launched handoff
generation, report identity, checkpoint result receipt and handoff-proved
upstream predecessor. An installed transfer that never launched a worker proves
its install instead. The pin is created only after those proofs and the fresh
remote observation succeed. A pending publication repeats the exact intent and
the durable marker acknowledgement intent, and the observed remote pair is
classified before replay. If the current generation already has a receipted
publication, recovery recognizes that
exact checkpoint from the receipt and proceeds to lifecycle without another push.
A lost local receipt can be recovered only from the independent records and both
remote refs, not from a matching branch SHA alone. The guard observes upstream
once at the effect boundary and does not add a second authority `ls-remote`
after the checkpoint receipt proof. The remote must support atomic pushes;
partial or contradictory evidence leaves the service blocked.

### Clean upgrade boundary

Stop the owner at a quiescent boundary. Settle any old in-place update-base
rewrite (including its follow-up revalidation), pending REWORK, or worker/lifecycle
recovery with the runtime that admitted it before upgrading. Do not delete
journals, repair native rebase state, or recreate bindings by hand. The new owner
does not migrate old transfer progress or publish a retained checkpoint without
its report, independent generation proof, and exact upstream predecessor.
Immutable reports, evidence pins, and settled resource
journals remain usable as historical evidence, including older REWORK predecessor
records and receipted rewrite, rollback, and rewrite-publication operations.
