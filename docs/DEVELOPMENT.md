# Development

This guide covers work from a Devlegate source checkout. `./dev` is a
source-tree development helper, not part of the installed product interface.
It is not installed by a Debian package, Arch package, standalone binary
archive, or Python wheel. A full source checkout or source archive naturally
contains it.

## Setup

Python 3.12+ and the relevant development tools can be supplied by your system
packages. Ordinary `./dev` commands then work directly from the checkout without
installing Devlegate. Alternatively, opt into a local development environment:

```sh
./dev setup
```

In a Git source checkout, setup first initializes and recursively synchronizes
submodules (including NanoYAML) to the exact commits recorded by the currently
checked-out superproject. This works in linked and detached worktrees. It does
not follow submodule branch tips. After a manual pull, fast-forward, or checkout
of the superproject, run `./dev sync` to repair clean stale submodule checkouts
without creating an environment or installing packages. Setup performs the same
synchronization first.

Setup refuses local modifications, untracked content, ignored files that would
be overwritten, and divergent/unpublished submodule commits. Save or move local
files and preserve local commits on a branch, then manually check out the pinned
commit before retrying. Setup never force-resets submodules. Staged gitlink or
local `.gitmodules` changes must also be resolved first. If a pinned commit
cannot be fetched, restore repository access and rerun setup. A synchronization
failure stops setup before environment creation or installation.

After successful synchronization, setup creates and owns the repository-local
`.venv`, then installs Devlegate and its development tools into it. Repeated
setup is safe; already-correct submodules need no fetch. This synchronization is
source-checkout tooling only; installed Devlegate does not perform it.
Full-source archives use their already-materialized vendored sources without Git
or fetching.
Set `PYTHON_BIN` to choose the Python executable used for source preparation and
to create the environment (an existing `.venv` is reused):

```sh
PYTHON_BIN=python3.12 ./dev setup
```

For ordinary commands, an explicit `PYTHON_BIN` takes precedence over `.venv`;
otherwise `.venv/bin/python` is used when `.venv` exists, then `python3`.
An unusable selection is an error, not a fallback. Install missing tools with
your system package manager or run `./dev setup`; select the interpreter holding
those tools with `PYTHON_BIN` if needed. Commands check only their own tools.

## Commands

```sh
./dev test [args...]
```

Runs pytest. Extra arguments are passed directly to pytest, allowing focused node
IDs or semantic test files; without arguments it runs the full suite.

```sh
./dev test-parallel
```

Runs pytest with four work-stealing workers.

```sh
./dev lint [args...]
```

Runs Ruff over `src`, `tests`, and `tools`. Extra arguments are passed to Ruff.

```sh
./dev check
```

Runs the serial test suite and lint checks, returning a failure if either fails.

For worker iterations, select focused tests by behavioral domain and proof
boundary, including stronger tests for process, IPC, durable state, or recovery
changes. Before a worker claims completion, its final focused tests, `./dev lint`,
and a cumulative whitespace/conflict-marker check must pass. Prefer Change
Explorer `check(BASE, WORKTREE)` when available. `check(HEAD, WORKTREE)` is useful
during editing but does not replace the final cumulative comparison. Follow all
necessary continuation pages: only a complete clean result establishes no
findings; partial or unavailable output is not clean. Resolve findings required
by project conventions and repeat affected validation after relevant edits.

If the tool or cumulative comparison is unavailable, use a permitted equivalent
against the accessible admitted base covering the actual cumulative assignment
changes, including retained task changes, staged and unstaged edits, and eligible
new files at their final editable contents. For example, check a complete diff
against that base and separately check eligible new-file contents omitted by
Git's tracked diff. A narrower `git diff --check` alone is not equivalent. Do not
access private Git history to build a fallback. Report unavailable or incomplete
required validation honestly, including coverage limitations and actual results.
See [Change Explorer](change-explorer.md) for comparison and pagination semantics.

Avoid repeating an unchanged full local suite just to reproduce CI. Local tests
and live checks are a cheap defect filter, not immutable QA evidence. The
project-owned [Reviewer guidance](../.devlegate/reviewer.md) defines the separate
hosted acceptance gate on the exact published checkpoint.

### Optional source navigation

The independent [local worker telemetry store](worker-telemetry.md) documents
collection semantics, loss, retention and bounded read-only methods.

For bounded outlines, symbol search and exact source spans, see the
[source-query experiment](source-query-experiment.md). It is an opt-in source-tree
CLI with explicit partial/unsupported results; ordinary read/grep/glob remain
available. Its offline measurements and installed LSP capability probe are
independent of runtime checks and the reproducible type baseline.

### Lifecycle outcomes and quiescent upgrade

Authority presence is a point-in-time observation, not mutation admission or a
guarded stopped read. Presence probes briefly acquire a shared flock on the
existing runtime lock. Exclusive admission gives shared-only contention a bounded
250 ms settling window (10 ms polling); a competing exclusive owner refuses
without waiting. Every admitted mutation still requires the exclusive flock.
A stopped direct read retains `RuntimeLocator.absence_guard` for its entire
observation, excluding mutation throughout, even if admission is retried.
Systemd readiness polls IPC before probing authority, avoiding shared probes while
the endpoint is starting, and still requires both ready IPC and authority.
Stop, restart, decommissioning and native-install retain their independent exact
receipt, process and manager proofs; absence or uncertain observation alone grants
no effect permission. No `/proc/locks` observation substitutes for these guards.

`stop` and `restart` acknowledgements belong to the live IPC instance. While
the owner drains, another request for the same action receives the original
canonical request ID; the opposing action is refused. `stop requested` means
admission only. A force acknowledgement with `force=true` means the runtime
committed the applicable execution interruption and manual-stop retry hold
before giving the worker supervisor permission. A failure or ambiguous write
grants no such permission. A force received after worker retirement does not
reclassify a checkpoint or publication already in progress.

The host writes exact lifecycle evidence under `STATE_DIR/lifecycle`, keyed by
the state key and a digest of the IPC instance and canonical request ID. The
existing state-key-only file is the latest-outcome view used by native-install
inventory. IPC acknowledgements and SIGTERM do not publish `accepted` files.
`completed` for stop records proved worker retirement: the exact native attempt's
settled supervisor observation, an exact identity and containment observation of
absence, or native admission facts showing no launch was admitted. The client separately
requires release of the owner lock and, for a managed unit, manager inactivity
with no main process or job. `failed` is a refusal, even if the endpoint and
lock disappear. Missing or indeterminate proof is not success. Internal restart
retains the authority descriptor through exec and pairs the old handoff with the
replacement's readiness. A managed restart submits a bounded nonblocking job
from the proved retiring owner, then the CLI checks the old `retired` outcome
and a different ready instance matching the manager's new main process.
Neither a manager job nor an empty Python worker registry is a retirement proof.
The manager's `lifecycle_state` observation includes `LoadState` and
`FragmentPath`; a live unit is verified only by a loaded exact installed
fragment or, for disposable transient managers, the exact runtime transient
fragment bound to the observed main process. A missing, unloaded, inactive or
foreign fragment is not a live-owner proof and admits no manager action.
A managed restart without service IPC is allowed only when the exact registered
unit is quiescent (`LoadState=loaded`, `MainPID=0`, no job, matching installed
`FragmentPath`), no authority or socket remains, and the replacement becomes
ready as that unit's new main process. That branch starts an inactive service;
it is not a receipt that a previous execution retired. A live owner without IPC,
a busy or deactivating owner, a foreign unit, or an active socket is refused
without signalling the manager. An idle registered unit with a live IPC owner
is not a managed owner: the direct/internal contract handles that lifecycle,
and an uncertain manager observation refuses before admission. A managed
lifecycle first binds its recipient to the exact `ping` instance and main
process; the mutable `stop`/`restart` payload repeats that identity, and the
service refuses a changed recipient at IPC admission before invoking the
lifecycle callback. Direct/internal lifecycle payloads keep their existing
form; no unguarded fallback converts a managed identity mismatch into force
permission or a manager job. A stale manager observation after submission
cannot authorize a signal. Worker identity
used for retirement is bound to the current generation's native attempt and launch
containment; a mismatched identity is refused.

Stranded active execution normalization has one rule: only a current generation
with an exact native worker attempt, a proven absent worker for
`worker-running`, or a recorded retirement for `post-worker` may be normalized.
Stage-less and `pre-checkpoint` rows are never adapted or migrated into retry
authority; missing `worker_identity` markers are never backfilled, and retry
candidates remain failed executions only. Conflicting execution or product
generations and unproven worker ownership block before state, Git or worker
effects.

See [cycle workspace custody](cycle-workspace-work.md) for schema 16's authority,
operation-scoped advanced installation and replay. Generation-specific
descriptions below record the prior mechanism where superseded by that inventory.

Unbound operator workspace recovery has no live authority. The `recover` CLI
verb, its IPC method, owner admission/receipt/replay, and path/ref/SHA repair
backend are removed. Current pre-worker preparation is only the cycle-bound
`ResourceBinding.prepare`/`prepare_handoff` and `ReworkTransfer` path in
`ServiceEngine._prepare_execution_workspace`; current logical custody and native
materialization postconditions are required. Ambiguous surviving files are
preserved, not rebuilt. A matching path, branch ref or checkpoint SHA alone never
creates custody. Unsupported
`operator_recovery` state is refused at startup before effects; there is no
synthetic repair, state conversion, or accepted receipt. Upgrade only after the
owner is quiescent by the boundary below and the active state has no
`operator_recovery` key and no pending `refs/devlegate/recovery/operator/*`
authorization. Settled historical `recover` receipts, including any
`mutable_receipts` left by the removed method, are inert evidence, not active
repair authority; do not erase them or require a migration solely because they
exist. Historical refs and reports may remain as immutable evidence. After
installation, require the fresh `ping` instance, a ready status with no recovery
blocker, and unchanged receipt/ref/report evidence.

