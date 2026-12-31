# Cycle workspace custody and installation

See the [aggregate-candidate inventory](aggregate-candidate-work.md)
for the current formation, technical-root/disposition boundaries and measurements.
The schema-16 inventory and route samples below are historical. Cycle custody
remains in use; physical replacement installation is superseded by the
schema-19 [in-place installation contract](in-place-installation-work.md), including
its supported dependency effects, recovery and independent disposition proofs.
Current schema 21's [native preservation pins](native-pin-work.md) replace the
remaining binding pin files. Binding directories and execution hashes no longer
participate in ownership; actual Git roots and independent observations remain.

This inventory describes the native schema-16 replacement. Earlier schema-14
generation handoffs and schema-15 advanced-base refusals are historical, not live
compatibility paths. Incompatible active schemas refuse without conversion.

## Implemented authority

Fresh schema 16 retains one `resource_intent` row per `cycle_id`, recording the
first materialization intent, and one `resource_custody` row for that workspace.
`resource_admission` and the custody `pending` state no longer exist. Ordinary
execution admission only inserts `execution` and updates the existing cycle's
latest execution. It does not insert or settle workspace authorization/custody.
No topology or endpoint snapshot is written for ordinary continuation.

The immutable first-materialization token selects
`devlegate/work/<ticket>/<token>` and `work/<ticket>/<token>`. Native unique
constraints retain slot nonreuse after release. The first execution and cycle
are relationally bound; a matching name or commit cannot admit another cycle.
Older schema versions are refused, with no conversion path.

Execution permissions come from existing cycle/execution relations. Worker
admission remains execution-scoped. Independent worker/checkpoint journals live
under `bindings/<workspace-token>/<sha256(execution-id)>`; their records also
carry the exact execution ID. Reports retain distinct execution, validation and
candidate associations even when the workspace token and checkpoint are equal.
Historical attribution is read through the requested execution, not whichever
execution most recently used the workspace.

Ordinary continuation validates prior worker retirement and the applicable clean
reviewed-source or permissive retry-WIP policy without a custody transaction.
Missing source resources refuse. The open-cycle zero-delta retirement producer
and its absent-source reconstruction consumer are removed: zero delta alone
cannot retire an open cycle's workspace. The old schema's already-released
zero-delta state is not a supported active format in schema 16.

Candidate schema readers use execution/cycle membership rather than an
execution-specific resource-admission link. DONE cleanup binds the actual cycle
slot. Replaying a released DONE workspace checks exact native absence; a foreign
occupant refuses. REOPEN acquires a different slot and preserves historical
reports and independently accepted product delivery.

## Historical schema-16 installation and replay

`workspace_installation` retains an independent `attempt` primary key, the cycle
workspace FK (`generation`), exact `source_execution` FK and `checkpoint`, unique
target `execution_id`, `target`, `control`, `spec_blob` and review/operation
`origin`. The target execution is reserved before admission on active
reconciliation; reviewed continuation admits it before installation. It is not a
second workspace owner. Only actual base changes create these rows.

`candidate`, `source_removed` and `settled` record the physical installation
effects. SQL checks require a candidate before removal and removal before
settlement. Immutable identity, monotonic update and no-delete triggers retain
the operation facts. `_record_installation_intent` writes the exact reservation;
`resource_for_operation` projects it without inventing an execution admission;
`record_installation` CAS-settles only the latest operation in the open cycle.
`TransferTransaction` and `ResourceBinding.install_transfer` consume it. The
latest-attempt permission is checked before native installation effects, including
replay with an already-recorded candidate; a superseded attempt cannot mutate.

Installation retains the existing isolated A/H/B conflict computation, source
pin, leased remote pin publication, conditional workspace-ref update and exact
native worktree replacement. Source removal and candidate settlement are distinct
acknowledgements, including same-head installations. Interrupted operations observe
their actual topology rather than resetting surviving files. Conflict resolution
and forward-target supersession retain exact reviewed attribution independently
of the latest execution. Ordinary continuation never invokes this protocol.

Worker admission requires current cycle custody, the exact latest admitted
execution, and a settled, linked latest installation if one exists. Both the SQL
insert trigger and worker API enforce this; reserving or even physically settling
an active operation cannot authorize its source to launch again. A launch refused
before spawning reuses the admitted execution and settled installation; a released
isolated candidate is not prepared again. Worker/process receipts remain separate.

Checkpoint head selection uses the execution's own receipt or installation facts,
then the same-cycle prior effect producers selected relationally. It skips
unlaunched ordinary admissions and does not recursively reconstruct predecessor
custody. These historical facts describe heads; mutation still requires the
current execution or exact operation permission.

