# Aggregate candidate formation

Aggregate formation introduced schema 17, followed by schema 18 for
[aggregate transfer computation](implementation-transfer.md). Current fresh
schema 21 also replaces its technical START pin's file protocol with
[native preservation facts](native-pin-work.md). Older schemas are not converted.
Follow the quiescent upgrade boundary in `DEVELOPMENT.md`.
The route measurements below are historical formation-cut evidence.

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
| Advanced transfer | Sequential A..H protocol subsequently retired | Current single-aggregate computation consumes the exact A/H; installation remains independently attributed; see [transfer](implementation-transfer.md) |
| Cleanup/roots | Implicit technical START ancestry | Existing immutable candidate roots and operation pins; exact local installation START pin through formation or explicit disposal |

`ResourceBinding.require_local` passes its already-read typed formation to head
selection, rather than issuing another identical query in that uninterrupted
path. Fresh external workspace/endpoint observations and CAS remain. This is not
a generic proof cache or connection/persistence rewrite.

## Historical ordinary route measurements

These are the schema-16 baseline and formation-cut samples from the former
unchanged/changed-H rows. Those measurement rows were retired by P1-C2; the
tables below retain their original meaning, including columns called “current”
at that historical cut. They are not current reproduction instructions.

The fixture supplies worker results at the supervisor seam; Git, SQLite,
publication and lifecycle effects are real. Instrumentation counts actual owner
Git launches, SQLite Python execute calls, traced SQL (including triggers),
connection/schema work and Python fsyncs. It excludes Git's internal subprocesses
and native Git/SQLite fsync syscalls. Remotes are local disposable repositories.
The original baseline was captured before the retained implementation, not rerun
during this resume. Its aggregate totals below are retained historical evidence;
no fresh old-runtime comparison or latency improvement is claimed. Current samples
ran serially, separately from the other focused tests. Host load still differs.

| Metric | Baseline unchanged / changed | Current unchanged / changed |
| --- | ---: | ---: |
| Git commands | 308 / 328 | 291 / 330 |
| Remote read | 13 / 12 | 10 / 11 |
| Remote write | 1 / 2 | 1 / 2 |
| Local mutation (including fetch/write-tree) | 9 / 10 | 11 / 14 |
| Local read | 285 / 304 | 269 / 303 |
| SQLite connections read-only:writable | 280:16 / 283:17 | 301:19 / 312:22 |
| Schema validations | 289 / 293 | 313 / 327 |
| Changed rows including triggers | 30 / 33 | 36 / 43 |
| Python fsync | 20 / 20 | 16 / 16 |
| Elapsed seconds | 2.199 / 3.110 | 2.529 / 3.448 |

Actual Git arguments, with dynamic immutable IDs shown as A/START/H and exact
cycle-qualified refs as `<work-ref>`/`<candidate-ref>`:

- Remote reads: `ls-remote origin <prior-candidate-ref>` seven times for unchanged;
  changed reads the prior ref three times and its new ref five times. Both read
  `refs/heads/devlegate/control` twice and `refs/heads/main` once.
- Remote writes: both execute `push origin HEAD:refs/heads/devlegate/control`.
  Changed also executes
  `push --force-with-lease=<candidate-ref>: origin H:<candidate-ref>` once.
- Local modifications: both execute `fetch --prune origin devlegate/control`
  twice, `fetch --prune origin main` four times and `add -A` twice. Formation also
  executes `write-tree` twice/three times. Changed positions the cycle ref once
  with `update-ref --no-deref <work-ref> A START` and commits the aggregate once;
  both commit the control lifecycle once. Normal checkpoint/lifecycle messages
  retain their execution trailer. Unchanged invokes no product commit/push.
- Local reads include source/control exact objects and history, current topology,
  branch/status/endpoint observations, base/start/result tree identities and the
  actual result's `rev-list --parents -n 1 HEAD`. The historical fixture printed
  every argument/count pair grouped by effect and repeated predicate boundary.
- Neither ordinary case adds/removes a worktree, checks out/resets, updates a
  submodule, creates transfer metadata or creates independent pins. New metadata
  consists of the worker intent/receipt/retirement, immutable report and review
  ticket; changed also adds `third.txt`. The former checkpoint JSON pair is gone.

