# Execution resource identity

## Observable trust boundary

Admission intent, resource identity, and permission to mutate are separate
claims. SQLite records the serialized service owner's intent. It is not proof
that a checkout or ref belongs to that execution. A read-only proof is not an
authorization, and must be repeated at each use boundary.

Local evidence assumes a trusted service account and filesystem: other actors
must not deliberately transplant owner markers or rewrite the evidence store.
It detects ordinary deletion, replacement, recreation and wrong-generation
reuse, including recreation at the same path, branch and SHA. It is not a
cryptographic attestation against another process with the service account's
filesystem permissions. The existing exclusive service-owner lock is required
for every write; evidence does not grant a second owner that lock.
Raw, adversarial filesystem edits that preserve/transplant witnesses are outside
this boundary. This is not a claim of uninterrupted identity against such an
actor. Local ref observations rely on Git's reflog lifecycle: deleting and
recreating a branch through Git replaces its log and loses the pinned witness.

Each resource plan gets a random, never-reissued generation token. The immutable
`resource_intent` relation in the existing project SQLite database authorizes it;
its reserved execution identity is unique. `resource_admission` links the exact
actual execution when admitted. Ordinary authorization and execution/cycle
admission commit together under the owner's revision CAS. ActiveTransfer reserves
its target with pending owner state, without admitting an execution or advancing
the cycle; installation completion links that same reservation at the existing
admission boundary. Original control/spec/base come from the execution admission,
or explicit reserved assignment preconditions until that admission exists.
Effective base and the explicit resource predecessor remain distinct facts.
The coordinator retains only `execution_resource_generation`; active transfer
progress retains `active_generation`. Exact execution and generation reads are
indexed; ticket queries use bounded indexed pages. No directory inventory, marker,
receipt or report can manufacture authorization. Missing/conflicting subjects
refuse, including historical optional prompt proof when its authority is unavailable.
Independent receipt files and hard-link witnesses pin the
checkout Git file and Git administrative files. Missing receipts after an
external effect are ambiguous, even when the resulting SHA is expected.
They must block rather than adopt or recreate resources.
Evidence and Git administrative files must share a hard-link-capable filesystem.
Admission rejects unsupported cross-filesystem layouts before resource creation.
One identical configured fetch/push endpoint is required; endpoint substitution
or multiple/different push destinations is not silently treated as the same
observed upstream resource.

Plain Git remote observation cannot distinguish deleting and recreating a ref
with the same name and SHA. This implementation does not impose a remote
non-reuse policy. Upstream continuity is therefore always **unproven**. Exact
`ls-remote` observations can establish a current value or absence only. Remote
drift is a conflict, unavailable observation is unproven. Neither a matching
value nor an owner publication receipt upgrades remote continuity to proved.
Future reset previews must retain that limitation.

## Ordering and recovery

SQLite uses WAL and synchronous FULL. Commit resource authorization with the owner
transition before any resource effect. There is no generation `intent.json`,
publication fsync, copied runtime intent or interrupted-copy replay boundary.
Generation directories store independent effect receipts and witnesses only;
their existence grants no authority. The Git administrative generation marker
contains only the exact generation token; its hard-link continuity remains
required. Create resources only from the committed preconditions.
Reserve an empty checkout directory exclusively and keep its directory file
descriptor open through creation and receipt. This prevents directory inode
reuse in the effect/receipt gap. Record its identity before Git worktree creation.
Create the local ref with a create-only CAS, a generation-specific reflog
message, and a pinned log witness. Git worktree add must succeed; an add error
is never converted into adoption of a matching registration. Compare the live
directory with the held identity before recording the creation receipt.
After creation, fsync witnesses and the exclusive receipt before recording
prepared state or launching a worker. A retry with no effects may proceed;
existing effects without exact independent receipts block. A lost marker or
receipt is never regenerated from SQLite or from matching Git history.
After a commit interrupted before first effect, replay uses the same indexed
authorization. Fresh creation still requires absent resources; retry requires
the exact committed predecessor, matching registration/HEAD, filesystem witnesses
and upstream publication receipts. The owner separately proves prior worker
retirement or observes the independently receipted process identity as absent.
A partial effect directory, unrelated existing ref even at the expected SHA, or
unreceipted creation reservation blocks replay. Read paths never repair evidence.