RESET, DROP and ABANDONMENT keep their exact disposal permissions and independent
pin/candidate retirement. Recovery and DROP resolve the admitted cycle slot before
native topology checks. Abandonment snapshots validate the token-qualified branch;
historical same-head reports cannot select a different execution's permission.
Packaging resolves live custody separately from immutable historical addressing,
and refuses unsettled installation even if coordinator progress is cleared.
Inspection/Change Explorer and worker channels retain exact execution identities.
Historical ACCEPT discovery selects the immutable lifecycle report first, then
checks its exact cycle-qualified source through the shared report-source boundary.
It does not infer a report's address from a ticket-only branch. Cleanup compares
reconciliation dependencies with their admitted relational workspace addresses;
historical failure projection recognizes pending retirement of any slot for that
ticket without attributing another execution's mutation permission.

Forced retry uses the already admitted binding's manager. Cleanup selects its
subject from the exact sampled token/ref/path and checks report or operation
coordinates before changing custody; equal heads do not substitute cycles.
Bounded cleanup decisions retain the sampled slot identity for selection and
cursor advancement, including multiple slots belonging to one ticket. Failed
observations report the sampled address rather than the ticket container.
An empty `work/<ticket>` directory after leaf retirement is only a container.
Without live custody, RESET and ABANDONMENT inspect its contents, registrations
and local/remote ref namespace before treating the workspace as absent. Unknown
nested occupants remain unowned and cannot authorize disposal. Pre-relation
historical report discovery remains read-only and cannot supply cleanup custody.

## Historical ordinary-route effect sample

The former unchanged/changed-H measurement rows were retired in P1-C2. The
following schema-16 samples are historical, not output of the surviving net-zero
measurement selection. Current preservation proof remains in
`test_real_reviewed_worker_preserves_workspace_and_submodule`.

This instruments the same two-prior-execution fixture as the historical
schema-14 sample in `same-base-workspaces.md`. The worker result is supplied at
the supervisor seam; separate actual-worker regressions exercise three
executions, initialized submodules, ignored artifacts and ACCEPT/DONE cleanup.
Startup and background costs are excluded from the route tables and measured
separately below. Remotes are
local disposable repositories; these timings do not establish hosted latency.
Schema-14 figures below are retained historical evidence from the identical
ordinary fixture, not a baseline rerun in this session. Schema-16 observations
include two additional read connections for the measurement's identity assertions.

| Observation | Schema 14 unchanged / changed H | Schema 16 unchanged / changed H |
| --- | ---: | ---: |
| Git commands | 319 / 339 | 308 / 328 |
| Remote read | 14 / 13 | 13 / 12 |
| Remote write | 1 / 2 | 1 / 2 |
| Local mutation (including fetch) | 9 / 10 | 9 / 10 |
| Local read | 295 / 314 | 285 / 304 |
| SQLite connections read-only:writable | 326:17 / 335:18 | 280:16 / 283:17 |
| Schema validations | 336 / 346 | 289 / 293 |
| Changed rows including triggers | 35 / 38 | 30 / 33 |
| Python fsync calls | 21 / 21 | 20 / 20 |
| Elapsed seconds | 3.112 / 3.227 | 2.246 / 2.449 |

Actual modifying Git arguments in the schema-16 sample: both routes execute
`fetch --prune origin devlegate/control` twice, `fetch --prune origin main` four
times and `add -A` twice. Both commit and push their control lifecycle once;
changed H additionally commits its technical checkpoint and creates its candidate
using `push --force-with-lease=<candidate-ref>: origin <H>:<candidate-ref>`.
Unchanged H does not push a candidate. Neither route adds/removes a worktree,
checks out/resets, updates a submodule, explicitly updates a ref, or creates
transfer metadata or independent pins. Both add the five execution-scoped
worker/checkpoint/retirement records, a report and the review ticket; changed H
also adds its worker source file. Native Git/SQLite fsyncs are not counted by
the Python fsync instrumentation.
Evidence parent directories are synced when actually created; an ordinary new
execution does not resync the already-existing workspace evidence parent.

Remote reads are `ls-remote origin <candidate-ref>` ten times for unchanged H;
changed H reads the prior candidate three times and its new candidate six times.
Both read control twice and main once. Removing fresh workspace planning for an
ordinary execution removes its remote work-branch absence observation. Remaining
candidate reads protect publication and source availability through inherited
boundaries; they are not new custody effects.

Schema-16 SQL execute verbs, unchanged/changed H: PRAGMA 925/940, SELECT 1423/1441,
BEGIN 144/146, INSERT 14/15, DELETE 2/2, WITH 5/5, UPDATE 13/15. Trace verbs:
PRAGMA 301/306, SELECT 1423/1441, BEGIN 144/146, COMMIT 21/22, INSERT 20/22,
DELETE 2/2, WITH 5/5, UPDATE 15/21, ROLLBACK 1/1. Before-trace connection setup
executes busy_timeout and foreign_keys 296/300 times each, journal_mode and
synchronous 16/17 times each. Trace callbacks include trigger effects; these
counts are not independent durable transaction counts.

