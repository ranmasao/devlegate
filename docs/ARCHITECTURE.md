# Devlegate Architecture

This document describes the current architecture. It is a technical reference
for contributors and operators. The product overview is in
the [README](../README.md); development direction is in the
[roadmap](../ROADMAP.md).

## System Boundaries

Devlegate keeps product work, workflow records, and active ticket work in
separate places.

- The operator checkout contains the product branch and product code.
- The control branch and its Devlegate-owned worktree contain workflow tickets,
  workflow directories, and execution reports.
- Each selected ticket has a durable execution branch and a Devlegate-owned
  execution worktree for active worker changes.

Git is the source of truth for product history and control history. Control
history is never merged or copied into product history or an execution branch.
The control revision can bind and authorize an execution attempt, but it does
not become part of the product or execution history.

The execution branch is durable history for a ticket. Its worktree is the
disposable active workspace. A worktree may be recreated only when its branch
and workspace identity can be proven; a dirty, conflicting, detached, unsafe,
or unexpectedly occupied worktree is refused.

## Python Import Boundary

The installed `devlegate` console entry point loads Devlegate-owned code and
private bundled dependencies from the installed package tree. Bundled
NanoYAML therefore lives under `devlegate._vendor` rather than under the public
top-level `nanoyaml` name; a managed checkout cannot replace it merely by
containing a same-named package.

`python -m devlegate` retains the interpreter's normal module lookup behavior.
Python resolves the initial `devlegate` package before its code can establish
any policy, so a checkout-local `devlegate/` can shadow the installed package
for that invocation form. Devlegate's background launcher is different: a
trusted parent starts its child with Python safe-path mode (`-P`), so the
managed checkout cannot win merely because it is the child's working directory.
This does not sanitize an explicitly supplied `PYTHONPATH`, `sitecustomize`,
modified interpreters or installations, or an arbitrary same-UID compromise.
Use the installed console entry point when the managed checkout is not trusted
to own Python namespaces.

## Runtime Service

Devlegate has one service execution model. Foreground and once
differ only in hosting and lifetime policy. The service host owns the
project runtime lock, local Unix IPC endpoint, signal handling, readiness, and
orderly teardown. It invokes one `ServiceEngine` scheduler iteration boundary.

Hosted execution requires Linux. The boundary is required by
strong worker process identity and recovery, process-group lifecycle handling,
and Unix IPC peer-authentication assumptions. Unsupported platforms fail before
mutable service authority or scheduler operation begins. Low-level identity and
peer-authentication checks still fail closed independently; broader portability
is not promised here.

The hosting and lifetime policies are:

```text
systemd when usable = supervisor-owned + continuous
direct               = attached + continuous
once                 = attached + one scheduler iteration
```

Hosting ownership is a separate policy dimension:

```text
direct    = caller owns the attached service process
internal  = Devlegate owns detached process hosting and self-restart
external  = another supervisor owns process lifetime
```

The current forms map to these policies as follows:

| Form | Hosting | Attachment | Lifetime |
| --- | --- | --- | --- |
| `devlegate start` | systemd when usable, direct otherwise | attached or inherited | continuous |
| `devlegate foreground` | direct | attached | continuous |
| `devlegate once` | direct | attached | one iteration |
| systemd user service | external | inherited streams | continuous |

The external policy is implemented by the explicit systemd user-service backend.
`devlegate @ALIAS service install --supervisor systemd` writes an atomic,
project-specific unit under the XDG user-unit directory and reloads the user
manager. `start`, `stop`, `restart`, and `status` route through `systemctl --user`;
the backend never falls back to Devlegate's internal detached host. Removal
refuses units that do not contain the Devlegate identity marker, then stops,
disables, removes, and reloads the exact unit.

The generated unit uses `Type=notify`, `KillMode=mixed`,
`TimeoutStopSec=infinity`, and `Restart=no`. The external service host sends
`READY=1` through the inherited `NOTIFY_SOCKET`; a missing required socket fails
startup. systemd owns inherited service output and journal routing, while
Devlegate owns execution-log persistence. Hosting ownership is not a project
`.env` setting.