Worker, checkpoint and publication attempts have independent, exclusive intent
and receipt files. Missing/partial receipts, an attempted operation with unknown
outcome, or a changed local ref block replay. The existing authorized
reconciliation rewrite/rollback and reviewed predecessor publication boundaries
also retain separate receipts. No generic historical continuation is inferred.
An explicit retry can receive a new token only by proving its exact independently
recorded predecessor and recording an explicit handoff. New unrelated admissions
cannot inherit a prior generation, even at the same ticket path and SHA.
Operations have immutable generation, operation and monotonic sequence identities.
The first stage uses `<operation>-intent.json`; later stages use
`<operation>.<sequence>-intent.json`, with corresponding exclusive receipts.
Completed stages are read in sequence order, including interleaved rewrites and
rollbacks. A second attempt requires every prior stage to have a valid receipt;
it cannot overwrite, reuse or skip an uncertain stage. Native rebase conflicts
record the observed return code, original branch ref and rebase administrative
headers. Continue/abort requires that exact receipted stage and the pinned local
identity. Failure between the Git effect and that receipt blocks even abort.

Worker handoff records process identity before the runtime worker-running state.
A separate immutable retirement observation names that exact handoff stage and
is fsynced before post-worker state. A launch receipt alone is not proof that the
worker group retired; missing retirement evidence blocks post-worker recovery.
A supervisor's explicit admission-closed result records that no process was
launched and returns the same admission to agent-pending. A later launch uses a
new operation stage. Proven process loss or ordinary retired worker groups retain
dirty progress for an explicitly admitted retry; a new generation gets its own
marker and creation receipt rather than inheriting its predecessor's identity.
Reviewed zero-delta executions whose resources were ordinarily retired have no
resources to hand off. Rework creates new reserved resources with a fresh token,
even if the base, ticket branch and checkout path are identical.

### Reviewed origin versus retry preparation

`rework_provenance` preserves the reviewed execution, reviewed checkpoint and
curator feedback. These describe the review origin across every subsequent
worker attempt. Transfer progress belongs to the initial transfer generation in
`transfer_progress` and is consumed before worker launch. Review provenance
never establishes that a newly admitted resource generation has been prepared.

Preparation selects the operation from the current independent admission:

- With `predecessor_execution` and `predecessor_generation`, use
  `ResourceBinding.prepare_handoff()` for that exact most recent resource owner.
  Do not retire the reviewed worktree again, reset to its checkpoint, or repeat
  reviewed predecessor/evidence publication. Dirty tracked and untracked WIP
  stays in the same worktree with unchanged committed history.
- With a transfer origin, use the strict reviewed rework
  preparation protocol. The reviewed execution is not an implicit retry owner.
  Its clean checkpoint, review binding and remote evidence remain required.

The independent generation journal, not the inherited review origin, determines
whether a retry is pending, prepared, or uncertain:

| Interruption boundary | Restart behavior |
| --- | --- |
| SQLite admission, before first effect | Replay the same execution/token only against absent resources or the exact committed and physically proved predecessor, with observed upstream and worker absence. |
| `handoff-intent.json`, before creation receipt | Effect is uncertain. Block, retain WIP and evidence, and require operator investigation. A matching HEAD or marker does not complete the receipt. |
| Creation receipt, before launch | Validate the settled generation and handoff evidence; reuse the same execution/token without repeating publication. |
| Worker launch | Use the existing independent launch receipt and process-lifetime recovery boundary. A live/indeterminate worker blocks another launch. Proven process loss may authorize a new retry execution/token; preparation interruption alone may not. |

A boot-ID mismatch is an observed process-absence fact. It does not create a
normal supervisor retirement receipt. In particular, `worker_identity=None` in
the new pending execution is not evidence about the old worker. Every retry
preparation rechecks the predecessor's independent retirement receipt or its
independently recorded process identity through the existing supervisor observer.

Operator diagnostics `interrupted retry handoff has no receipt` and
`creation effect is uncertain: receipt missing` mean **stop and preserve the
worktree and bindings**. Inspect the exact execution/token,
predecessor relationship, independent intent/receipt files, process identity,
filesystem witnesses, local HEAD and freshly observed upstream. Do not delete a
dirty worktree, invent retirement/creation receipts, or admit another generation
to bypass uncertainty. The incident's untouched pending intent requires no
SQLite correction: the corrected owner replays that existing admission through
the handoff path. A partial evidence directory or unreceipted handoff effect is
a different condition and is not repaired by this routing correction.