Concrete remaining duplicate chains in this sample: reviewed continuation checks
product and control twice, including two product fetches; `_require_report_source`
causes eight/seven candidate endpoint pairs; `_published_report` rereads its
immutable report six/five times; `_observe_local` repeats common-dir, endpoint and
topology checks seven/nine times. Worktree lists total 15/17. These still need
responsibility/lifetime review; no generic proof cache or connection framework
has been introduced.

## Advanced-route effect sample

The same measurement now includes `advanced-base` cases, advancing the product
after the same two prior executions. That historical measurement printed actual
Git argument/count pairs by effect class and repeated predicates by call boundary,
in addition to SQL execute/trace verbs and metadata paths. Both advanced cases
retain the original cycle token and address. They create an installation attempt,
not another custody subject. The sampled source contains two technical commits;
unchanged H means the new worker adds no contribution after installation, not that
the advanced installation has no Git effect.

| Observation | Advanced unchanged / changed worker H |
| --- | ---: |
| Git commands | 875 / 876 |
| Remote read / remote write | 39:3 / 39:3 |
| Local mutation / local read | 27:806 / 28:806 |
| SQLite connections read-only:writable | 440:21 / 440:21 |
| Schema validations | 434 / 434 |
| Changed rows including triggers | 38 / 38 |
| Python fsync calls | 52 / 52 |
| Elapsed seconds | 5.949 / 6.090 |

Actual advanced remote reads in each case are `ls-remote origin` for control
(10), the old candidate (7), the cycle work branch (7), the independent recovery
pin (8), main (1), and the new candidate (6). The three writes are the leased
source-pin creation, leased installed/new-worker candidate creation, and lifecycle
control push. No remote workspace publication or ordinary custody handoff occurs.

Local modifying arguments include `fetch --prune origin devlegate/control` twice,
`fetch --prune origin main` twelve times, one isolated `init --template=
--object-format=sha1`, detached checkout, and two `cherry-pick --strategy=ort
--no-edit --allow-empty --keep-redundant-commits` operations. The isolated candidate
uses the existing disabled-hook/filter/maintenance configuration. One conditional
local source-pin create, local candidate-object fetch with `--no-tags
--no-write-fetch-head --refmap=`, exact worktree removal, expected-old workspace
`update-ref --no-deref`, worktree add, and recursive submodule initialization
perform the actual installation. Both cases then use two `add -A` calls and the
lifecycle commit; changed worker H adds its checkpoint commit. These effects
preserve the existing technical history and conditional installation semantics.

SQL execute verbs in both advanced cases: PRAGMA 1412, SELECT 2265, BEGIN 217,
INSERT 16, DELETE 2, WITH 5, UPDATE 19. Trace verbs: PRAGMA 448, SELECT 2265,
BEGIN 217, COMMIT 36, INSERT 23, DELETE 2, WITH 5, UPDATE 28, ROLLBACK 11.
As above, trace callbacks include triggers; these are not independent durable
transaction counts. Metadata includes the actual isolated transfer and source-pin
evidence, installation progress, and separate execution worker/checkpoint records.
Normal and interrupted installation/rollback/conflict tests exercise these facts
independently of the measurement seam.

The extra advanced observations include repeated `require_assignment` through
`require_before_install`, installation callbacks and final progress settlement:
each currently reobserves product/control, while source and pin checks recur
through candidate/source validation. These are concrete subsequent-slice cost
targets, especially the repeated product fetches and immutable schema/assignment
reads. This measurement is an affected-route observation, not an advanced-route
before/after speedup claim. It does not measure native Git/SQLite fsync syscalls
or hosted transport latency. The ordinary comparison
excludes fixture startup/background in both versions; wall times vary with local
load and do not establish remote performance.

Separately, a new owner object on the settled warm state used two local Git reads,
two read-only and one writable SQLite connection, three schema validations, trace
verbs PRAGMA 4 / SELECT 16 / BEGIN 2, no changed rows and no Python fsyncs. It took
0.018–0.020 seconds across these four samples. One explicit idle background cleanup
pass used 28 local reads and two remote reads, no Git mutation/write, five read-only
and one writable SQLite connection, three schema validations, trace verbs SELECT
32 / BEGIN 5 / COMMIT 4 / PRAGMA 4 / UPDATE 1, one changed row and no Python fsyncs.
It took 0.146–0.178 seconds. These are warm-state startup/idle-pass observations,
not cold installation, a whole hosted-service startup, or schema-14 comparisons.

The structural production delta removes per-execution resource admission,
predecessor resource relations, ordinary pending/release/current settlement and
open-cycle zero-delta retirement/reconstruction. Retained execution journals and
the installation operation relation cover independent worker/effect lifetimes.
Tests replace generation-switch expectations with stable custody and distinct
execution assertions; cleanup, retry, historical same-H attribution and foreign
occupancy regressions use cycle-qualified addresses and real admission facts.