Active drop requires exact current SQLite logical custody, matching immutable
authorization, worker-retirement receipt and an exact checkpoint report.
The drop IPC request names the exact ticket and execution; an absent worker field
alone is not retirement proof. The disposition and execution pin are retained
evidence, including their native pin settlement. Before upgrading, settle every
outstanding or uncertain drop with the runtime that admitted it, and verify that
no active drop or pending drop receipt remains. Preserve SQLite/WAL, immutable
reports and reviews, dispositions, pins, and generation and effect proofs. Do
not manufacture proof or convert uncertain state. Apply the quiescent boundary
below to matching CLI and daemon artifacts, then check a fresh ready `ping`,
the intended project's status, and unchanged retained evidence before scheduling.

The obsolete staged clean-apply operation cannot be admitted or replayed. Before
upgrading, settle it with the admitting runtime and require both a null or absent
`clean_reset_intent` and no retained `clean-apply` mutable receipt. Even a
completed intent is refused: it does not prove a settled upgrade boundary. Keep
SQLite/WAL, WIP, immutable reports and reviews, dispositions, pins, and current
independent resource proofs intact; do not clear or convert uncertain state. If
incompatible state remains, stop at this boundary and establish the prior effects
with the admitting runtime. Any one-shot repair requires separate authorization,
proven settlement, a backup and dry run, and validation of unchanged resources and
evidence. After installing matching CLI and daemon artifacts, require a fresh
ready ping and status and verify the supported ticket reset and inspect contract
before resuming scheduling.

The removed pre-launch product transition is not replayed. Before upgrading,
settle any retained `execution_product_transition` intent with the admitting
runtime. An `admitted` or otherwise unsettled transition blocks startup before
effects; an `adopted` record is settled historical evidence and the old
`execution_product_predecessor` and `execution_validated_product_head` fields
are inert. Preserve them and all resources rather than clearing uncertain state.
The immutable execution admission's `admitted_base` remains worker-context
provenance, distinct from the effective resource-bound execution base. Apply the
quiescent upgrade boundary below;
any repair requires separate authorization, established settlement, backup,
dry run and validation. Require a fresh ready ping and status before scheduling.

Accepted product delivery never creates a post-review merge commit. It publishes
only the exact reviewed checkpoint by eligible leased fast-forward, or observes
that checkpoint already included in admissible forward canonical history. A
zero-delta result may settle on a forward descendant of its exact base. Diverged,
rewound or unavailable history holds the accepted execution and preserves WIP.
Independent exact generation/checkpoint receipts and native source/create/confirmation
attribution, rather than a clean disposable execution checkout, prove candidate
provenance; cleanup still needs its independent resource proofs. Fresh schema 14
retains exact delivery and candidate admission and scalar effect settlement in
native relations. Before upgrading, settle old
`accepted_integration` obligations with the admitting runtime. Incompatible
schemas and JSON delivery authority are refused without conversion. The owner
relation, consumers and explicit effect table are described in
[exact delivery work](exact-delivery-work.md).

Ordinary execution-worktree retirement uses non-force `git worktree remove`
after the existing exact generation, registration, ref and cleanliness proofs.
Git's fresh refusal of modified, staged or non-ignored untracked content retains
the checkout, branch and logical custody for operator resolution and later cleanup.
There is no force retry. Ignored artifacts retain their existing policy: they do
not block retirement and Git may remove them. Clean initialized submodule
worktrees still require one force after recursive path, HEAD and cleanliness
verification; that exception does not gain Git's final dirty-content refusal, so
concurrent edits after those proofs remain a limitation. Explicitly authorized
abandonment and RESET retain their separate destructive admission policies.

Local branch deletion uses an expected-old ref transaction, while remote deletion
uses an exact lease. Git does not atomically combine the local worktree occupancy
check with ref deletion: a foreign worktree can register between that check and
the deletion, and the subsequent check can only detect the effect after the fact.
Ref leases also cannot distinguish an ABA change back to the same object ID.

Install matching CLI and daemon artifacts at a quiescent boundary:

1. With the old matched installation, settle any outstanding stop or restart.
   Gracefully stop the resulting owner and record its instance and request.
   Require independent process/containment retirement evidence, the owner
   lock released, and, for systemd, the registered unit inactive with `MainPID=0`
   and no pending job. Socket absence alone is insufficient. Keep other starts
   and manager/job changes out of the upgrade window.
2. Refuse installation over an unresolved lifecycle, worker launch, containment,
   or external effect. Preserve the runtime SQLite/WAL, generation and operation
   receipts, refs/pins, reports and reviews. Resolve uncertain effects with their
   normal observe-first recovery, not by deleting evidence or replaying a push
   by hand. No state conversion is required or authorized by this change. An
   active state, IPC view or evidence store lacking one matching current
   generation refuses checkpoint and publication before any Git effect; there is
   no legacy conversion route into live authority.
3. Verify the installed CLI and service executable are from the same validated
   artifact, then use the existing mode's startup command. Require the startup
   report and a fresh `ping` instance with `ready=true` under the expected owner
   lock and, for systemd, the expected active unit/main process with no pending
   job. Confirm `service status` for the intended project, including any manual
   stop hold or recovery blocker, before enabling normal scheduling activity.

The following measurements are historical, before immutable candidate publication;
their mutable publication WAL and ACK references are not the current protocol.
The held-worker IPC test measured force admission at roughly 0.09–0.10 s and
owner exit at 1.6–1.8 s locally. A scheduler Git input barrier and a real
`post-receive` barrier each admitted graceful plus force in about 3 ms, with
authority still held until Git returned. Injected loss of the post-push read
left the publication WAL intact; recovery observed the same remote checkpoint
and acknowledgement without re-pushing the execution or launching a worker.
The ordinary mutable validation and receipt barriers delayed force admission
until the operator lock was released (0.10–0.17 s with a deliberate 0.10 s
hold); replay preserved the original SQLite receipt. These are measurements,
not latency guarantees. S2 candidates are the operator lock held across
validation/receipt work, state writer contention during force admission, and
remaining Git/effect latency after admission. A timed-out IPC acknowledgement
can still be uncertain; inspect the live lifecycle and durable evidence.

The fake-manager no-reply case tests the submission timeout and CLI refusal,
not systemd or kernel signal behavior. Runner-level observations exercise the
real `SystemdSupervisor` query and `FragmentPath` parsing at the CLI boundary,
but a fake runner still does not prove manager, cgroup or kernel behavior.
To exercise the real manager and
delegation, run `DEVLEGATE_TEST_REAL_SYSTEMD=1 ./dev test -q
tests/test_cli_topology.py::test_real_systemd_lifecycle_escalation` on Linux with
a user manager and writable cgroup v2 delegation. This uses uniquely named
transient units and disposable repositories; it does not replace installed
units. The topology checks deactivation, requester loss, the canonical
outcomes, and release of the actual worker cgroup.