Per-user host policy is separate from software distribution. The explicit host
installation commands remain available for environments that need a recorded
detached policy, but `devlegate start` probes the current user manager and
chooses systemd or direct attachment automatically. Host integration does not
invoke a package manager, create a Python environment, or install a global unit.
Systemd provisions a project unit only when the automatic or explicit external
path can verify the exact project identity.
Bare `devlegate` displays help and does not start a service.

### Runtime and Distribution Contract

Python-based Devlegate distributions require a compatible Python 3.12 or newer;
a virtual environment is not a Devlegate runtime requirement. An installer may
choose an isolated Python environment, but that environment belongs to the
installer. `./dev` is a source-tree development interface, not an installed
product runtime interface. The standalone distribution bundles its own Python
runtime and needs no host Python or virtual environment.

Host installation remains separate from software or package installation.
Supervisors consume the centralized product launch identity rather than
assuming Python, module, or virtual-environment details. Concrete distribution
formats and their installation procedures are described in
[Distribution](DISTRIBUTION.md).

Project selection is resolved before runtime construction. `@ALIAS` is the
preferred local handle; `--env FILE` is the explicit path form; and an
unqualified command uses exactly `$PWD/.env`. All forms must identify a
registered project, and explicit env paths resolve their Git repository from
the env file's location rather than the caller's current directory. The
registry is versioned user configuration under the XDG configuration hierarchy.
There is at most one registered project per Git working-tree root, and its
project configuration is `<repository-root>/.env`. Directory
adoption resolves to that repository root; alternate env filenames and env
files below the root are rejected. Aliases do not enter runtime or systemd
identity. Explicit addressing is independent of caller CWD, while relative
`STATE_DIR` is resolved from the repository root. `init <alias>` must be run
from that root. Fleet-wide orchestration is not implemented.

`project remove @ALIAS` is the reversible project decommissioning boundary. It
resolves and retains the selected target, gracefully stops the owning runtime,
removes only a verified managed systemd registration, verifies runtime
authority is gone, and removes the alias last with a compare-and-remove check.
It preserves the repository, project configuration and workflow history,
project documents and settings, and all retained `STATE_DIR` evidence. A later
`project alias <name> /path/to/repository` restores addressing and the same
runtime identity because `state_key` is derived from the working-tree root.
`devlegate host uninstall` requires an empty registry and no residual
managed project units, then removes only the host policy record. It preserves
projects and runtime evidence; removal of the software artifact remains the
responsibility of its distribution mechanism.

The production runtime is one persistent service hosting one `ServiceEngine`.
`ServiceEngine` is the single mutable workflow engine: it makes workflow
decisions, runs workers, and performs service operations.

Multiple CLI processes may observe the service or submit supported operations.
Mutable operations are accepted and serialized by the service owner. The
service owns ticket movement, worker execution, checkpoint commits, publication,
reports, and accepted product integration.

Hosted repository access is restricted to the service owner thread. IPC handlers
do not inspect Git, SQLite, tickets, plans, or retry eligibility; they return
published immutable views and enqueue mutable commands. The owner thread
validates and dispatches commands at scheduler boundaries, while duplicate
request identities are resolved through durable receipts.

`devlegate start` probes the current user manager and starts the exact managed
project unit when systemd is usable; otherwise it runs direct and attached.
`devlegate foreground` runs direct and attached, and `devlegate once` runs one
complete scheduler iteration. All modes use the same authority and IPC
boundary.
`devlegate stop` requests orderly shutdown through the actual runtime owner.

### Recovery Domain Ownership

Recovery remains serialized by `ServiceEngine`, but its transaction decisions
are split behind owner-held capabilities:

| Domain | Module responsibility | Service-owned effects |
| --- | --- | --- |
| Classification | `recovery.py` classifies stage, interruption, and stranded-worker action | none |
| Workspace | `recovery_workspace.py` proves branch, path, registration, and report ownership | worktree repair and CAS/evidence writes |
| Workflow replay | `recovery_workflow.py` replays checkpoint, publication, lifecycle, and accepted integration stages | Git, WAL/state, report store, and control mutations |
| Lineage admission | `active_transfer.py` and `transfer_transaction.py` order product, ancestry, evidence, and workspace proofs | isolated transfer, lease/CAS publication, displaced-history refs, and final state |

