# Aggregate candidate formation — implementation WIP

This is a transitional implementation inventory, not completed acceptance or an
upgrade procedure. Fresh operational databases now use schema 17; schema 16 is
not converted. The schema-16 route measurements in `cycle-workspace-work.md` are
historical. The current formation boundary deliberately holds after an actual
advanced installation until technical START retention is implemented.

## Formation and evidence

`checkpoint_formation.form` is the formation producer called by ordinary
completion, checkpoint replay and forced retry. It stages with ordinary `add -A`
in the existing cycle workspace. A genuinely changed aggregate is committed by
ordinary `commit -m` after an expected-old `update-ref --no-deref` positions only
the cycle branch at admitted A. There is no checkout, reset, clean, temporary
index, copied workspace, `commit-tree`, hook override or signing override in this
formation path. The isolated advanced-transfer implementation remains separate.

The immutable worker start receipt still records START. It is not the aggregate
base. A settled nonempty result has one parent A; an aggregate equal to A returns
A without invoking commit. Eligible unchanged reviewed candidates retain H.
Candidate create/reuse/product-source and distinct execution/report associations
remain in their existing owner relations. A technical installation SHA alone
does not pass the retained-review eligibility predicate.

`checkpoint_formation` stores scalar execution FK, START, A, pre-staging index
tree, exact intended message and purpose; staging records the normalized source
tree and exact ref target. Commit admission, native return code/stderr and the
settled result tree/HEAD are separate transactional boundaries. These are local
formation evidence, not publication source authority. `execution_source` and
`candidate` remain that authority. Tree hashes are not universal raw snapshots
or permanent object pins.

The owner writes through its existing state-write lock and revision CAS. SQL
retains identity, native return evidence and terminal results; admission requires
the latest execution, exact admitted base and worker admission. Incomplete
formation refuses replay before further Git effects, even with unchanged HEAD.
A settled acknowledgement can be replayed without invoking commit again.
Nonzero native returns and inconsistent successful commits are held; files,
index and actual commits remain intact. Post-hook normalization may change the
committed tree, provided the resulting index/tree/native workspace agree.

## Removed and retained producer/consumer inventory

| Boundary | Removed | Retained/replacement |
| --- | --- | --- |
| Ordinary completion | `ExecutionWorkspaceManager.checkpoint`, checkpoint JSON intent/receipt producer | `_form_checkpoint` calls the one native aggregate producer; relational owner progress |
| Replay | START-child/range inference and unchanged-HEAD permission to rerun commit | Same formation producer; incomplete admission holds; completed native acknowledgement is read |
| Forced retry | Separate force-checkpoint JSON operation | Same formation producer with force purpose; existing exact force-retry pin protocol remains |
| Resource result/head | Checkpoint/force-checkpoint/rewrite/rollback receipt selection | Exact execution formation row, then actual installation and chronological source relations |
| Worker custody | No worker proof retired | Worker admission, start, identity, retirement and exclusive current cycle permission remain independent |
| DROP | START-parent/range proof | Exact settled formation result, START receipt and existing disposal authority |
| Candidate publication/delivery | No new alternate publication authority | Existing create/reuse/product-source, independent accepted delivery, leases and retirement relations |
| Change Explorer | Commit trailer as source authority, product ancestry as checkpoint order, unique-SHA namespace restriction | Report publication order plus supplied retained source relations; consecutive equal-H reports coalesce; genuine later return to A is a checkpoint |
| Live/source/packaging | No raw snapshot authority added | Native files/index and existing attributed historical source route; primary packaging fixture now uses real formation |
| Advanced transfer | No aggregate transfer implementation | Existing sequential A..H source/target protocol; a single aggregate source was exercised before the retention hold described below |
| Cleanup/roots | No archive of all technical commits introduced | Existing immutable candidate roots and operation pins remain; technical installation START retention is unfinished |

`ResourceBinding.require_local` passes its already-read typed formation to head
selection, rather than issuing another identical query in that uninterrupted
path. Fresh external workspace/endpoint observations and CAS remain. This is not
a generic proof cache or connection/persistence rewrite.

## Ordinary route measurements

Fresh baseline was captured before edits with the existing schema-16 fixture:

```sh
./dev test tests/test_rework_handoff.py::test_reviewed_route_effect_measurement -q -s --tb=short
```

The final same-base WIP sample uses the same instrumentation and fixture shape:

```sh
./dev test tests/test_rework_handoff.py::test_reviewed_route_effect_measurement -q -s --tb=short -k same-base
```

The fixture supplies worker results at the supervisor seam; Git, SQLite,
publication and lifecycle effects are real. Instrumentation counts actual owner
Git launches, SQLite Python execute calls, traced SQL (including triggers),
connection/schema work and Python fsyncs. It excludes Git's internal subprocesses
and native Git/SQLite fsync syscalls. Remotes are local disposable repositories.
The final sample ran concurrently with focused tests, so elapsed values are
observations under different load, not a performance improvement claim.

| Metric | Baseline unchanged / changed | WIP unchanged / changed |
| --- | ---: | ---: |
| Git commands | 308 / 328 | 307 / 340 |
| Remote read | 13 / 12 | 13 / 12 |
| Remote write | 1 / 2 | 1 / 2 |
| Local mutation (including fetch/write-tree) | 9 / 10 | 11 / 14 |
| Local read | 285 / 304 | 282 / 312 |
| SQLite connections read-only:writable | 280:16 / 283:17 | 302:19 / 310:22 |
| Schema validations | 289 / 293 | 314 / 325 |
| Changed rows including triggers | 30 / 33 | 36 / 43 |
| Python fsync | 20 / 20 | 16 / 16 |
| Elapsed seconds | 2.199 / 3.110 | 4.130 / 5.365 |