The internal [implementation transfer contract](implementation-transfer.md)
documents the isolated preparation, installation and replay boundary shared by
advanced-base REWORK and active reconciliation. Ordinary same-base REWORK uses
the existing cycle workspace as described in
[cycle workspace custody](cycle-workspace-work.md).
Aggregate computation, in-place installation and native worker attempts use
fresh schema 20; the worker boundary and remaining file inventory are in
[native worker attempts](worker-attempt-native-work.md). For installation,
see [the application inventory](in-place-installation-work.md) for supported cuts
and dependency/disposition proof boundaries. Older databases and live series
attempts are not converted. Settle them with their admitting runtime before the
quiescent upgrade. The [aggregate computation inventory](aggregate-transfer-work.md)
records current sources, SQL facts, retained effects and focused measurements.
Schema 21 replaces the pin file family with
[native preservation facts](native-pin-work.md). Schema 22 removes
scratch intent/release files and duplicate release lineage, retaining only
[scratch reservation and cleanup disposition](scratch-transfer-work.md) beside the
existing native installation facts. Schema 23 replaces the complete
[Blackboard file store](blackboard.md) with immutable ticket-scoped notes and an
execution-bound budget reservation. Current fresh schema 24 adds immutable exact
worker-attempt interruption observations for same-execution/session transient
and confirmed terminal allowance continuation, using TASK-245's existing reset
fields without a further schema increment. The return
transaction and derived scheduling contract are in
[native worker attempts](worker-attempt-native-work.md#schema-24-exact-session-transient-continuation).
None of these schemas has a conversion path.
The [filesystem conformance inventory](filesystem-persistence-conformance.md)
records current producer/consumer closure, justified host/content/native resources
and the separately admitted complete Blackboard persistence replacement.

The real-service auto-resume topology test publishes its rework review from an
independent clone of the remote control branch. A `none` scheduler plan at the
review barrier does not grant exclusive access to the service's control index:
the owner can still synchronize that checkout. Hosted run 44172781916 failed
committing directly in that checkout with `index.lock` present; the log cannot
tell an active owner from a stale lock, and the unchanged second attempt passed.
The focused publisher-index test holds a real `git commit -a` in its pre-commit
hook, verifies that a competing commit fails while that process owns the lock,
and verifies that the independent publisher can commit and push before release.
The auto-resume test fetches the published review checkpoint and its execution
report in the publisher, then lets the service fast-forward its own checkout.
The normal non-forced push and provenance checks still reject conflicting or
invalid publication; no lock removal or retry is involved.

```sh
./dev coverage
```

Runs pytest with statement and branch coverage, then writes the coverage report
and `coverage.json`.

Coverage counts the complete canonical `src/devlegate` package, including
unexecuted modules, and excludes vendored code. Fixtures importing byte-identical
wheel, installed or build-observer sources use the narrow `coverage-equivalent/`
aliases in `pyproject.toml`; prove their Python payload bytes before importing.
Deliberately different helper packages use `coverage-synthetic/` and are excluded
from product metrics. Do not alias arbitrary temporary checkouts or disable
product subprocess coverage. `tests/test_coverage.py` exercises subprocess
collection, combination and text/JSON reports at this classification boundary.
Ordinary test runs use compact progress; select `-vv` explicitly for diagnostics.

To create and publish a new release branch, choose the version and full source
commit explicitly, then run from the repository:

```sh
python3 tools/publish_release_branch.py X.Y.Z FULL_SOURCE_COMMIT_ID
```

The source project's version must match (an optional `.devN` suffix is allowed).
The command creates a signed-off commit with the matching README badge before
publishing `release/X.Y.Z` to `origin`. It refuses existing branches and uses a
create-only lease to reject concurrent creation. CI publishes the matching badge
after the branch's checks succeed.

```sh
./dev run [args...]
```

Runs the CLI from this checkout with the selected interpreter.

## Committed workflow observations

### Durable representation

For changed persistence, workers and reviewers must identify new stored structured
values and their actual production writers, readers, authority and retention.
Use SQLite scalar columns with appropriate types, nullability and checks;
primary/unique and foreign keys for internal identities and relationships;
ordered child rows for meaningful sequences; and SQL queries, constraints and
transactions for local integrity and selection. Python typed projections may be
reconstructed without becoming another durable authority.

TEXT/BLOB is appropriate for opaque documents, exact external payloads and
immutable evidence only with a specific retention/consumer justification. Textual
IDs, hashes, paths and document bodies are ordinary values. JSON at external
boundaries is legitimate; JSON functions, delimiter lists and binary serializers
are not substitutes for relational operational facts. Do not normalize the
remaining coordinator aggregate piecemeal: replace pending data together with its
coherent owner/effect protocol.

Review evidence must include actual constraints, readers and representative rows
in disposable databases, atomicity/replay/refusal tests at the relevant effect
boundary, and removal of superseded writers, readers, constraints and fixtures.
Name opaque exceptions and bounded follow-up replacements explicitly. See the
[SQLite field/consumer inventory](sqlite-representation.md) for the current cut.

### Current observation contract

The following cache-era consumer map and measurements are historical; they do not
describe the current hosted ticket and status contract. The owner now publishes
current committed workflow facts through `workflow_index.py`, a derived persistent
index in the existing project SQLite database, after
control synchronization or verified lifecycle publication. Ordinary hosted
ticket and status reads use those attributed facts without Git or owner admission;
see [inspection](inspect.md). The materialization is derived, current-only data,
not mutation authority. Scheduler admission still verifies the working checkout,
registration and canonical ref; historical and explicit exact reads remain
independent. Guarded standalone status and retry authorization still acquire
their required fresh evidence.

Hosted status uses `published_status_payload()` directly over authenticated IPC;
it reports attributed workflow observations and owner progress, with guarded
diagnostics unavailable. `SQLiteRuntimeStore.observe_published_status()` owns the
single read-only SQL snapshot for workflow, pending delivery and reconciliation
facts. Owner progress is sampled separately under its publication lock; neither
sample establishes a shared revision or freshness for the other. The store read
does not initialize schemas or acquire Git evidence. Hosted status never
serializes or decodes a guarded `status_view()`
over IPC. The guarded standalone producer and renderer remain independent, used
only under the existing service-absence guard. Retry acknowledgements and
candidate responses retain their own validation and authority boundaries.

Upgrade at the quiescent boundary above with matching CLI and service artifacts,
preserving the operational SQLite database and WAL and all other authority
evidence. The new derived tables are created by the owner; do not delete or
replace operational state. Any local conversion needed for an incompatible
installation requires separate operator disposition. After restart check the new
ready instance and attributed workflow observation before scheduling.

The [service comparison](workflow-service-comparison.md) executes the actual
baseline and replacement runtimes through authenticated ordinary ticket IPC,
idle/scheduling, moves, amendments and restart, with measured acquisition,
representation and SQLite costs and their limitations.

### Historical projection-cache design

The acquisition-only experiment and its historical reproduction command are
archived in the [service comparison](workflow-service-comparison.md#archived-acquisition-only-experiment).
They are not maintained regression tests or current owner instructions.

Before relational materialization, `ServiceEngine` owned one lazy
`WorkflowProjectionCache(control_repo, workflow_paths)` on its serialized
repository path. The following describes that historical design, not current
owner retention. The cache implementation remains in use for independent
historical proofs. Its consumers pass the full
local control commit ID already resolved by the caller. The returned
`WorkflowProjection.control_head` always
names that exact commit, even when `graph` is the same immutable object returned
for a different commit. The graph retains scheduler diagnostics, a validated
`TicketStore` when valid, and the working-evidence fingerprint. It does not retain
a second inventory of claims, blob identities or ticket text for inspection.
Parsed ticket bodies use the same newline normalization as the working-tree store.

The graph cache key is the ordered set of configured state/path pairs and their
committed tree IDs, including absent paths and the mode/object ID of wrong-kind
entries. Changes outside those trees, even within their common parent, do not
invalidate the graph. Reads use one commit verification and one configured-tree
lookup. A miss lists each distinct state tree and reads uncached regular ticket
blobs in one Git batch. Blob entries cache intrinsic content or parse failures;
the graph binds each entry to its current path and validates self-references
again. Non-regular canonical ticket claims are scheduler diagnostics.
Only direct canonical ticket
entries are parsed. The two process-local LRU caches default to four graphs and 2,048 parsed
blobs. A new cache or an evicted entry can reconstruct from local Git objects.

Absent/wrong-kind state directories, malformed tickets and invalid dependencies
or reservations are diagnostics; an invalid graph has no `TicketStore`, no
runnable tickets and no selection. A present empty directory is valid. Git
failures or invalid object responses raise `GitObservationError` without
publishing a partial graph or falling back to another revision. Reads disable
replacement objects and lazy fetch. Already materialized objects may be reused
without rechecking their availability; the result records committed facts, not
object retention, local or remote ref continuity, workspace or runtime identity,
review provenance, or permission to mutate anything.

### Historical cache-era consumer map and observation boundaries

| Consumer | Observation and source |
| --- | --- |
| `_run_iteration_body`, selection, serial review/accepted barriers, dependency and abandonment eligibility | The graph at the exact synchronized control commit. Normal iteration first materializes it after control sync and before planning; it publishes counts, runnable order and queues from this store. Fresh registered-checkout, cleanliness and branch checks and a comparison against working ticket names, kinds and bytes establish that the graph applies. Worker admission repeats the proof before recording the pending execution. |
| `_collect_status_attempt`, `_make_status_snapshot`, `_make_execution_plan`, `check_result`, retry/interrupt candidate views, `status_projection` | Use the same store where working workflow agrees with the sampled commit. Dirty or staged workflow can still be described using a fresh working store. Status retains its before/after Git, runtime and working-file observation and retry protocol. Published status reads only the owner's immutable snapshot. Status-specific dependency explanations derive from the store and runtime state. |
| Forced retry, control descendant adoption, interrupted recovery, automatic reconciliation, lifecycle input and accepted predecessor/completion | Use the projection of the applicable current control commit with fresh working-state proof at graph-dependent mutation boundaries. Ancestry, report identity, admitted dependency blobs, CAS, checkout and workspace ownership remain independently verified. |
| Recovery reload/title, historical-report retry handling, and immediate integrated-workspace retirement | Fresh working evidence, including invalid evidence, remains observable. If it matches committed storage these use the same projection; otherwise they validate working ticket files. Resource and durable state proofs are re-observed separately where required. |
| Done-ticket cleanup and historical cleanup cohorts | Each screening pass samples the current committed graph against the clean registered checkout once, lazily for ordinary targets. Invalid or changed evidence refuses screening; historical passes retain the cohort-level refusal and non-done blocker. The sample is private to screening. Fresh clean-workflow, registration, resource, runtime and publication proofs precede worktree, local-ref and upstream-ref removal, with independent CAS/lease checks. |
| `inspection.inspect_committed_ticket` / `_committed_ticket` | Independent exact-path/blob reads of the requested ticket and direct dependencies at one captured canonical revision, independent of checkout/index changes. No workflow graph or unrelated validation. Requested path history and control identity remain attributed; no final live-HEAD equality check. |
| Lifecycle output validation, control bootstrap index/files | Intentional transient working/index observations. The lifecycle validates the resulting graph after moving the ticket and before staging. Bootstrap verifies the exact staged layout. |
| Shared `clean_preview` tree/blob/control primitives, `ticket_reset.admit` | Reset uses exact object reads with its own lineage, admission digest and authority checks. Independent local inventory reads only resource-associated canonical ticket paths at one captured revision. Compact workspace inspection reads selected canonical paths and local topology, without history or generation evidence. These observations cannot authorize mutation. |
| `abandonment_admission`, `abandonment_evidence`, `execution_provenance`, `review_provenance`, inspection execution/prompt, `_prove_bound_ticket_descendant`, `_failed_ticket_history`, execution/log/package-source evidence | Single-ticket, artifact, historical transition and live ownership proofs. Exact object reads, strict modes, history, bounded prompt reads, generation and local evidence checks remain separate. Abandonment admission consumes the scheduler store for runnable eligibility, then freshly proves request/target blobs and resources. `_todo_fingerprint` and reconciliation index/file checks remain separate mutable generation checks. |

The committed store is never proof of cleanliness. The working comparison
includes ignored canonical filenames and bypasses Git stat shortcuts. A clean
checkout with newline conversion can use the committed store after fresh
validation proves the parsed stores equal. A different working graph cannot
authorize use of a committed one. No graph is saved to runtime storage.

### Reopening authority and consumer audit

`ticket_cycle.py` reads the terminal departure on the canonical first-parent
history. A single commit must have a unique ordinary `done` claim in its parent
and a unique ordinary `todo` claim in its result, both in valid graphs. The move
commit bounds subsequent admissions; the blob alone cannot distinguish cycles.
This historical proof remains independent of the operational cycle relations
described below. It does not create implementation continuation authority.

### Operational implementation admission

The indexed resource-authorization relation, production transaction/consumer map
and historical isolated measurements are recorded in
[logical resource authorization work](resource-authorization-work.md). Ordinary
admission commits its authorization atomically; ActiveTransfer reserves before
actual admission and links only at completion. Coordinator and reset state keep
exact generation references. Generation intent files and directory discovery are
retired. Current logical custody and the retained independent process/operation
effect journals are described in [resource custody](resource-identity.md).

Fresh project databases retain immutable `execution` rows and small `cycle` rows
alongside the coordinator JSON. A cycle starts only at actual implementation
admission; its identity is that first execution ID. Successor admissions link the
previous latest execution in the same open cycle. Resource transfer and reviewed
origin retain their independently proved source identities, which need not be
the chronological predecessor. ID reservation alone writes no execution row.

| Former coordinator JSON | Current source |
| --- | --- |
| `selected_ticket_id`, `execution_ticket_id` | Bound `execution_id` → execution → cycle ticket identity; phase determines active selection |
| `selected_ticket_body`, `selected_ticket_title`, `selected_ticket_dependencies` | Exact admitted specification blob, using the existing immutable parser and identity binding |
| Overloaded `execution_control_head` | Immutable `execution.admitted_control`; lifecycle/failure observations keep their existing explicit control coordinates |
| `execution_admitted_base_head` | Immutable `execution.admitted_base`; effective workspace base stays in coordinator/resource state |

Normal admission (including queued reset, retry and REWORK), installed active
transfer completion and stale REWORK successor admission use the same owner
state-write lock, revision check and SQLite admission transaction. Row insertion,
cycle latest and coordinator binding commit together. Pending replay retains its
original admission. Exact immutable documents remain readable after current
workflow placement changes; current eligibility, lineage and amendment policies
still obtain their independent proofs before launch or publication.

DONE acknowledgement, reset requeue activation after generation disposition,
completed exact DROP and verified target abandonment close the operation's exact
cycle with its local settlement. Reset and abandonment pin the target execution
when their own operation is admitted, including a target other than the bound
execution. Closure does not authorize resource deletion. Cleanup, generation
intents, transfer intents, effect receipts and report/review/prompt artifacts keep
their existing independent ownership and proof requirements. Closed admission
rows are retained; reopening admits a different cycle.

There is no production migration or history importer. Older schema versions,
retired admission JSON and missing bound admission rows refuse startup/use.
Deployment over an existing self-hosted database requires a separate quiescent
operator disposition: prove all legacy obligations and owner retirement, preserve
SQLite/WAL, backups, Git history, WIP and independent evidence, and establish the
exact operational state before any separately authorized one-shot conversion.
Workers neither access nor convert the installed instance. Settled historical
report/review queries retain their explicit historical paths.

- `runtime.py` bounds REWORK, acceptance and Change Explorer report selection by
  the control admission. Existing descendant validation still protects admitted
  executions. Older exact-execution inspection and prompts use their own
  admission and publication, and the blackboard remains keyed by ticket.
  Workspace inspection reads no report inventory; reset and cleanup retain their
  independent current-cycle evidence selection.
- Acceptance recovery can acknowledge a proved historical done publication
  without replaying it. Before new admission, the owner can retire any remaining
  prior resources using that done commit, report and the existing generation,
  registration and ref proofs. Durable cleanup cohorts record their control
  observation: branch name and checkpoint alone can coincide across cycles.
- `ticket_reset.py` selects current continuation evidence; it cannot publish a
  reopening. Failure/retry still checks exact execution and generation; queued
  unbound reset and automatic-retry launch grants cannot cross the move. Pending
  mutations still use their original recovery contracts.
- `tools/ticket_source.py` selects only current-cycle reports and bindings. A
  reopened ticket with no current source evidence has nothing to package.
- `abandonment_admission.py` scopes target resources to the current cycle and
  keeps attributable prior-cycle pins out of disposal scope; the terminal
  publication and lease proofs are unchanged.
- `log_reader.py` is deliberately ticket history, ordered by publication. A
  ticket follower spans execution changes until canonical `done` or `abandoned`.
  Exact-execution mode stays bound to one attempt. The log reader does not select
  evidence for admission. The existing DAG uses current `done` for new admissions
  but does not recalculate historical integration of dependents.

### Ticket log follow during control synchronization

The report-evidence error seen during TASK-200 can be reproduced in a disposable
control repository: start with two committed reports, attach a follower, move
the report directory aside, rematerialize it with `git checkout-index`, and
fast-forward to a report from an independent publisher. The prior reports have
identical bytes. The old observer rejected the changed directory identity;
it also treated changed cached file stat metadata as evidence corruption.
This reproduces the error, but does not establish the original incident's
interleaving.

Ticket follow now reads location and report identities from one exact local
control commit, using the existing Git tree and blob readers. A mutable checkout
move, missing worktree file, or recreated inode cannot change that sample.
The byte tail polls independently at 100 ms. Lifecycle observation runs at a
separate two-second monotonic cadence. A live owner's current attributed control
revision avoids re-probing an unchanged HEAD; stopped/unavailable owners or
incomplete observations use a coherent committed fallback at that slower cadence.
A new control commit checks the ticket
paths and the latest first-parent report publication; the report history is
walked only when the evidence or its publication tip changes. Previously
validated blobs are reused by identity. Removal, changed blob identities,
rewritten publication history, and malformed or unreadable newly referenced
evidence still produce errors. Runtime SQLite and the local logs are read
separately: a departure allows the reader to drain the old log without
inventing a successful outcome or waiting on a report.

See [log follow observation](log-follow.md) for the read-interface audit,
bounded degraded-observation behavior, representative operator output and
before/after measurements.

### Historical owner read-path measurement

Run `./dev test -q -s tests/test_workflow_consumers.py::test_real_size_shared_committed_read_paths`
for the current cache/resource regression.
The disposable linked control worktree has 211 tickets with a dependency chain,
five populated workflow commits, packed initial history, and an independent
publisher. Cold means an empty shared projection cache, not a cold filesystem.
The test covers current independent inspection, owner status/idle iteration,
control sync, unrelated-commit graph reuse and changed-blob reparsing. The
obsolete legacy inspection/store emulations have been retired; they do not
protect the current independent-read contract.

The historical pre-independent-route comparison below used Linux with Git 2.56.1
/ Python 3.14.10, counting Git commands launched by the owner (not internal Git
children). Its legacy inspection reproduced blob reads, parsing, history and
identity checks; status/idle used the old working-tree graph load, with non-graph
startup primed. These are retained historical measurements, not results from the
current regression command or current independent inspection costs:

| Observation | Elapsed | Git | `cat-file` | Ticket parses |
| --- | ---: | ---: | ---: | ---: |
| Legacy ticket inspection | 649.51 ms | 234 | 212 | 212 |
| Cold ticket inspection | 107.19 ms | 26 | 1 | 211 |
| Warm ticket inspection | 63.10 ms | 23 | 0 | 0 |
| Legacy status | 156.49 ms | 33 | 0 | 211 |
| Warm status | 116.68 ms | 35 | 0 | 0 |
| Legacy idle iteration | 490.64 ms | 57 | 0 | 422 |
| Warm idle iteration | 386.94 ms | 64 | 0 | 0 |
| Independent control sync | 68.84 ms | 17 | 0 | 0 |
| Unrelated commit inspection | 61.45 ms | 23 | 0 | 0 |
| Moved and amended ticket inspection | 80.24 ms | 27 | 1 | 1 |
| Warm status after amendment | 114.40 ms | 35 | 0 | 0 |

In that comparison, warm inspection used two graph lookup commands; the other 21
observed control identity and ticket history. Execution report/review/prompt and workspace
observations are not included. Idle iteration adds two immutable lookups at
planning and two at the independently bracketed status refresh, where a new
control revision can be observed. Planning rechecks status, checked-out branch
and exact canonical ref after matching the live workflow, since control sync
precedes product synchronization. The canonical ref check needs only one exact
identity read: a missing, unreadable or different ref all refuse the observation.
This removes two redundant probes (idle iteration was 66 Git calls). An unrelated control
commit shares the graph with distinct attribution; a changed workflow tree
binds new ticket paths and reparses only the edited blob. The test asserts
counts and reuse, not latency thresholds.

### Historical owner progress publication and idle discovery

This section archives the pre-materialization status-collection design and its
measurements. The current owner does not retain or refresh a full guarded
`StatusSnapshot` or a ticket queue projection for hosted presentation.
`_refresh_published_status` publishes owner progress and live execution evidence;
ordinary readers combine that progress with attributed relational facts.
Guarded standalone status and retry admission remain independent fresh consumers.
The test names and full-collection counts below refer to the historical design;
current lifecycle and idle-discovery regressions assert the replacement contract.

The immutable `ServiceSnapshot` describes owner-known progress separately from
the last coherent full `StatusSnapshot`. The latter retains its sampled phase,
execution identity, Git coordinates, plan, failures and cleanup diagnostics;
progress publication must not replace its phase or relabel its plan as current.
Published status/inspection reads remain detached. Retry/drop displays are
diagnostic candidates, never permission to bypass fresh mutation admission.
Worker retirement still refreshes the full view, including live evidence and
watchdog attribution, before checkpoint/publication progress.

After execution-branch publication, both `post-publication` and `lifecycle`
recovery markers are still committed independently. There is no intervening Git
effect. The first marker now publishes only cheap service progress; the full
diagnostic collection follows the second marker, before control lifecycle work.
Git effects, checkpoint/report changes, worker identity/retirement, failure,
reconciliation and cleanup boundaries retain their full collections. In
particular, lifecycle drain retains its refresh because lifecycle/force admission
can change durable interruption semantics independently of the preceding sample.

An ordinary hosted idle/no-action pass publishes its already-proved ticket
projection but defers full diagnostics to the existing loop tail. That collection
follows the durable idle save and remains an independent external-change discovery
boundary. The earlier pre-save sample is not reused as a post-save observation.
Direct `run_iteration` callers retain their independent refresh; actionable,
bound, recovery, operator and error paths retain their existing boundaries.
No observation cache, durable-write suppression or additional authority is added.

`tests/test_service_snapshot.py::test_progress_publication_real_lifecycle` and
`::test_hosted_idle_collects_after_save_and_discovers_control` count actual Git
subprocess launches and full collections in disposable real Git/SQLite fixtures.
One local before/after comparison (same fixture shapes, warm idle owner):

| Scenario | Git before/after | Full collections before/after | Git in collections before/after | Owner elapsed before/after |
| --- | ---: | ---: | ---: | ---: |
| Fresh worker progress, checkpoint and review publication | 724 / 689 | 10 / 9 | 355 / 320 | 3.276 / 3.217 s |
| Idle hosted iteration | 99 / 64 | 2 / 1 | 70 / 35 | 0.239 / 0.412 s |

The remaining 369 fresh and 29 idle Git calls are outside full status collection
(scheduling, independent proofs and effects). Explicit external status reads
are excluded from those totals: published reads use zero Git, while an explicit
warm `status_view` still uses 35 calls. Timings include instrumentation and vary
with host load; no latency speedup is inferred. The worker result is supplied by
the fixture; checkpoint, publication, lifecycle and SQLite operations are real.
The idle regression also publishes an amendment from an independent checkout and
checks discovery at the next poll and by the independent full observation API.

Use the existing quiescent upgrade boundary above, with matching CLI/service
artifacts, preserved SQLite/WAL and generation evidence, and a new ready ping plus
published status after restart. No schema migration or permission change is needed.

### Historical independent inspection during worker supervision

This section describes the earlier independent Git ticket route and its
measurements. The current ordinary ticket route instead reads attributed SQLite
facts as described in [inspection](inspect.md); the execution and workspace
routes retain their independent evidence boundaries.

Workspace inspection now uses the independent bounded route and the compact
`devlegate.inspect-workspace.v3` local contract in [workspace observation](clean-preview.md).
The public confirmation digest, owner authority projection, whole workflow/history,
report/review and generation-evidence inventories are removed. Reset, prune,
retirement and worker proofs retain their own fresh admission/effect boundaries.
Workspace ls/prune preview also use independent admission and local advisory scope.

A same-fixture authenticated IPC comparison loaded the old inspector and owner
observer/submission methods from `1d49d6275b9cc55a20824cbc9713a2859f820f3e`
in a disposable measurement (removed after use). It used the existing ordinary
completed-execution fixture, counted actual Git subprocess launches and bracketed
the entire old owner observer. The fixture owner services queued observations
without scheduling; prompt-only command plumbing was adapted to the removed field.
Linux / Git 2.56.1 / Python 3.14.10, one local sample:

| Workspace read | Git | Remote calls | JSON bytes | Owner occupancy | IPC |
| --- | ---: | ---: | ---: | ---: | ---: |
| Old comprehensive confirmation | 126 | 2 | 9,058 | 274.75 ms | 276.81 ms |
| Compact local observation | 38 | 0 | 1,264 | 0 | 87.42 ms |

These are ordinary read costs, not lifecycle latency guarantees. Retained
`./dev test -q -s tests/test_clean_preview.py::test_workspace_read_cost` instruments
the new production route, then adds twenty unrelated/historical report files and
checks unchanged Git work, no report/review traversal, generation-directory walk,
remote call or full workflow reconstruction. Real-socket and held-worker tests
cover local deletion/ref movement, budgets, cancellation, overload, shutdown,
status availability and actual reset/stop during a slow workspace query. A reset
can consume the remaining query budget; an honest bounded refusal is valid.

Status reads the last published diagnostics and associated reset progress
without waiting for the repository owner or performing Git work. Lifecycle
identity is observed at request time, so it can be newer than that publication.
Before full diagnostics exist, status retains the observed lifecycle identity
and explicitly marks diagnostics unavailable. Internal lifecycle uses ping.
Ticket inspection also completes in the authenticated IPC handler, outside the
owner observation slot. It captures and verifies the configured control checkout,
canonical branch and one exact commit, then reads only the requested ticket and
direct dependency coordinates and bodies, plus requested path history. It neither
builds nor warms the full scheduler projection. Ordinary control advancement after capture does
not invalidate the attributed result. Missing, malformed, duplicate or nonregular
current committed evidence never falls back to an older ticket. Working files
are not committed evidence. A missing execution workspace does not prevent this
read.

The v2 ticket contract contains state/title/type, exact path/blob/text, direct
dependency IDs with committed resolution/state, and captured revision/path history.
Missing, ambiguous and malformed direct dependencies remain explicit; malformed
unrelated tickets do not hide a valid local object. Full scheduler validation
still fails closed on the complete workflow. Use status for runtime/reset diagnostics.
All inspection results remain informational and cannot authorize mutation.

Two bounded inspection/inventory queries may run concurrently; excess queries are refused
immediately, leaving status and lifecycle admission available. The
existing 1.75 s overall read budget fits the unchanged 2 s IPC client timeout;
the former worker-owner observation budget and queue have been removed.
Disconnect, shutdown and deadlines cancel reads. Git pipe reads poll cancellation,
bound output before materializing it (1 MiB object/identity/history, 64 KiB stderr),
concurrently drain stdout/stderr, and reap children on every outcome.
The IPC response limit remains 1 MiB.
These runner byte/time/configuration limits apply only to independent queries.
Owner projection consumers retain `clean_preview.observe_git` and its established
30 s ceiling, path/configuration/error policy and uncapped aggregate batch output.
At that historical checkpoint scheduler consumers populated the immutable
graph/blob cache. Current owners instead publish relational facts; the retained
cache serves independent historical proofs. Exact inspection has no graph cache
or aggregate scheduling diagnostic limit.
Nonzero identity probes (including `check=False` callers) fail closed as unavailable
in the independent runner; they cannot manufacture a successful missing identity.

The replaced ticket/execution/workspace owner dispatch and ticket live-state
annotations are removed. Workspace inspection shares the independent bounded route
and reports compact local observations; workspace ls and prune preview share
independent admission and cancellation. OwnerGitEvidence and
repository-owner assertions retain their original mutation/live-consumer scope.
No read performs fetch, filters, hooks, index refresh, ref updates or SQLite writes.

Install matching CLI and service artifacts only at the quiescent upgrade boundary
above, preserving SQLite/WAL, actual WIP, immutable reports/reviews/prompts and
generation evidence. After restart require a new ready ping instance, published
status and successful attributed ticket/execution reads and eligible explicit
prompt proof before scheduling. No
migration or mixed-version protocol is introduced.

#### Independent execution, review and saved-prompt attribution

Execution inspection captures the same authenticated control identity as ticket
inspection, then detaches the configured repository paths, project key, remote
name and workflow paths. It reads the exact report ID, checkpoint artifact,
review disposition at that captured commit through the
existing bounded Git runner and shared lifecycle/review verifiers. It never
selects an older report when the requested evidence is missing or malformed.
Control advancement, including a same-ID reopening, does not invalidate an
already captured observation. Other attempts' publication histories are not traversed.

The v2 execution schema retains the exact report once, path/blob/publication and
captured control SHA, review text and attribution once, and artifact identity/digest
validation without repeating its content. Checkpoint/base/admission identity lives
in the canonical report. There is no artifact-version materialization, latest-attempt
calculation, local log probe or constant unknown current-local fields. Exact immutable
report/review proofs remain fail-closed; an absent review needs only a bounded
exact-path history existence probe to distinguish absent from deleted feedback.
Use workspace/status for current observations and `logs execution ID` for logs.

Only explicit `--prompt` / `include_prompt=true` reads local authorization and prompt
journal or validates saved-prompt components/prior-review evidence. Ordinary
inspection has no dependency on these optional files. The intent read selects
the indexed resource relation for the exact report generation
and checks its execution, ticket, generation, control, consumed ticket blob,
admitted product base, common repository, path, branch and remote bindings. It
does not scan unrelated generations or inspect live worktrees/refs. The SQLite
read is read-only and cannot create an absent database or authority relation.
Missing or mismatched authorization refuses the prompt independently of immutable
report attribution. The subject is input to prompt proof only; it
cannot grant mutation authority.

Saved prompt reads retain the journal's existing safe-file and payload limits,
SHA-256, component manifest/section checks, exact assignment blob, pinned project
instructions and prior review publication/digest/source bindings. Text is
returned only with explicit `--prompt` / `include_prompt=true`. An unavailable
required admission or component proof refuses the optional prompt text, while
the committed report/review remain observable. Manifest-less journals can still
have metadata described but cannot expose text based solely on a mutable owner's
digest: that digest is not independently captured proof. Manifest-bearing current
and historical prompts, including REWORK's exact prior review, remain retrievable
without reading owner state or requiring a live execution workspace.

Execution queries share O1a's two slots, 1.75 s deadline, cancellation, shutdown,
pipe/response limits and cache policy. The review verifier uses a small bounded
runner adapter rather than OwnerGitEvidence; its owner-only streaming and custody
consumers are unchanged. No IPC snapshot, new store or persistence is introduced.
Use the quiescent install boundary above with matching CLI/service artifacts;
preserve SQLite/WAL, actual WIP, immutable reports/reviews, prompt journals and
generation intents. Require a fresh ready ping, published status and attributed
status, ticket and exact execution reads (including eligible opt-in prompt)
before scheduling. No migration or mixed-version protocol is supported.

O1b comparison on Linux / Git 2.56.1 / Python 3.14.10: a disposable measurement
loaded inspection and the full owner-observer function from prerequisite
`09bdb15ff950db59f6c51bfc46ad920f22a7aaa6`, using the same read primitives for
both routes. The fixture has 211 tickets across five populated commits, packed
history, an exact published report, a deferred bound review and a saved prompt.
Each route ran three authenticated IPC requests with and without text. Actual
Git Popen launches and the entire old owner observer were counted; the fixture
owner loop services reads without running a scheduler or live worker. Thus these
are comparable route costs, not a held-worker lifecycle speedup:

| Read | Old Git | Old IPC | Old owner occupancy | New Git | New IPC | New owner occupancy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact execution/review | 60 | 111.22–125.45 ms | 110.25–124.32 ms | 50 | 96.43–101.97 ms | 0 |
| Same execution with prompt | 60 | 109.13–120.34 ms | 108.11–119.18 ms | 50 | 95.15–101.63 ms | 0 |

The ten removed commands are the final live control identity bracket. The
disposable measurement harness was removed. The retained regression command is
`./dev test -q -s tests/test_inspection.py::test_live_worker_inspection`.
It gates a real execution history subprocess beyond the former 750 ms budget,
then checks exact report, prior review and prompt with a worker still running;
other independent reads complete during the gate. Reset and force-stop also
execute while execution history is gated. Separate real-socket regressions cover
control advancement/reopening, prior and new REWORK generations, missing local
workspace/intent, malformed or missing artifacts, privacy, overload, disconnect
and shutdown. The unauthorized test injects a rejected peer-credential decision;
it does not require another operating-system user.

In the final held-worker run, successful execution gates lasted 1,034–1,043 ms.
Scheduled execution IPC took 195.99–198.91 ms (192.90–198.78 ms with prompt);
retry took 177.68–202.34 ms (177.40–193.38 ms with prompt). Each used 50 Git
commands, including 11 blob reads and five history walks. Service remained at
zero Git and 0.87–1.12 ms; warm ticket reads used 13 Git and 44.51–53.61 ms.
Reset acknowledged `stopping-worker` in 257.34 ms while execution history was
still gated. Force-stop CLI through service exit took 2,082.59 ms during the
retry's gated execution read, with actual worker retirement verified. These are
local measurements, not latency guarantees or a claimed lifecycle speedup over
the earlier O1a ticket-gate observations below.

#### Held-worker inspection fixture

Run `./dev test -q -s tests/test_inspection.py::test_live_worker_inspection`.
The gated success case issues competing authenticated IPC reads during the
850 ms hold, avoiding CLI startup after the hold within a 1.75 s deadline.
Reset admission is likewise measured directly over IPC while history is gated;
separate cases keep the history blocked to prove deadline/cancellation refusal.
CLI entry points are exercised before the gate and for the held query and stop.
The live service fixture builds a packed control history with 212 tickets, a
210-ticket dependency chain across five commits, and a committed report and
saved prompt. It exercises the CLI, then repeats each read three times over
real IPC with the same worker held open, both in normal scheduling and in an
admitted retry. The measurements include IPC and the wait for a worker poll,
but exclude CLI startup. Git Trace2 records subprocesses from the service
process tree during each read; the held worker itself launches no Git.

Prior owner-route baseline, Linux Git 2.56.1 / Python 3.14.10 (ranges rounded outward):

| Observation | Scheduled IPC | Retry IPC | Git (scheduled / retry) | `cat-file` | `log` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Service | 6–51 ms | 6–50 ms | 0 / 0 | 0 | 0 |
| Ticket | 163–176 ms | 161–170 ms | 23 / 23 | 0 | 1 |
| Historical execution | 341–347 ms | 328–345 ms | 54 / 54 | 10 | 5 |
| Historical execution with `--prompt` | 335–487 ms | 329–345 ms | 54 / 54 | 10 | 5 |
| Current workspace (partial) | 184–196 ms | 243–249 ms | 27 / 40 | 1 / 5 | 2 / 3 |

The ticket's warm graph lookup is two Git calls; the other 21 check control
identity and read ticket history. Execution counts include report, chronology
and saved-prompt provenance; revealing the verified text in this fixture adds
no Git calls. The workspace view skips live worktree and upstream checks. The
retry fixture has a prior failed report for the current ticket, so its partial
workspace view does additional committed-evidence reads. All repeated reads
completed within the existing supervision budget; the test also forces a
separate timeout and checks that published status remains available during it.

TASK-206 independent-route comparison (same Linux tools; disposable measurement
test removed after use): load the BASE `43311b0` inspection and full owner-observer
functions against the same packed 211-ticket fixture and shared projection cache
implementation for both routes. This isolates route/identity work, rather than
comparing different parsers. Count actual Git Popen launches, bracket the entire
old owner observer, and measure both routes through authenticated IPC and response
decoding. A fixture owner loop services the old route without scheduler work;
its wake/queue delay is included only in old IPC, not owner occupancy:

| Read | Old Git | Old IPC | Old full owner | New Git | New IPC | New owner |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Service cold | 0 | 1.44 ms | 0.27 ms | 0 | 0.86 ms | 0 |
| Service warm | 0 | 0.99 ms | 0.17 ms | 0 | 0.88 ms | 0 |
| Ticket cold | 27 | 86.95 ms | 84.79 ms | 17 | 72.23 ms | 0 |
| Ticket warm | 23 | 57.58 ms | 54.88 ms | 13 | 29.81 ms | 0 |

The independent ticket route removes the second ten-command control identity
bracket. On the held-worker 212-ticket fixture, new warm ticket reads used 13 Git
calls (one history, no blob batch), while service used zero. A causal history gate
holds a real ticket subprocess beyond 750 ms; another ticket plus service/status
completed in 482 ms including two CLI startups, and reset acknowledged
`stopping-worker` in 443 ms while history was still gated. These latencies are
computation/admission observations, not a required speedup. Separate real-socket
tests hold owner execution history beyond 750 ms while ticket/service finish,
and hold both query slots while proving overload refusal, disconnect cancellation,
shutdown cleanup and service availability. Revision-capture tests advance control
and reopen the same ID while a query is held after capture, proving exact old/new
state, dependencies and history without mixed evidence or stale fallback.

Policy-isolation rework repeats `test_live_worker_inspection` with the prior
unconditionally bounded projection runner, then with the corrected owner runner,
on the same fixture shape. Both complete runs passed, including read cancellation
and worker retirement. These compare the policy correction, not the older
owner-route removal above:

| Observation | Before correction | After correction |
| --- | ---: | ---: |
| Reset acknowledgement during gated ticket history | 435.41 ms | 443.24 ms |
| Force-stop CLI through service exit during gated ticket history | 2094.74 ms | 2224.93 ms |
| Warm scheduled ticket IPC (three reads) | 48.24–56.14 ms, 13 Git | 47.71–52.68 ms, 13 Git |
| Warm scheduled service IPC (three reads) | 0.86–1.31 ms, 0 Git | 0.88–1.03 ms, 0 Git |

Independent reads occupy no owner observation slot in either policy run. Stop
includes shutdown, rather than only admission. No speedup is inferred. The large
workflow regression adds 220 valid ordinary tickets: its cold batch is 5,157,906
bytes. The prior query policy fails at the actual owner `_ticket_store` consumer;
the corrected owner accepts cold and warm (6/2 projection Git calls, 127.18 ms
cold full store call including fresh working proof). Cold authenticated ticket
IPC still refuses `TOO_EXPENSIVE`, without warming the cache or changing Git/SQLite
evidence; the shared warm graph is usable within the remaining query bounds.

### Cleanup screening measurement

`test_cleanup_ref_only_screening_real_git_trace` counts runtime Git launches
against real Trace2 events and instruments the separate projection runner and
workflow reads. With no candidates, discovery alone used four runtime Git
calls and no workflow reads (17 ms). With 32 non-done or missing candidates,
the rework reduced 132 runtime and 67 projection calls, with 32 working scans
(670 ms), to 11 runtime and five cold projection calls with one working scan
(58 ms). Discovery is two registration lists plus local and remote ref lists.
The single workflow sample adds registration, root and branch checks, initial
HEAD, porcelain status, branch recheck and the exact canonical ref check. The
cold projection adds commit/tree lookup, two distinct state-tree listings and
one blob batch. No rejected candidate adds a Git call or workflow scan.

The eligible trace screens one done and 32 ref-only candidates with the same
one workflow sample: 30 runtime calls (the old single-candidate trace used 26)
and five cold projection calls. Applying to the done candidate uses 110 runtime
and five projection calls with four working scans; the operation-scoped projection
is reused only while its commit and layout match. Relative to the
original 104 runtime calls, four workflow observations add four live calls
each (initial HEAD, cleanliness, branch and ref verification); removing the
duplicate candidate proof between checkout removal and ref retirement saves
ten runtime calls, including one fetch and two remote reads. The retained ref
retirement path independently proves the candidate at each actual ref deletion.

### Projection-only measurement

Run `./dev test -q -s tests/test_workflow_projection.py::test_representative_packed_history`.
The disposable SHA-1 repository contains 210 tickets across six states and six
commits, with dependency edges. `git gc --prune=now` packs the initial history;
the unrelated and workflow update commits add loose objects. The former per-ticket
graph-read baseline is retired from the test. The historical table below excludes
selected-ticket rereads, history and provenance queries and does not describe the
current object-local inspection path.
Timings below are from one local Linux run with Git 2.56.1 and Python 3.14.10;
"cold" means an empty process cache, not a flushed filesystem cache. Timings
exclude fixture setup and are illustrative; the regression asserts counts and
reuse, not elapsed-time limits.

| Observation | Elapsed | Git subprocesses | Ticket content parses |
| --- | ---: | ---: | ---: |
| Per-ticket inspection reads | 574.34 ms | 211 | 210 |
| Cold projection | 48.88 ms | 9 | 210 |
| Warm same commit | 5.51 ms | 2 | 0 |
| Unrelated commit | 5.06 ms | 2 | 0 |
| Two edited blobs and one move | 26.48 ms | 9 | 2 |

The two warm observations share the same graph and make no blob reads. The
update rebuilds the graph, reuses 208 parsed contents (including the moved
ticket), and reads the two edited blobs in one batch.

## Packaging

`./dev package` is the canonical source-tree interface for building validated
distribution artifacts using the selected interpreter and build tools. The
package graph requires a clean Git worktree and reports the source commit and
project version before building.

```sh
./dev package wheel
./dev package sdist
./dev package python
./dev package standalone
./dev package deb
./dev package arch
./dev package full-source
./dev package all
```

All successful final artifacts are published to `dist/`. Use
`--output-dir PATH` to select another output directory. It receives final
validated artifacts plus the build log and, for standalone-dependent targets,
the standalone build report; intermediate build data stays in the temporary
workspace. The default is `<selected-repository>/dist`, not the caller's
current directory. Use `--keep-work` when debugging a failed build; otherwise
the temporary graph workspace is removed. The retained workspace path is
written to the build log and printed for non-interactive runs.
The command never installs a Debian package, uses `sudo`, or publishes an
artifact.

Python artifacts are built from a temporary copy of the selected checkout's
tracked files, including pinned submodule files. Ignored checkout state such as
an older `build/` tree cannot enter the wheel, and validation compares packaged
Python modules with the selected source before downstream packages are built.

Common options follow the target for the normal command-oriented form:

```sh
./dev package deb --output-dir PATH
./dev package deb --repo PATH
./dev package deb --keep-work
```

`--repo PATH` packages that Devlegate source checkout instead of the checkout
containing `./dev`. The selected repository supplies the source HEAD, version,
`pyproject.toml`, compliance material, packaging tools, and Git identity. It
must satisfy the same clean-worktree rules as the default checkout. This is
useful for intentionally packaging another worktree or source tree.

For local dogfooding before product integration, select a ticket in the invoking
Devlegate project. Set `TICKET_ID` to the ticket's exact ID before running:

```sh
./dev package arch --ticket "$TICKET_ID"
```

`--ticket ID` also works with the other package targets. It conflicts with an
explicit `--repo`. Resolution uses committed control/execution evidence and
independent local resource-generation receipts, without fetching or opening
runtime SQLite. Stop the project service before capturing source: the command
holds a read-only absence guard during resolution and capture, and refuses an
active owner, an unretired worker, uncertain operations or ambiguous identities.

A verified live ticket worktree supplies its current files, including staged,
unstaged and non-ignored new source files. Dirty source is captured into a private
clean Git snapshot; the original worktree, index and refs are preserved. Ignored
caches are excluded. Symlinks, dirty or unavailable pinned submodules, changing
files and untracked environment/runtime paths are refused. If the worktree has
been retired, the latest independently attributable checkpoint is used. Missing
latest evidence or objects cause refusal, never substitution of product HEAD.

The selected snapshot's packaging graph, version, templates and compliance files
perform the build using the existing development Python. No installation into
the selected worktree is needed. An incompatible source graph must be updated in
the ticket source before it can be packaged.

Ticket artifacts default to the primary project checkout's
`dist/tickets/ID/<checkpoint-or-WIP-digest>/`, separate from release artifacts.
`--output-dir` overrides this destination, outside execution resources.
The retained `devlegate-TARGET-ticket-source.json` and build log record the
ticket, execution, generation, original checkpoint, WIP digest, selected toolchain
digest and artifact digests. A synthetic snapshot commit is explicitly
**build-only** development evidence, not a worker checkpoint, release-tag proof,
product integration or permission to retry/rebase. `--keep-work` also retains the
private source snapshot. This command does not upload, deploy or install packages.

### Missing historical generation identity

After worktree, branch and local receipt retirement, the newest immutable report
must contain both `workspace_head` and `resource_generation`. The generation is
the random 64-hex admission token from the independently recorded resource
intent, not a hash of the checkpoint or branch. A checkpoint SHA, ticket status,
or `Devlegate-Execution` commit trailer cannot replace that proof. Reused
checkpoints can retain an earlier execution's trailer. Missing latest proof is
an error identifying the selected execution; an older successful report is not
selected instead. Packaging errors are printed to stderr in terminals and when
redirected, without a default traceback.

Upgrading the installed runtime does not repair an old immutable report.
Do not edit reports, create replacement receipts, or disturb the ticket's real
runtime resources to make packaging succeed. For manually authorized dogfooding,
independently check the exact checkpoint object and its contents, then create an
isolated checkout outside all execution resources. For example, with `CHECKPOINT`
set to that independently verified full commit ID and `SOURCE` to a local clone
containing its objects, run these commands in a separate scratch directory:

```sh
git clone --no-hardlinks --no-checkout "$SOURCE" dogfood-source
git -C dogfood-source checkout --detach "$CHECKPOINT"
git -C dogfood-source submodule update --init --recursive
git -C dogfood-source rev-parse HEAD
git -C dogfood-source status --porcelain --untracked-files=all
/path/to/developer/checkout/dev package arch --repo "$PWD/dogfood-source"
```

Compare the full printed HEAD with the authorized checkpoint and require empty
status output before building; verify recursive submodule pins too. The package
command enforces its normal clean-source preflight. Keep build output outside
that checkout, or in its ignored output directory. This manual `--repo` package
does not prove ticket ownership and does not make `--ticket` evidence valid.

### Producer and installed-source identity

The owner records the generation intent before creating execution resources.
After worker group retirement, `runtime.py` adds that exact token to the report
before saving the `checkpointing` WAL stage. Adding `workspace_head` preserves
the token. Recovery (`recovery_workflow.py`) deserializes and replaces only the
checkpoint field; the owner verifies the token against the committed authorization
before immutable lifecycle publication, including recovered reports. At the
checkpoint/publication boundary the same guard also requires exact report and
durable-state identity, a valid durable start HEAD, the independent
worker-retirement receipt, a settled checkpoint receipt whose `before` is that
start HEAD, and a publication predecessor proved through the generation handoff
chain. Every launched generation on that chain proves its own retirement; an
unlaunched installed transfer proves its install instead. A pending publication
repeats its exact intent and marker acknowledgement intent, and its remote
branch/acknowledgement pair is classified before any pin or push. Missing or
mismatched tokens and receipts are refused, not synthesized. This applies
equally to completed, incomplete and blocked claims. Normal owner integration
and cleanup retire resources without changing the committed report.

For a suspected stale runtime, distinguish the executable used by the service
from the developer checkout: record its executable hash, `devlegate version`,
and the installed package's `BUILD-PROVENANCE.json` source commit and artifact
hashes. Compare that source commit's producer code, not just its version string,
with the checkout. A running service may still hold the previous executable
after a package upgrade; use the normal owner restart procedure for future
executions. `./dev package` itself uses the selected development interpreter and
`tools/build_distribution.py`, so installing a Debian package does not update
that command.

Attributing a missing generation token to version skew requires the producing
service's independently recorded installed-artifact identity. Neither the
current installed version nor a checkpoint trailer establishes that identity.

`--keep-work` preserves the new temporary workspace on both success and
failure. Its exact path is written to the build log and printed for
non-interactive runs. It is useful for inspecting intermediate artifacts, build
reports, and extracted validation trees. It is not a cache, and later
invocations always create a new workspace.

The ordinary workflow needs none of these options:

```sh
./dev package deb
./dev package all
```

The targets have distinct meanings:

- `wheel` and `sdist`: Python distributions built through the canonical PEP 517
  project definition. Both are metadata and payload validated.
- `python`: the wheel and sdist aggregate, including isolated pip installation
  proofs for both artifacts.
- `standalone`: a self-contained Linux distribution built from the validated
  canonical wheel, then packaged, validated, and smoke-tested.
- `deb`: a Debian-family package built from the already validated standalone
  package. It is extracted and smoke-tested; it is never installed.
- `arch`: an Arch-family x86_64 package built from the already validated
  standalone package. It is extracted and smoke-tested; it is never installed.
- `full-source`: a complete materialized repository-source archive with pinned
  source dependencies. This is different from the Python sdist.
- `all`: every distribution form above, including the Arch package, with
  dependencies built only once.

The canonical dependency flow is `wheel -> standalone -> deb` or `arch`. The Python
aggregate selects `wheel + sdist + pip proofs`; `all` selects wheel, sdist,
standalone, Debian, Arch, and full-source artifacts.

### Reinstall the local native package

Run `./dev package native-install` as your normal user from a clean, reviewed
source checkout. This opt-in command selects Debian or Arch from the native
package database's ownership of `/usr/bin/devlegate`, even if a venv shadows
that path. It requires a supported installed native package and `sudo` for
the package manager alone. It does not accept `--ticket`.

Inspect the fleet first, using the helper in the **exact target checkout**:

```sh
./dev package native-install --plan
./dev package native-install --plan --leave-offline dormant-project
./dev package native-install --plan --json > fleet-plan.json
```

Ordinary installation is silent on successful fleet preflight and proceeds
directly to installation progress and results, including the restart-inventory
location. If blocked, it reports all attributed blockers and actionable context
for affected registrations only, before any installation effects.
Explicit `--plan` prints a comparative human-readable fleet summary (alias,
disk/target schema compatibility, owner/manager, disposition), with full paths,
reader/phase, manager evidence and next actions only for blocked registrations.
Narrow terminals use labeled rows; redirected output is also readable.
No safety-critical identity is truncated. Blockers are listed together once.
Explicit `--plan --json` instead emits one JSON object with complete `projects`
and `blockers` arrays, without human text. `--json` without `--plan` is refused
before effects. Restart-inventory JSONL records are unchanged.
Plan mode reports every registration and blocker,
and exits nonzero when admission is refused. It does not build, install, stop,
start, initialize runtime state, create registry/runtime locks, or repair state.
It also works with a dirty checkout and without the build toolchain or `sudo`.
It still requires an identifiable supported installed native payload. Temporary
private copies of SQLite and its WAL are used for schema inspection so reading
does not create or alter the project's WAL index. A changing copy is unprovable;
retry after settling activity. This observation is neither a backup nor a
retirement proof. A matching schema number must additionally pass the current
runtime's schema validator. Equal display versions do not establish compatibility.
Health observation uses the selected locator and an existing noncreating lock
probe, validates ping protocol/identity, and refuses changed configuration or lock
identity. A disappearing lock never causes the observer to recreate it.

Each complete structured project record names the alias, repository, database,
observed and required schema,
reader and phase, point-in-time owner presence, manager observation, planned
disposition and next action. Unknown paths or schemas are reported as unknown,
not omitted. Manager candidates observed without matching persisted authority are
explicitly unmatched diagnostics. Missing IPC or an absent lock/database is not
proof of worker retirement, settled external effects, or an idle exact manager.
Compatible state is read with the target checkout's current validator and
supervision reader; lifecycle requests use the exact installed native executable.
No target reader decodes incompatible payloads. Complete fleet admission occurs
before automatic stops, build, and package replacement; one bad registration
does not conceal the others or cause their owners to be stopped.

`--leave-offline ALIAS` is a repeatable, exact per-registration request, not an
ignore/force switch. Unknown aliases, `@ALIAS` spelling, and requests for a
target-compatible project are refused. **The existing installed CLI interfaces
cannot supply a comprehensive read-only proof of an incompatible stopped
project's lifecycle, worker launch/containment and external-effect settlement.**
Consequently this helper currently refuses that request with the missing proof
and a bounded manual alternative. It does not interpret legacy state, use a
successful `service status`/missing IPC as retirement proof, remove a registration,
or change the old database/WAL, pending workflow, refs or WIP. An absent database
is separately reported as stopped/uninitialized but remains blocked when these
independent obligations and exact manager authority cannot be excluded. Corrupt,
partial, inaccessible, foreign or uncertain state cannot be acknowledged away.

For a cross-schema deployment:

1. Inspect all plan rows. With each project's exact admitting installation,
   settle outstanding lifecycle, launch, containment and external effects and
   gracefully stop any live owner. Require the independent retirement, lock,
   identity and exact manager/no-job proofs described above. A source-incompatible
   live or uncertain owner is never automatically stopped by native-install.
2. Preserve SQLite/WAL, WIP and immutable evidence; take a consistent SQLite
   backup. Only if separately authorized, externally prepare selected database
   state and validate it against the exact target declarations. The installer
   provides no converter, migration utility or authorization for that work.
3. Re-run the plan. A compatible externally prepared database is eligible for
   current-reader observation; an originally stopped project stays stopped.
   If old-reader proof cannot be obtained through supported interfaces, use the
   separate `./dev package arch` or `./dev package deb` build, which is independent
   of registered runtime state. Install its validated exact artifact using the
   native manager **only after independently establishing the verified quiescent
   fleet boundary**, deliberately retaining incompatible registrations offline.
   This is a separate operator-controlled installation, not an installer bypass
   flag or permission to infer settlement from workflow/resource counts.
4. Verify installed CLI/daemon artifact identity. Start only intended compatible
   projects with their existing hosting command. Require a fresh ready `ping`
   instance under the expected owner lock and, for systemd, the exact active
   loaded unit/main process with no job. Check the intended project's status and
   retained evidence before resuming scheduling. Never start incompatible or
   unverified state with the replacement runtime.

The helper records running registered services, requests graceful stops, and
builds and validates the matching package while the services drain. It checks
shutdown before running the installer, verifies the installed payload even for
a same-version reinstall, and restarts only the previously running persistent
services in their recorded hosting modes. Attached `foreground` and `once`
sessions require manual relaunch; the helper prints their commands. Observable
other-user and unregistered services require acknowledgment and are left alone.
They may keep running the old runtime. Linux process visibility is best-effort;
restricted `/proc` metadata or a different PID namespace can conceal services.

Avoid starting services, changing registrations or supervision, or running other
package operations during the update, including while the installer prompts.
The helper re-observes owners before installation but does not hold a global
lock across operator commands or the package manager. A service that has not
proved graceful shutdown is never force-stopped by this command.
These are repeated point-in-time observations, not cross-process atomicity.
Registry and owner identity, compatible disposition and manager/job observations
are checked at the existing pre-effect boundaries, including immediately before
replacement. Before each restoration the helper revalidates target compatibility,
the exact known-good installed package and the installed CLI's guarded stopped
status, then rechecks registry, database and retirement. A changed or mismatched
reader/state stays offline. A successful old-package restoration after a failed
install must satisfy these same checks; package-manager success alone is not proof.
The installed-reader command is `status --json`. A complete stopped status with
no service failure may return 1 for a scheduler `blocked` plan (for example,
retained WIP while workflow awaits review); that semantic result does not prevent
restoration. Parser/transport errors, malformed or incomplete output, service
failure diagnostics and uncertain state refuse restoration. Exit 1 alone is
never accepted as evidence, and status exit semantics are unchanged.

Every invocation rebuilds and reinstalls, including when source, version and
installed payload match. This allows deliberate repair of an installed runtime
or a damaged previous build. The validated package is atomically retained at
`dist/native-builds/<full-source-revision>/deb-amd64/<package-name>.deb` or
`dist/native-builds/<full-source-revision>/arch-x86_64/<package-name>.pkg.tar.zst`.
`--output-dir` replaces the `dist` root for both artifacts and diagnostics.
Same-revision/target builds replace that package; distinct revisions do not
collide even when their development version matches. A failed or invalid build
leaves the previous retained package intact. No existing historical or unrelated
outputs are automatically removed.

The printed `dist/native-install-*/restart-inventory.jsonl` (or the corresponding
subdirectory of `--output-dir`) records the original owners, stop and restart
attempts, exact validated artifact and retained destination. Stop logs, build logs
and stage reports remain with this per-invocation journal. Installation uses the
exact validated private staging package, independent of later publications.
Its preflight event also retains every project's planned disposition and bounded
compatibility/authority observations, including originally stopped projects.
Plan mode only prints those observations; it creates no restart inventory.
Temporary package outputs are removed after ordinary success or failure; they
are preserved at the journal's `build-output-preserved` location when installation
effects are uncertain, including interruption while the package manager may still
be using the staged package. Diagnostics alone do not retain another package copy.
On failure, a stopped persistent service
is restored only when its stop and a known-good installed executable can be
proved. If the update is interrupted, first check whether the native manager
finished and verify or repair the installed package. Then check each recorded
project's status before launching: wait for any outstanding graceful stop, do
not duplicate a live owner, and use the recorded unit or original internal
launcher for persistent restoration. Use the printed attached launch commands
for `foreground` and `once`. There is no automatic package rollback.

`./dev` exists only in the source tree and full-source material. It is not
installed as part of the normal wheel, standalone, Debian, or Arch runtime
packages.

```sh
./dev clean
```

Removes named caches, coverage output, Python caches, and build artifacts.

```sh
./dev purge
```

Runs `clean`, then removes `.venv` and other named development environments.

For contribution rules, licensing requirements, and DCO sign-off, see
[CONTRIBUTING.md](../CONTRIBUTING.md).