The transaction phases are durable write-ahead boundaries: observe and prove,
record intent, perform one owner-held Git or report mutation, re-observe exact
identity, then commit the resolved state. A missing, dirty, occupied,
unobservable, divergent, or mismatched object fails closed. A clean checkpoint
can resume; a recoverable interruption can be retried only when continuation
intent permits it; changed product lineage requires explicit reconciliation;
an operator force-stop remains manual retry intent and is never converted into
automatic retry.

### Operational Logging

Operational output has an explicit service or execution scope. Service-scoped
records describe the control plane and remain in the main service stream.
Execution-scoped records are keyed by the durable `execution_id`; they contain
sanitized worker output and execution-local diagnostics without becoming
workflow evidence. The internally supervised layout is:

```text
STATE_DIR/logs/<state_key>/service.log
STATE_DIR/logs/<state_key>/executions/<execution-id>.log
```

The service host owns persistence of the service stream when internally hosted;
direct and external hosting inherit that stream from the caller or supervisor.
Devlegate owns execution-log persistence in all modes. Reports, checkpoints,
disposition, runtime state, and Git history remain authoritative if an
execution log is unavailable.
Foreground operation may show and persist worker output; internal and external
operation routes detailed worker output to the execution log instead of the
service stream.
When a worker sink is opened, the service stream records start and finish
handoff markers with the ticket ID, execution ID, and absolute execution-log
path. These records are operator navigation only; runtime state, execution
reports, checkpoints, dispositions, and Git history remain authoritative.

Retry and automatic-resume authorization are scheduler-iteration inputs or
local iteration state, not persistent service state.

### Recovery And Reconciliation Ownership

Recovery is a set of transaction boundaries inside the single service owner,
not a second scheduler or persistence service. `devlegate.recovery` and
`devlegate.reconciliation` provide read-only classification and lineage proofs.
`devlegate.recovery_transactions` sequences owner-held recovery mutations
through typed capabilities; it cannot acquire authority or schedule work by
itself. `ServiceEngine` remains the only component allowed to acquire the
runtime lock, write SQLite state, move tickets, launch workers, publish refs,
or record durable receipts.
`devlegate.recovery_workflow` owns checkpoint/publication WAL replay, lifecycle
report replay, and accepted-integration replay. It receives observations and
mutation capabilities from `ServiceEngine`; it owns no lock, Git repository,
worker, or persistent state.

| Boundary | Decision/proof owner | Side-effect owner |
| --- | --- | --- |
| Interrupted, stale, or stranded execution | `recovery` stage and interruption classifiers | `recovery_transactions` through owner capabilities |
| Pre-worker workspace binding and old-generation attribution | `recovery` binding contract and `recovery_workspace` topology/provenance proof | `recovery_workspace` through `ServiceEngine` workspace/Git capabilities |
| Checkpoint, publication, report, and lifecycle replay | persisted stage identifiers and `recovery_workflow` | `ServiceEngine` capabilities supplied to `recovery_workflow` |
| Accepted delivery replay | Native exact delivery subject, scalar effect progress and fresh control/product observations | `recovery_workflow` through the same `ServiceEngine` delivery advancement as normal execution |
| Same-base resume and product-base eligibility | `reconciliation` lineage proofs plus fresh Git observations | `ServiceEngine` with CAS/lease checks |
| Implementation transfer and displaced evidence | Exact A/H/B, source generation, and origin-specific authority | `TransferTransaction` and `ResourceBinding.install_transfer` |

Recovery transaction phases are `pre-checkpoint`, `checkpoint-publication`,
`lifecycle`, and `reconciliation`. A clean exact observation can resume; a
retryable failed or normalized interruption must be explicitly admitted; a
changed product/control generation requires reconciliation; missing, dirty,
occupied, malformed, or unobservable evidence fails closed. Operator stop and
service shutdown remain interruption mechanisms and do not become automatic
continuation intent.