Actual Git arguments, with dynamic immutable IDs shown as A/START/H and exact
cycle-qualified refs as `<work-ref>`/`<candidate-ref>`:

- Remote reads: `ls-remote origin <prior-candidate-ref>` 10 times for unchanged;
  changed reads the prior ref three times and its new ref six times. Both read
  `refs/heads/devlegate/control` twice and `refs/heads/main` once.
- Remote writes: both execute `push origin HEAD:refs/heads/devlegate/control`.
  Changed also executes
  `push --force-with-lease=<candidate-ref>: origin H:<candidate-ref>` once.
- Local modifications: both execute `fetch --prune origin devlegate/control`
  twice, `fetch --prune origin main` four times and `add -A` twice. WIP additionally
  executes `write-tree` twice/three times. Changed positions the cycle ref once
  with `update-ref --no-deref <work-ref> A START` and commits the aggregate once;
  both commit the control lifecycle once. Normal checkpoint/lifecycle messages
  retain their execution trailer. Unchanged invokes no product commit/push.
- Local reads include source/control exact objects and history, current topology,
  branch/status/endpoint observations, base/start/result tree identities and the
  actual result's `rev-list --parents -n 1 HEAD`. The reproducible fixture prints
  every argument/count pair grouped by effect and repeated predicate boundary.
- Neither ordinary case adds/removes a worktree, checks out/resets, updates a
  submodule, creates transfer metadata or creates independent pins. New metadata
  consists of the worker intent/receipt/retirement, immutable report and review
  ticket; changed also adds `third.txt`. The former checkpoint JSON pair is gone.

Increased modifying effects are explicit tree materialization, the conditional
cycle ref transaction, and owner transactions for intent/staging/native
return/settlement. These have not yet been reduced to a satisfactory final cost
boundary. Candidate availability still causes repeated endpoint pairs (8/7);
immutable prior reports are reread 6/5 times; local resource topology is reobserved
7/9 times. Reviewed continuation still observes product/control twice and fetches
product twice. Those nested duplicate chains remain unfinished cost work.

WIP SQL execute verbs, unchanged/changed: PRAGMA 1009/1051, SELECT 1531/1587,
BEGIN 146/152, INSERT 15/16, DELETE 2/2, WITH 5/5, UPDATE 18/24. Trace verbs:
PRAGMA 329/343, SELECT 1531/1587, BEGIN 146/152, COMMIT 24/27, INSERT 22/24,
DELETE 2/2, WITH 5/5, UPDATE 22/34, ROLLBACK 1/1. Before-trace connection setup
executes busy_timeout and foreign_keys 321/332 times each, journal_mode and
synchronous 19/22 times each. These include fixture identity assertions and are
not independent durable transaction counts.

Warm startup is separate: two local Git reads, two read-only/one writable SQLite
connections, three schema validations, trace PRAGMA 4 / SELECT 16 / BEGIN 2, no
changed rows or Python fsyncs; final elapsed 0.018–0.020 seconds. One background
cleanup pass uses 28 local reads/two remote reads, no Git mutation/write, five
read-only/one writable connections, three validations, trace SELECT 32 / BEGIN 5 /
COMMIT 4 / PRAGMA 4 / UPDATE 1, one changed row and no Python fsyncs; final elapsed
0.235–0.249 seconds. Fixture startup is excluded from continuation tables.

## Advanced observations and unfinished boundaries

The fresh baseline advanced unchanged/changed sample used 875/876 Git commands,
39 remote reads, three remote writes, 27/28 local mutations, 806 local reads,
440:21 read-only:writable SQLite connections, 434 schema validations, 38 changed
rows, 52 Python fsyncs and 5.773/5.809 seconds. It replayed two technical commits.

An exploratory aggregate implementation before the technical-root hold consumed
one aggregate with the unchanged sequential transfer protocol. Both advanced
samples used 862 Git commands (39 remote reads, three writes, 31 mutations, 789
local reads), 482:26 SQLite connections, 481 validations, 48 changed rows, 48
Python fsyncs and 6.837/6.676 seconds. The extra checkpoint after installation was
an ordinary, policy-honoring aggregate commit, including for no worker edits.
Active-transfer interruption/restart tests also passed at that intermediate
state. These are **not final advanced-route validation**: the implicit retention
formerly supplied by the technical parent chain still needs replacement. The
current pre-staging hold keeps the installation ref/files/index intact instead.

Before removing that TODO, trace every live technical START consumer, preserve
only independently needed roots through formation/forced retry and release them
at their last consumer. Complete the existing explicit reset/discard boundary
for held results; currently a held/uncertain formation has no automatic retry or
invented successful outcome. Finish adapting lower-level fixtures that still
manufacture checkpoint JSON operations, especially candidate-owner, resource,
cleanup and recovery fixtures, and exercise force retry, DROP, RESET, abandonment,
manual conflict resolution and cleanup through actual affected paths. The source
packaging fixtures now use separate actual admissions and native aggregate
formation, including subsequent staged-mode, real-wheel and submodule cases.
SQL formation atomicity/refusal tests and the whole assignment's final
focused validation are also outstanding.