An untouched subject in the current relational schema needs no state correction.
This is not a migration route for an older database or copied runtime intent:
incompatible schema/state refuses. Settle old obligations with their admitting
runtime before a separate quiescent operator conversion. Already integrated or
archived resources and their evidence must be preserved.

Checkpoint and publication retain the same generation. They require fresh
identity observations in addition to the existing exact-HEAD, cleanliness,
submodule, lease and provenance checks. There is no unbound live fallback:
normal and recovered effects must first bind the durable state, pending report
token, indexed authorization, worker retirement, and current generation journal to
one admitted authority. Every launched generation on the handoff path, including
historical generations, must prove its own worker retirement; an installed
transfer that never launched a worker proves its completed install instead. A
publication already receipted by the current generation can be replayed from
that receipt without re-pushing. The report check compares
execution identity, ticket, base/control heads, branch, path and generation to
the committed subject; a recovered report may change only its checkpoint
field. Recovery validates the durable start HEAD before replaying a pending
publication. The checkpoint guard
requires a settled checkpoint-family receipt whose `after` matches the reported
head and whose `before` matches the durable start HEAD; a missing, malformed or
contradictory start HEAD refuses before any effect. The
publication guard requires the predecessor proved through the generation handoff
chain, not inferred from a matching SHA; a pending publication must also repeat
its exact intent and the durable marker acknowledgement intent. The observed
remote pair must be exactly `(predecessor, absent acknowledgement)` before the
effect or `(reported head, reported head)` after a lost local receipt; any other
combination is contradictory and refuses before pin creation. Missing or
mismatched evidence refuses before any fetch, push, worker replay, or report
fabrication. The removed alternatives are unbound live workspace adoption,
checkpoint-by-SHA inference, pending-lease-only authority, stale report reuse,
and a publication proof fallback that derived authority from a receipt after the
effect boundary. Accepted integration and automatic cleanup retain their existing
authority and policy. Evidence files are retained after cleanup; they do not
authorize rebuilding a retired generation.
New immutable execution reports carry the generation token, so accepted
integration and cleanup can revalidate the original local resource generation.
Existing report bytes and their acceptance/review provenance are not rewritten.

`ServiceEngine.execution_resource_proof()` returns a detached `ResourceProof`
with ticket/execution/token, lexical checkout path, Git common directory, exact
ref names, local proof state, upstream observation and actionable reason. It
does not acquire mutation authority, write SQLite, fetch, create refs or refresh
the Git index. Successful local evidence still yields overall `unproven` because
upstream continuity is unknown. Use `local_state` and `upstream_exact` separately
for the existing non-destructive admission policy; neither grants reset or
deletion authority. A future destructive apply must obtain its own authority
and repeat every applicable observation.
Read-only status observations disable optional index writes, filesystem-monitor
hooks and the untracked cache. Clean/process filters can execute arbitrary
conversion programs during status. The read-only API checks effective `filter`
attributes on every indexed path against configured drivers, including inherited
configuration and includes, before status. Unused configured drivers are safe;
an active driver, unavailable/malformed observation, or observed configuration
drift leaves cleanliness unproven. Every initialized nested submodule passes its
own preflight, with parent status ignoring submodules. No filter is invoked to
establish applicability, and no conversion configuration is disabled to obtain
a clean result. The earlier blanket configuration guard falsely rejected
pristine GitHub CI worktrees with inherited unused filter configuration; see
[workspace inspection](clean-preview.md) for the corrected semantics. Ordinary owner
operations retain their existing trusted Git capability and configuration.

No historical binding is synthesized. An operator must investigate uncertain
resources without deleting preserved evidence. Existing RESET, DROP, abandonment
and cleanup require their own exact dispositions and independent retirement/effect
proofs. A logical resource row adds no deletion authority or generic repair path.

# Operator preview

See [workspace inspection](clean-preview.md) for the independent compact local
observation and refusal semantics. It has no confirmation digest or authority
contract; mutation proofs remain private to their actual admission/effect paths.