The extracted transaction boundaries cover control-lineage adoption,
stranded-worker normalization, pre-worker workspace inspection/repair, and
checkpoint/lifecycle/accepted-integration replay.
They repeat admission or ownership observations, preserve displaced evidence
before a ref move, and refuse live, dirty, occupied, or uncertain ownership.
Active update-base and REWORK share the [owner-held transfer contract](implementation-transfer.md).
The owner prepares and proves an isolated candidate, retains the source
checkpoint, and hands off to a separately bound generation by local CAS and
leased upstream publication. Replay observes the same custody and publication
journals. Active update-base continues as RESUME on the installed base; reviewed
continuation uses the original feedback as REWORK. Same-base checkpoint replay
does not create a transfer.

### Git Command Authority

`git.py` constructs commands and distinguishes proven absence or false ancestry
from observation failure using exit status and structured output, not diagnostic
text. Mutation primitives return process outcomes to the transaction owner. A
failed push can have succeeded remotely: the owner must re-observe the exact ref
before retrying, with the admitted predecessor preserved in its lease. Evidence
pins use create-only or expected-old CAS and exact post-effect observations.
Fetch is a remote read that also writes local objects and tracking refs.

Runtime workflow commands use the owner-checked `_git_runtime` transport or an
explicit owner-held capability. The transport has no generic retry policy.
Reconciliation checks stop intent before fresh commands; admitted retirement can
finish required post-delete proof and create-only restoration. The standalone
`_remote_exists_for_status` local read is presentation only and grants no workflow
authority. Product fast-forward interruption recovery has its own exact-target
WAL proof; control synchronization does not inherit that retry policy.

### Cleanup Dependencies

Cleanup reads current worker, active execution, reconciliation, automatic retry,
and accepted-integration dependencies. Malformed records cannot prove that they
are unrelated and block retirement. Resolved reconciliation records can still
retain a dependency. The pure accepted-integration identity comparison in
`cleanup_dependency.py` grants no deletion authority. The engine repeats the
dependency gate and reloads ticket, report, ref, and integration evidence before
retirement; inventory and prior proof are not a cleanup lease.

## Runtime State

SQLite stores local operational runtime state. This state records active
bookkeeping such as execution progress and request handling; it is not the
product or workflow history.

By default the state is under `$XDG_STATE_HOME/devlegate`, or
`~/.local/state/devlegate` when `XDG_STATE_HOME` is unset. `STATE_DIR` can
override the location. State and Git observations are used together when the
service must establish whether a previous operation took effect.

The engine state-write lock covers replacement construction, validation, SQLite
commit, and in-memory reference replacement. Forced-stop eligibility and abort
markers use the same lock so a stale save cannot erase an admitted abort.
Internal lock order is operator -> lifecycle -> state -> SQLite, or receipt ->
state -> SQLite. Stop callbacks run outside the state lock. Reentrant saves are
refused. A store exception can follow a successful commit; subsequent saves and
forced signals are refused until restart reloads the durable row.

`runtime_state_validation.py` validates ordinary JSON-shaped state without I/O or
input mutation; load/save policy remains engine-owned. SQLite replacement is not
atomic with Git, worker processes, or remote effects. Shallow replacement does
not make nested state immutable, and a store revision alone is not authority to
repeat an external effect.

Alongside the singleton state row, the same owner database retains immutable
operational relations for the current implementation model. `report_publication`
is keyed by the admitted execution and records its one final control
publication: the exact lifecycle commit, committed report and artifact blob
identities, whether that publication was a review transition or report-only, the
reviewed specification blob when a review was published, and compact
result/checkpoint facts. `review_disposition` is keyed by the reviewed execution
and records an immutable ACCEPT or REWORK decision with its decision commit,
reviewed/current specification blobs, artifact coordinates, transition
identities and the smallest verified applicability state. Git remains the
canonical owner of report and review bytes; these rows hold coordinates, not a
second content store. They are written in the same SQLite transaction as the
corresponding state settlement where an own publication is confirmed, and are
validated atomically on replay. A fresh schema is required; incompatible
installed databases are refused rather than converted in place.

