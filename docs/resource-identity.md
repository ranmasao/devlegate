# Logical execution resource custody

The supported trust contract below remains applicable. Generation-specific
ownership/schema details are historical through schema 14; see the
[cycle workspace WIP inventory](cycle-workspace-work.md) for schema 15. The
replacement is incomplete and is not an integrable release slice yet.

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
Fresh schema 14 refuses older/provisional state
without conversion. Candidate source availability is distinct from workspace
custody: ordinary checkpoint publication creates no mutable remote work branch
and no acknowledgement ref. Resource authorization retains the configured remote
name and endpoint, but no remote workspace slot or predecessor head.

Immutable `resource_intent` authorizes an exact generation/ticket/execution and
resource address. `resource_admission` records actual execution admission; an
active transfer reservation is deliberately unadmitted. Neither relation alone
selects today's custodian. Fresh schema version 8 adds `resource_custody`, keyed
by that same generation, without copying its assignment or resource addresses.

| Fact | Authority / observation |
| --- | --- |
| `preparing` | Exclusive fresh claim, committed with authorization/admission under owner revision CAS before any resource effect. Frozen foreign preconditions cannot be adopted. |
| `pending` | Exact successor of a settled predecessor. It does not displace source custody. Only one pending successor may target the slot. |
| `current` | Exclusive live custodian; initial `installed_head` is an observed materialization effect, retained after supersession for historical consumers. Current expected HEAD also consumes independent checkpoint receipts. |
| `retiring` | Exact current custodian with an independently authorized retirement obligation still pending. No new worker/checkpoint/publication operation is admitted. |
| `released` | Historical effect facts only. No live mutation, launch, retirement or reuse authority. |
| `workspace_installation` | Actual installation effect, keyed by its exact transfer intent: candidate committed before source effects, then independently observed source removal. Needed to distinguish same-head source versus target materialization and restart cuts. Not execution admission or a workspace owner. |
| `execution_worker_admission` | Immutable admission to the worker-operation WAL, keyed by the exact admitted execution, committed before the first worker intent/effect. Lost journal files cannot be interpreted as proof that no worker was ever admitted. Exact process identity, outcome and retirement still require their independent receipts. |

Worker admission and installation effects are separate native relations, not
columns of `resource_custody`. Worker admission requires the open cycle's exact
latest execution and its live workspace permission, including on replay. A
retained admission remains historical evidence after supersession or closure.
Installation candidate identity is immutable, source removal is monotonic, and
installation effects may advance only while that actual operation is pending.
Custody settlement requires the exact candidate and observed source removal.

The cycle-owned custody replacement is still transitional: generation-specific
`resource_intent`, `resource_admission` and `resource_custody` and ordinary
predecessor settlement remain active. Separating execution/operation facts does
not establish one workspace custody subject per cycle.

SQL constraints/triggers enforce generation relationships, overlapping path/ref
slot exclusivity, monotonic materialization effects and permitted transitions.
Exact generation lookups use primary keys; ticket and path/ref lookups are
indexed. The custody switch releases the exact predecessor and makes its pending
successor current in one SQLite transaction. Owner revision CAS is checked; Git
effects are not claimed to be atomic with SQLite. Superseding an untouched active
reservation retires only that exact pending subject with replacement admission.

Fresh preparation uses a conditional direct-ref create followed by native
worktree materialization. A ref-only interrupted claim may continue only with no
path/registration and the exact admitted base. A fully materialized checkout can
settle from two-way registration, correct common directory/branch/HEAD, live lock,
cleanliness and submodule observations. An ambiguous unregistered path or partial
checkout is preserved without resetting files or launching a worker.

Retry proves predecessor worker retirement and its surviving native workspace,
expected HEAD before the transactional switch. Staged,
unstaged, untracked and ignored content stays in the same workspace. No marker
rewrite, hardlink or workspace snapshot establishes identity. An interrupted
switch is classified by reading the exact subjects.

Transfer retains candidate validation, exact pins, source cleanliness, worker
retirement, conflict confirmation and conditional local-ref policies.
Installation intent, source removal, target materialization, exclusive switch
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

Generation directories retain worker launch/process/containment, retirement and
stall receipts; checkpoint attempts/results; and generation-
specific pin intent/publication receipts. These are independent effect journals,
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
