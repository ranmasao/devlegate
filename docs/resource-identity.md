# Logical execution resource custody

See the [cycle workspace inventory](cycle-workspace-work.md) for schema 16's
relational authority, operation-scoped installation protocol and cost evidence.

## Supported operation

There is one mutation owner per project and no overlapping workers. Managed
ticket refs and administrative workspaces are reserved for owner operations or
explicitly authorized operator procedures. Independent administrative
create/replace/delete/reassign, malicious host owners and mixed-time component
restores are outside this contract. Detected conflicting topology or unavailable
observations still refuse. Product checkout/index/branch independence and
permitted execution-workspace edits remain supported.
This reservation includes ordinary remote branches under
`devlegate/candidate/<ticket>/<creating-execution>`; their identities are never
reassigned, including after authorized deletion.

A coherent stopped copy can change device, inode and hardlink topology and need
not preserve reflogs. It must preserve SQLite/WAL, actual WIP, Git objects/refs,
registrations and independent process/operation evidence coherently. Configured
absolute paths and the path-derived project key still apply: whole-instance path
relocation is a separate obligation.

## Authority and effect boundaries

See [candidate publication](candidate-publication-work.md) for the immutable
candidate authority, connected production paths and independent retained consumers.
Fresh schema 16 refuses older/provisional state
without conversion. Candidate source availability is distinct from workspace
custody: ordinary checkpoint publication creates no mutable remote work branch
and no acknowledgement ref. Resource authorization retains the configured remote
name and endpoint, but no remote workspace slot or predecessor head.

Immutable `resource_intent` authorizes one cycle's unique workspace address.
Its `generation` token names that workspace throughout the cycle, rather than
successive execution owners. `resource_custody` records its actual materialization
and disposal. Existing cycle/execution relations authorize the exact latest
execution; ordinary admission writes no new resource subject or topology snapshot.

| Fact | Authority / observation |
| --- | --- |
| `preparing` | Exclusive fresh claim, committed with authorization/admission under owner revision CAS before any resource effect. Frozen foreign preconditions cannot be adopted. |
| `current` | Exclusive live cycle custodian; initial `installed_head` is an observed materialization effect. Current expected HEAD consumes execution-scoped checkpoint and installation facts. |
| `retiring` | Exact current custodian with an independently authorized retirement obligation still pending. No new worker/checkpoint/publication operation is admitted. |
| `released` | Historical effect facts only. No live mutation, launch, retirement or reuse authority. |
| `workspace_installation` | Actual installation effect, keyed by its exact transfer intent: candidate committed before source effects, then independently observed source removal. Needed to distinguish same-head source versus target materialization and restart cuts. Not execution admission or a workspace owner. |
| `worker_attempt`, `worker_attempt_stall` | Native exact execution/launch admission, immutable START/root/process identity, known outcome and attributed watchdog decision. Schema 20 replaces both `execution_worker_admission` and the worker JSON family. Queries preserve attempt ordering and historical access; current OS liveness/absence remains an independent observation. See [native worker attempts](worker-attempt-native-work.md). |

Worker admission and installation effects are separate native relations, not
columns of `resource_custody`. Worker admission requires the open cycle's exact
latest execution and its live workspace permission. Unknown attempts are never replayed. A
retained admission remains historical evidence after supersession or closure.
Installation candidate identity is immutable, source removal is monotonic, and
installation effects may advance only while that actual operation is pending.
Installation settlement requires the exact candidate and observed source removal.
It does not release or replace cycle custody. Reviewed continuation may admit
before installation; active reconciliation may reserve and settle before admission.
Neither sequence permits launch until the latest installation is settled and linked.

SQL constraints/triggers enforce cycle relationships, nonreused path/ref slot
exclusivity, monotonic materialization effects and permitted transitions. Exact
workspace lookups use primary keys; ticket and path/ref lookups are indexed.
Owner revision CAS is checked; Git effects are not claimed to be atomic with SQLite.
Superseding an installation revokes only that operation's mutation permission.

Fresh preparation uses a conditional direct-ref create followed by native
worktree materialization. A ref-only interrupted claim may continue only with no
path/registration and the exact admitted base. A fully materialized checkout can
settle from two-way registration, correct common directory/branch/HEAD, live lock,
cleanliness and submodule observations. An ambiguous unregistered path or partial
checkout is preserved without resetting files or launching a worker.