Before an ordinary lifecycle push, the actual local commit must have the observed
remote parent and pass the same exact-effect verifier used by lost-acknowledgement
replay: complete change set, intended report and separate artifact bytes, and the
unchanged TODO-to-REVIEW specification when applicable. Effective commit hooks
remain enabled; a nonexact effect refuses before push and retains pending evidence.
Settlement consumes that verified actual publication, not a later observed HEAD.
Readers use its known report blob directly. Newest-subject relational queries stop
at the newest actual publication, crossing a pending attempt only as necessary;
retry selection that needs older publications follows the admitted predecessor
links in one SQL query rather than per-execution queries.

Owner control synchronization and verified own-publication settlement acquire
external decisions for the exact retained live publication. Before a decision,
`review_observation` retains only the verified control boundary and current review
specification blob; it is not an implicit reviewer decision. After acquisition,
the decision's own `verified_through` bounds applicability. Unchanged input does
no historical acquisition or semantic rewrite. Forward observations validate the
linear unobserved interval, checking the full initial decision commit and each
relevant later transition, including report/artifact damage and restoration.
Legal deferral, backlog amendment and promotion preserve the original reviewed
specification. A failed interval never extends the previous verified boundary or
repairs itself through endpoint equality. Acquired progress uses the owner state
write lock and revision/CAS transaction without normalizing coordinator phase or
discarding pending effect evidence. Pending accepted integration names the exact
execution/immutable ACCEPT before effects; historical DONE acknowledgement is
bounded by that obligation's exact publication, even after later reopening.
Retained-cycle cleanup also takes its subject from the exact DONE publication
and retained publication/ACCEPT relations, rather than listing all reports again.
Only settled work without an execution admission uses the explicit historical
report resolver. Current ref, resource generation, product publication and
deletion proofs remain separate at their effect boundaries.

`review_provenance.py` owns decision shape, feedback attribution, annotation and
same-specification/current-specification ACCEPT binding, REWORK deferral,
amendment and promotion, and immutable-evidence protection. Acquisition before a
decision and advancement after it share one interval observation: parent topology
proves the exact linear boundary without a separate ancestry query, and one
path-limited history observation supplies relevant changes. Only pre-decision
commits require their full change set; later scheduling moves permit unrelated
edits. Already established parent and blob identities are reused. Equal blobs
need no content read to prove an annotation-only change.

Historical discovery retains its explicit contracts. REWORK inspection starts at
the original lifecycle, discovers feedback publication, requires a final TODO
placement, and records scheduling moves rather than backlog amendments in its
binding. It shares interval, atomic-decision, feedback and continuation rules with
live observation. Historical ACCEPT discovery in `execution_provenance.py`
selects and proves the lifecycle subject, then uses the shared ACCEPT binding
rule. Its same-spec historical contract does not acquire or validate optional
feedback as live decision acquisition does. Neither historical path supplies
missing live relations.

`execution_provenance.py` also reads retained report content and materializes
publication identities after the exact lifecycle-effect verifier has proved the
actual report/artifact bytes; settlement does not parse those bytes again.
Pending REWORK identity checks use the retained publication's checkpoint/control
facts without rereading the report. Prompt consumers still read feedback contents
and pending consumed input is independently compared with its bound artifact.
Local persisted review bindings accept only the canonical fields emitted by
`ReviewBinding.as_dict`; transfer origin digests cover the complete persisted
provenance without stripping fields. This local contract does not alter historical
committed report/review formats or their inspection rules.
`ServiceEngine` initiates observations, selects exact subjects, synchronizes the
owner, translates refusals, and commits progress under the existing lock/CAS. It
no longer parses decision commits or classifies provenance transitions. Current
accepted placement, execution refs, resource/worker ownership, and mutation-time
effect observations remain independent proofs.

Terminal service failures have a separate lifetime from workflow runtime state.
When a hosted service escapes its service boundary unexpectedly,
Devlegate records the latest small versioned diagnostic under the project state
directory. A successful READY clears that diagnostic; orderly shutdown does not
create one. Hard process loss, power loss, SIGKILL, and similar external events
may leave no service diagnostic and are not assigned a cause by absence.