Increased modifying effects are explicit tree materialization, the conditional
cycle ref transaction, and owner transactions for intent/staging/native
return/settlement. The final publication step no longer repeats availability just
proved by publish/reuse/product-source; reuse validates the prior report locator
without another nested remote read, and consumes its just-proved candidate row.
Historical source classification reads native attribution before requiring
candidate authority. Remaining repeated endpoint/resource, source/report and
topology checks include independent continuation admission, worker launch,
post-worker formation, publication effects and lifecycle boundaries. Product
fetches also bracket preparation and execution admission. Their broad owner and
connection restructuring remains outside this formation slice. This change
reduces ordinary Git reads, but does **not** establish overall operational savings:
changed-H Git, SQL connections, schema checks and modifying effects increase.

Current SQL execute verbs, unchanged/changed: PRAGMA 1006/1057, SELECT 1521/1593,
BEGIN 143/151, INSERT 15/16, DELETE 2/2, WITH 5/5, UPDATE 18/24. Trace verbs:
PRAGMA 328/345, SELECT 1521/1593, BEGIN 143/151, COMMIT 24/27, INSERT 22/24,
DELETE 2/2, WITH 5/5, UPDATE 22/34, ROLLBACK 1/1. Before-trace connection setup
executes busy_timeout and foreign_keys 320/334 times each, journal_mode and
synchronous 19/22 times each. These include fixture identity assertions and are
not independent durable transaction counts.

Warm startup is separate: two local Git reads, two read-only/one writable SQLite
connections, three schema validations, trace PRAGMA 4 / SELECT 16 / BEGIN 2, no
changed rows or Python fsyncs; current elapsed 0.018–0.021 seconds. One background
cleanup pass uses 28 local reads/two remote reads, no Git mutation/write, five
read-only/one writable connections, three validations, trace SELECT 32 / BEGIN 5 /
COMMIT 4 / PRAGMA 4 / UPDATE 1, one changed row and no Python fsyncs; final elapsed
0.155–0.452 seconds. Fixture startup is excluded from continuation tables.

## Advanced observations and retained technical sources

The fresh baseline advanced unchanged/changed sample used 875/876 Git commands,
39 remote reads, three remote writes, 27/28 local mutations, 806 local reads,
440:21 read-only:writable SQLite connections, 434 schema validations, 38 changed
rows, 52 Python fsyncs and 5.773/5.809 seconds. It replayed two technical commits.

Current advanced unchanged/changed samples each use 872 Git commands: 38 remote
reads, three writes, 33 local mutations and 798 local reads. SQLite uses 472:26
read-only:writable connections, 471 schema validations and 48 changed rows;
Python fsync is 55, elapsed 5.919/5.597 s. SQL execute verbs are PRAGMA 1538,
SELECT 2443, BEGIN 228, INSERT 17, DELETE 2, WITH 5, UPDATE 28. Trace adds
COMMIT 41, INSERT 25, UPDATE 41, ROLLBACK 11, with PRAGMA 490 and other verbs
as executed. Before-trace pragmas follow the same per-connection accounting.

Advanced arguments add the existing isolated transfer's constrained `init`,
detached `checkout`, one `cherry-pick --strategy=ort --no-edit --allow-empty
--keep-redundant-commits H`, and local fetch of its installed result C. Those
technical commands retain the transfer's existing hook/signing isolation; they
are not candidate formation. Current aggregate input replaces two replayed
technical commits with one. Installation retains its existing `worktree remove
--force`, expected-old cycle `update-ref`, `worktree add` and recursive submodule
initialization. It is not generalized in-place installation.

Remote arguments are `ls-remote origin`: control (10), prior candidate (7), cycle
work ref (7), workspace recovery pin (8), main (1), new candidate (5). Writes are
create-only leased workspace-evidence push, create-only leased candidate push,
and control push. Local fetches are control (2), main (12), installed C (1).
Formation adds `write-tree` (3), `add -A` (one; the other is control lifecycle),
normal `commit -m` (one; plus control lifecycle), and expected-old cycle ref
positioning at A. The additional exact local root is
`update-ref --no-deref refs/devlegate/recovery/installation/T/E C 000…`; it is
conditionally deleted with `update-ref --no-deref -d <installation-ref> C`.
The existing pin intent/local receipt adds seven Python fsyncs, no remote write.
No ordinary candidate/tree receives such a root. The fixture prints every local
read argument/count and its caller boundary, along with added/removed metadata.

After installation scratch is released, cycle HEAD still roots C through worker
execution and formation admission. Formation creates the operation-local pin
before staging or positioning the cycle ref. Its consumers are staging's START
tree comparison and uncertain formation disposition. Completed formation consumes
START only as immutable identity; subsequent report, candidate and retirement
checks do not dereference C. The pin is then conditionally retired. Held rows keep
it until exact RESET disposal removes the worktree and cycle ref. Pin receipts
remain independently attributable evidence, not perpetual object roots. Tests
observe C in `rev-list --all` after ref positioning, without reflog or scratch
reachability. Published H retains its independent immutable candidate root.