Retry proves prior worker retirement and its surviving native workspace and
expected HEAD. Staged,
unstaged, untracked and ignored content stays in the same workspace. No marker
rewrite, hardlink or workspace snapshot establishes identity. There is no ordinary
custody switch, release/reacquire transaction or new materialization.

Transfer retains candidate validation, exact pins, source cleanliness, worker
retirement, conflict confirmation and conditional local-ref policies.
Installation intent, source removal, target materialization, settlement
and actual execution admission remain distinct cuts. Installation no longer
publishes a remote workspace predecessor. Historical
unlaunched-install proof reads the retained installed head and released candidate
claim plus the exact execution's retained worker admission; it never consults today's
mutable branch as historical evidence.

Release requires current custody and the operation's independent report,
terminal/discard disposition and worker-retirement proofs. Worktree occupancy,
dirty-discard safety, expected-old local ref deletion, exact remote leases and
independent candidate availability/retirement remain distinct requirements. Partial retirement
retains custody. Reset, DROP and abandonment couple final relation release with
their local SQLite settlement. A historical closed cycle or report cannot delete
a successor's reused resources, even at the same SHA.
An admitted cleanup cohort that lost its acknowledgement after release may only
observe all resources still absent and no live subject or conflicting registration.
It cannot reacquire custody, repeat deletion or touch a later occupant. Abandonment
selects live subjects through the custody index; historical reports only bind the
exact current subject's immutable publication. Resource absence cannot settle an
outstanding logical claim by itself.

RESET, DROP and abandonment no longer delete remote workspace refs. Candidate
retirement instead requires exact native cycle discard/delivery settlement and
operation authorization, followed by expected-H deletion and observed absence.
An observed remote workspace ref in abandonment is foreign evidence requiring
operator disposition. Foreign remote workspace observations are screening only;
cleanup resource output describes the owned local worktree and ref, never a
remote workspace publication slot.

A closed discarded cycle can still share a candidate with another consumer.
RESET/DROP/abandonment can settle their own disposition while retaining that
source. Idle candidate replay filters unsettled attributed cycles before its
bounded selection and checks operation dependencies before remote IO. Once those
consumers finish, replay uses the retained exact discard authority. Confirmed
absence is not repeatedly probed as idle cleanup work.
Abandonment cleanup records a deliberately retained candidate as `retained`, not
`absent` or a failed deletion. Operation-held sources also retain their local
worktree/ref and technical pins. Terminal disposition remains settled. Once native
replay settles the last candidate, the owner refreshes that cleanup observation
without releasing already-released custody a second time.
DONE uses the same native consumer eligibility before remote IO. Local cleanup can
finish with a `retained` candidate observation and no outstanding Git action for
that pass. It does not describe the candidate as absent or a failed deletion.

## Retained evidence and limitations

Workspace-token directories contain separate execution-keyed journals retaining
worker launch/process/containment, retirement and stall receipts; checkpoint
attempts/results; and necessary pin intent/publication receipts. These are
independent effect journals,
not a second current pointer. Candidate create/retirement progress lives in native
relations, not resource journal files. Missing/partial operation receipts still refuse
or enter the operation's observe-first recovery. Directory existence grants no
authority. Historical report/review/prompt reads do not require live custody.
Read-only inspection never writes or repairs subjects. Source export selects
indexed live custody or its separate report-only object route where available.

There are no live creation receipts, directory reservations, generation markers,
hardlink witnesses or durable reflog anchors in ResourceBinding. Native metadata,
safe paths, live locks and transient same-operation descriptor checks retain
their independent safety roles. Atomic hardlink publication of a completed
effect file is a local publication algorithm, not cross-filesystem custody.

An exact upstream observation establishes the expected effect under the reserved
namespace contract. Git cannot prove same-name/same-SHA recreation impossible;
this is not absolute historical continuity or arbitrary tamper detection.
Unknown upstream is not absence. Multiple/different configured fetch/push
endpoints still refuse.

See [the substitution inventory](logical-custody-work.md) for the historical BASE
inventory, measurements and retained operation-journal boundaries. This is not
deployment or migration guidance. Older schema versions refuse; there is no importer,
compatibility decoder or authority synthesized from old physical files.