## IPC And CLI Clients

The service exposes a project-specific local Unix IPC endpoint derived from the
runtime identity. `status` uses the service-owned view when the
service is active. When no service authority exists, it can take a
guarded read-only observation directly.

If service authority exists but IPC cannot safely be used, the client fails
closed rather than reading or writing around the service. `retry`, `drop`, and
the three explicit decisions (`reconcile resolve`, `reconcile authorize-product`,
and `reconcile control`) go through owner admission. Ordinary transfer and replay
run in the owner loop without an IPC mutation.

## External Control Writers

Managed agents should prefer deterministic ticket and control operations with an
expected-old-head or CAS-style publication when that interface is available.
Direct Git writers remain supported external actors, including humans, GitHub
or API clients, and third-party automation. They should use ordinary non-force
updates and treat a non-fast-forward rejection as a signal to re-observe the
published history. Force updates are strongly discouraged; an external rewrite
requires explicit operator-authorized control-history reconciliation afterward.

`devlegate reconcile control --from <local-head> --to <remote-head>` is not
ordinary synchronization. It adopts only the exact, freshly verified divergent
pair named by the operator, preserves the displaced local head under a local
evidence ref, and never chooses remote history automatically.

Mutable requests carry an identity and are acknowledged only when the service
admits that request. An unavailable endpoint during a mutable request is not
treated as proof that the operation did not happen.

## Ticket And Execution Lifecycle

Tickets move through:

```text
backlog -> todo -> review -> accepted -> done
```

Only `todo` tickets whose dependencies are in `done` are runnable. `review` and
`accepted` do not satisfy dependencies. Devlegate selects one runnable ticket
for a possible execution.

Status exposes scheduler eligibility rather than duplicating internal dependency
readiness:

- `eligible` means immediately admissible by the scheduler;
- `blocked` means a `todo` ticket that is neither current nor eligible and has
  exactly one effective tagged blocking reason.

For valid enumerable workflow state, the eligibility view is partitioned as
`todo = current union eligible union blocked`. These sets are pairwise
disjoint. Dependency readiness remains an internal DAG predicate used by the
scheduler; it is not serialized as a second status category.

Machine status serializes `tickets.eligible` and `tickets.blocked`. Each
blocked entry has one tagged `reason`: `dependencies` carries only immediate
unfinished dependency IDs and states, while scheduler-wide barriers carry the
single applicable barrier kind and ticket ID when one exists.

The worker starts in the ticket's execution worktree at the planned product
revision. A completed result is submitted to `review`. An incomplete, blocked,
or failed result remains in `todo` with its execution evidence. Reviewer
acceptance moves the ticket to `accepted`; Devlegate then integrates the
accepted product change and moves the ticket to `done`.

If the worker leaves its checkpoint exactly at the admitted product base, the
result is a zero-delta execution. Devlegate normally preserves that result and
does not retry it. One automatic exception is allowed when the canonical
product has advanced to a current generation that is a proven descendant of
the admitted base, the execution branch has no publication, and
the ticket is still executable. The original immutable report remains stored;
the execution workspace is retired; and a new execution ID is admitted at the
new product head. This path does not create reconciliation state.

The exception is fail-closed. No automatic retry occurs for no product drift,
divergent or rewritten product history, worker publication, identity or
workspace ambiguity, or a ticket that is no longer executable. Those cases use
the ordinary terminal or reconciliation lifecycle. Durable retry state records
the stale execution ID, original base, worker checkpoint, product generation,
and fresh execution ID so restart and replay cannot admit a duplicate.

Review and product integration are separate boundaries. Accepted integration
uses proven fast-forward ancestry only. Devlegate does not automatically rebase,
merge conflicting histories, resolve conflicts, or perform destructive
reconciliation.

Accepted-integration state preserves `control_head` as the immutable execution
admission identity. Before moving an accepted ticket to done, the service
persists a separately validated `control_predecessor`; the control transition
is then committed and published with a lease for that exact predecessor. A
restart re-observes the remote and replays only that exact transition. A newer
control descendant is eligible only when the accepted ticket and its execution
evidence are unchanged, dependency completion identities are unchanged, and the
ticket remains eligible; divergent history, ticket, evidence, or dependency
changes, and ambiguous publication remain blocked.