Force retry after an installed worker loss records the independently observed
worker retirement before the same formation boundary. The completed force result
has its existing separate force-retry pin and successor admission; it is not a
review result or candidate reuse. A changed ticket does not inherit stale REWORK
authorization. Worker revisions can include this exact pinned source, just as
they include independently pinned displaced reconciliation work.

RESET observes held native HEAD/index/files under current retiring custody,
retirement and settled-operation checks. A lost commit return or a durable return
interrupted before final observation may be discarded only with exact admitted
parent/message/source-tree attribution; returncode alone grants no permission. Foreign or
unattributable HEAD refuses. It neither settles an uncertain row as successful
nor runs hooks again. Existing reset WAL, native lock/submodule/occupancy checks
and expected-old deletion govern disposal and replay. Completed replay also
requires identical purpose/message, START and A. SQL rejects missing native
return evidence, nonzero successful completion, nonmonotonic progress, changed
identity and settlement without current permission; owner transaction failures
roll back coordinator and formation progress together.

Real ordinary-hook regressions interrupt after recording the native `returned`
row, before observing HEAD/tree or recording completion. Restart holds without
publication or another hook invocation. Exact attributable results permit explicit
RESET; hook-changed source trees and foreign messages preserve HEAD, index and
files. This disposition correction adds no ordinary-path Git or SQLite effects;
the existing bounded attribution reads now also apply at the durable-return cut.

A local installation pin whose creation return/receipt was lost can be disposed
only by settling its existing exact pin intent and native root before conditional
deletion. An absent root is not recreated. Lost return from a refusing ordinary
hook leaves HEAD=A and commit admission uncertain; tests prove restart holds,
the hook runs once, and explicit RESET disposes without inferring nonexecution.

Report-only lifecycle entries are classified using retained publication and
execution-source relations. A disconnected report can have a real candidate;
source-less historical zero-delta reports are skipped, and independently pinned
displaced reconciliation sources remain checkpoints. Missing required source
authority refuses the namespace. Real worker-channel tests cover zero-delta
drift and advanced report-only reconciliation; consecutive identical states
coalesce, and a genuine return to A retains its historical position.

## Net-zero observations

The surviving measurement routes can be run with:

```sh
./dev test -q -s \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[same-base-net-zero]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-net-zero]'
```

The figures below remain historical formation-cut samples, not promised current
counts or timings. Functional formation, held hooks and replay are independently
covered by `tests/test_aggregate_formation.py`.

The same measurement fixture additionally deletes staged `first.txt` and
unstaged `second.txt`, returning the aggregate to A. Those worker-side Git calls
are test setup, excluded from owner counts. Both ordinary and advanced net-zero
results use H=A without a product commit, hook invocation or candidate push.
The advanced case still performs its existing installation before the worker.
Startup/background costs have the same counts as above and no modifying Git
effect. Ordinary/advanced net-zero measured 290/832 Git calls (remote read 10/37,
write 1/2, local mutation 12/31, local read 267/762), 279:19 / 439:23 SQLite
connections, 291/435 schema validations, 36/41 changed rows and 16/55 Python
fsyncs; elapsed 2.939/5.876 s. Ordinary SQL execute verbs: PRAGMA 940, SELECT
1425, BEGIN 139, INSERT 15, DELETE 2, WITH 5, UPDATE 18. Trace: PRAGMA 306,
SELECT 1425, BEGIN 139, COMMIT 24, INSERT 22, DELETE 2, WITH 5, UPDATE 22,
ROLLBACK 1. Advanced execute: PRAGMA 1421, SELECT 2269, BEGIN 216, INSERT 16,
DELETE 2, WITH 5, UPDATE 22. Trace: PRAGMA 451, SELECT 2269, BEGIN 216,
COMMIT 38, INSERT 23, DELETE 2, WITH 5, UPDATE 29, ROLLBACK 11.

Ordinary net-zero arguments are control/main fetches (2/4), `write-tree` (2),
`add -A` (2), cycle ref CAS START→A (1), control lifecycle commit/push (1 each).
Reads are prior candidate (3), control (2), main (5). Advanced net-zero has the
advanced installation arguments above, two rather than three `write-tree`s,
no product commit/push, and main reads (5) instead of (1). Metadata gains worker
admission/retirement, immutable report/review and advanced installation/pin
receipts; source deletes first/second, not ignored artifacts or environment.
The maintained fixture prints every argument group for reproduction. Hook
refusal/signing failure and uncertain commit observations are separate safety
regressions, not included in ordinary performance totals.