## Worker Boundary

Workers edit implementation files and return a result or claim. Devlegate owns:

- worker prompt construction and execution workspace preparation;
- checkpoint commits and execution-branch publication;
- workflow movement and structured execution reports;
- retry and recovery decisions;
- accepted integration into product history.

Worker output is untrusted. The supported result is one strictly validated
`devlegate_report` event. Missing, malformed, duplicate, or technically failed
output does not mark an execution complete. Worker process status is kept
separate from the worker's claim.

The generated report tool acknowledges only submission and local argument
validation. It cannot acknowledge authoritative Devlegate acceptance: the Python
event parser validates the completed event stream, including the one-claim rule.
If malformed arguments reach the adapter, it returns actionable local feedback
without normalizing the input or granting permission to resubmit. An invalid
event still fails egress even if followed by a valid claim. Both implementation
and abandonment analysis workers use this tool; their existing result validation
and immutable report retention remain independent of its response text. The
disposable `tests/test_report_tool.py` fixture executes the materialized adapter
and real JSONL/parser boundary with a schema-only SDK stand-in; it does not prove
a particular provider's or OpenCode version's argument processing.

Workers do not commit, push, merge, rebase, switch branches, move tickets,
write reports, or integrate into the product branch. Reviewers decide whether
work is accepted; Devlegate performs accepted product integration.

An explicit `devlegate drop <ticket-id>` retires one blocked execution record
when its exact execution ID, checkpoint, report, and absent worker ownership
are proven. Drop preserves the worker conclusion as observed and records a
separate `dropped` orchestration disposition. It pins the checkpoint under an
execution-specific evidence ref, retires the validated execution worktree and
per-ticket branch, and clears the active execution binding. It never deletes
or rewrites the current ticket, retargets a report to a later ticket generation,
or purges evidence. A later ticket with the same ID is therefore fresh work.

## Safety Rules

- The product checkout and control worktree must be clean before synchronization
  or scheduling.
- Configured control and workflow paths, ticket metadata, dependency references,
  duplicate IDs, and dependency cycles are validated before dispatch.
- Only standard ticket filenames are managed; editor artifacts and sentinels are
  not tickets.
- Worktrees are recreated only after branch and workspace identity is proven.
  Devlegate does not reset, force-remove, or steal an unsafe worktree.
- Product and control Git observations are kept separate. A selected execution
  retains its planned product revision and bound control revision.
- Ambiguous Git state, worker ownership, execution identity, or mutable delivery
  fails closed and leaves evidence for inspection.
- Drop does not kill workers, drop live or ambiguous executions, or advance
  handled control-generation markers for state it has not synchronized.

## Shutdown And Recovery

Pre-worker synchronization transactions may resume when their result is proven
from persisted state and Git observations.

A safely normalized `service_shutdown` or `process_loss` execution may resume in
its existing execution workspace with a fresh worker. An `operator_abort` and
ordinary execution failure require explicit retry where supported. Ambiguous
worker ownership, unknown later execution stages, and other unproven states do
not receive unconditional recovery.

The service records shutdown, process loss, and operator abort as different
runtime facts. Restart and retry logic must prove the prior result before
continuing; it must not invent a result or launch a duplicate worker.

Only an explicitly admitted `devlegate stop --force` persists a manual-retry
barrier scoped to the active execution. Restart, orderly service shutdown,
external systemd or WSL shutdown, and process loss are not equivalent to that
command. Automatic continuation still requires proofs of ownership, provenance,
generation, and workspace identity. Normal worker failure remains an explicit
retry case, not an automatic retry.

## Bootstrap Boundary

Project-side `.env`, `.devlegate/project.md`, templates, rendered role
artifacts, and existing documentation remain owned by the target project.
`devlegate init`, `render`, and `control init` prepare or validate those
boundaries, but project changes are adopted through the project's own
change-management process. See the [Project Setup guide](PROJECT_SETUP.md)
for setup and adoption details.
