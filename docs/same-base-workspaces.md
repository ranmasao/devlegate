# Same-base reviewed continuation

Historical mechanism and measurement record through schema 14. The cycle-owned
replacement is described in the [current inventory](cycle-workspace-work.md).
Generation-owner settlement and already-retired zero-delta source routes below
are no longer current schema-16 authority.

Ordinary REWORK at an unchanged effective product base continues the actual owned
checkout. It admits a new execution in the same open implementation cycle and
settles the existing `ResourceBinding.prepare_handoff` custody transition used by
explicit retry. There is no second transfer protocol or new durable relation.

## Selection and proof boundaries

The scheduler still acquires the authentic applicable REWORK decision from its
exact report/review publication, including deferral and supported specification
amendment. `reviewed_continuation.select` verifies the exact reviewed generation,
checkpoint, effective base and control admission and independent candidate/product
availability. The latest admitted resource predecessor is selected separately in
that same open cycle. Its native checkout, independent checkpoint and actual
worker retirement must agree. A matching branch name or object ID is insufficient.

`resource_intent.predecessor_generation` with no `transfer_origin` selects logical
handoff, atomically with execution admission. Pending/current custody selects
settlement/replay. Review provenance keeps its original execution, checkpoint and
feedback; it is not overwritten with the resource predecessor. Explicit retry's
existing failed-execution authorization and source policy remain distinct: its
staged, unstaged, untracked and ignored WIP can continue. Reviewed source must be
clean under the existing Git/submodule policy; unauthorized edits are preserved
and refused. Ignored artifacts that satisfy that policy remain in place.

The independently retired, released zero-delta source (H=A) with no local path,
ref or registration uses the existing exclusive fresh preparation. Its exact
review/source still applies. This is not a custody handoff from absent files.
Missing nonzero source or foreign/ambiguous topology cannot select this route.

Before launch the owner rechecks current admissible product, exact control and
retained decision, source availability, retirement and settled local custody.
Restart before or after settlement observes the same immutable admission; it
cannot duplicate admission, launch a stale assignment or replace another occupant.
An admissible forward product advance supersedes the pending attempt through the
existing advanced-base transaction. If logical handoff already settled, existing
custody plus absence of worker launch admission/WAL proves that unlaunched source;
no fabricated worker-retirement or physical-installation receipt is required.
Unsupported product/control history holds the files. Advanced-base conflict,
interrupted installation and independent source retention keep their existing
transaction and recovery semantics.

Within one uninterrupted preparation, runtime passes the actual predecessor and
the control revision it has already validated into reviewed preparation. Only a
changed observed control revision repeats disposition/descendant validation and
adoption. The shared custody settlement owns the predecessor retirement proof
(including exact absent-worker receipt recovery) and the local source observation.
Reviewed preparation supplies its exact checkpoint and clean policy; it does not
repeat those local observations ahead of settlement. Current-custody replay still
checks the exact checkpoint and current local state. Admission separately proves
the reviewed source and most recent predecessor, reusing the subject when equal;
its absent-topology classifier already validates a present source. Final pre-launch
validation remains independent: assignment freshness, authentic source availability
and settled local identity cannot be inherited across intervening preparation.

## Replaced producers and retained consumers

| Path | Current responsibility |
| --- | --- |
| `runtime.py` ordinary admission | Select logical predecessor or exclusive fresh route before effects; only advanced-base REWORK records `transfer_origin`. |
| `_prepare_execution_workspace` | Shared logical handoff for eligible reviewed continuation and retry, with separate source policies; no workspace replacement, ref update, submodule preparation or recovery export for the handoff. |
| `reviewed_continuation.py` | Reviewed-source policy and current assignment checks; forward-drift supersession using existing admission facts. No persistence writer of its own. |
| `resource_binding.py` | Existing SQLite custody settlement; explicit retry defaults retain WIP. Existing custody/worker facts also prove an unlaunched logical source for advanced-base continuation. |
| `ReworkTransfer` / `ImplementationTransfer` | Unchanged-base physical transfer is refused. Advanced-base candidate computation, pins, installation and release remain necessary. |
| `recovery_workspace.py` | Pending logical authority routes to preparation, never directly to launch; current authority still needs native identity proof. |
| `ticket_reset.py` / `clean_reset.py` | Before logical settlement, dispose only the actual retired predecessor and cancel its pending successor. After settlement, dispose the actual current owner. Reset closes that cycle; fresh requeue starts another. |
| Candidate publication, review, exact delivery | Independent immutable availability and validation attribution remain authoritative. Equal H may reuse an exact candidate, not an execution/report/verdict. A product-only source can still require a distinct candidate for subsequent validation. |

Same-base ordinary REWORK no longer produces or consumes transfer candidate
intents/release tombstones, installation effects, or local/remote recovery pin
receipts solely for handoff. Their shared implementations remain for actual
advanced-base transfers, reset/disposal retention and independent inspection/export.
Historical retained evidence is not erased or converted. DONE cleanup, DROP,
abandonment and REOPEN retain their independent operation-specific proof boundaries.
No schema migration, checkpoint squash, COW infrastructure or compatibility path
is introduced.

## Historical effect comparison

The following comparisons used the former unchanged/changed-H measurement rows,
which were retired in the P1-C2 test audit. They are historical measurements, not
output reproducible with the current measurement selection. The fixture counted
actual owner Git launches, SQLite trace statements and file inventory differences
in disposable local repositories, with supervisor-supplied worker results.
Current functional proof is
`test_real_reviewed_worker_preserves_workspace_and_submodule[same-base-False]`
and `[same-base-True]` in `tests/test_rework_handoff.py`. The measurement family
now retains only the same-base and advanced-base **net-zero** routes; see
[formation measurements](aggregate-candidate-work.md#net-zero-observations).

Historical physical-to-logical sample from initial implementation, on the same
host and fixture shape (not repeated during the consolidation below):

| Effect | Prior physical route | Initial logical route |
| --- | ---: | ---: |
| Owner Git launches | 780 | 400 |
| Worktree remove / add | 1 / 1 | 0 / 0 |
| Recovery-pin local creation / remote push | 1 / 1 | 0 / 0 |
| Candidate push for unchanged H | 0 | 0 |
| Control publication push | 1 | 1 |
| New binding pin receipts | 4 | 0 |
| Transfer intent / release files | 1 / 1 | 0 / 0 |
| Worker/checkpoint/retirement receipts | 5 | 5 |
| SQLite traced statements | 3,287 | 2,416 |
| Owner iteration elapsed | 4.867 s | 3.501 s |

The prior route's only observed explicit `update-ref` created its recovery pin;
it also removed and re-added the worktree despite unchanged H. The logical route
issued no `update-ref`, checkout/reset, submodule update or recovery-ref operation.
Both performed ordinary product/control fetches, exact remote availability
observations and control publication. The historical output included actual
remote/ref/worktree argument lists and SQL verb counts.

SQL counts include schema checks, read transactions and trigger trace callbacks,
not distinct durable mutations. Timings include instrumentation and warm fixture
state; filesystem cache, host load, object IDs and commit times vary. This is a
route comparison, not a general speedup or latency guarantee. Production adds
reviewed-source policy over existing custody and removes the unchanged-base
transfer branches; tests add real-worker preservation, logical replay/drift and
refusal/disposal coverage, replacing the obsolete same-base transfer fixture.

### Preparation consolidation sample

The same measured third-execution route was repeated before/after consolidating
preparation proofs. The before sample executed the retained checkpoint's
`runtime._prepare_execution_workspace`, `ResourceBinding.prepare_handoff` and
`reviewed_continuation` definitions, obtained with `git show HEAD:<path>` from the
retained checkpoint, in the same fixture with extended measurement instrumentation. The
disposable comparison test was removed; it added no production route. The after
sample used the former measurement rows. Both used local disposable remotes and mocked worker
results; neither samples hosted latency. No new physical-route SQL connection
measurement was taken; the historical table does not supply that information.

| Effect | Before consolidation | After consolidation |
| --- | ---: | ---: |
| Owner Git launches | 400 | 361 |
| Remote operations | 21 | 21 |
| Worktree list observations | 27 | 23 |
| Worktree add/remove, update-ref, checkout/reset, submodule update | 0 | 0 |
| Recovery-pin, transfer-intent/release files | 0 | 0 |
| New worker/checkpoint/retirement receipts | 5 | 5 |
| New report / ticket review file; removed ticket todo file | 1 / 1; 1 | 1 / 1; 1 |
| SQLite connections (read-only / writable) | 342 / 17 | 326 / 17 |
| Schema-validation calls | 352 | 336 |
| Traced statements | 2,416 | 2,310 |
| Total changed rows, including trigger effects | 35 | 35 |
| Owner iteration elapsed | 3.041 s | 2.949 s |

Both remote command sequences contain six fetches (control twice, main four
times), fourteen `ls-remote` observations (work ref once, control twice, product
once, exact candidate ten times), and one control push. Neither pushes a candidate
for unchanged H or touches a recovery ref. That measurement printed full argument lists;
the subject-specific object IDs and paths vary per fixture.

SQLite trace verb counts before/after: PRAGMA 364/348, SELECT 1782/1701,
BEGIN 195/186, COMMIT 22/22, INSERT 24/24, DELETE 2/2, WITH 5/5, UPDATE 21/21,
ROLLBACK 1/1. Trace callbacks include repeated outer statements during trigger
execution, not additional top-level writes. Instrumented `Connection.execute`
calls count INSERT 16/16, UPDATE 16/16 and DELETE 2/2. Their PRAGMA counts
(1116/1068) include setup before trace registration: `busy_timeout` and
`foreign_keys` each 359/343 times; `journal_mode` and `synchronous` each 17/17.
SELECT, BEGIN and WITH execute counts match the trace; commit/rollback use
connection methods. `total_changes` counts affected rows, not durable transactions
or independently attributed table writes. No write-volume improvement is claimed.

The removed repeats were predecessor reconstruction/retirement in reviewed
preparation, runtime's pre-settlement retirement proof, reviewed pre-settlement
local observation, same-revision disposition/descendant validation and adoption,
and the duplicate present-source local observation and retirement in selection.
The current/pending custody, final pre-launch, exact candidate availability,
publication and independent lifecycle boundaries retain their proofs. General
connection/schema-validation lifetime is outside this change. Timings are single
instrumented local samples with different commit IDs and warm-cache/host-load
variation; they establish effects, not a general speedup.

### Bound native-observation consolidation

This is a preparatory observation-cost reduction. The execution-generation custody
protocol described above still exists; cycle-owned custody has not replaced it.

`ResourceBinding._observe_local` validates native topology and constructs the
workspace, then checks recursive submodules directly. Previously it entered
`ExecutionWorkspaceManager.verify_submodules`, whose independent public boundary
validated the superproject again. No mutation or return of worker/operator
authority separates those nested calls. Independent callers of
`verify_submodules` still obtain its complete fresh superproject proof. Recursive
module checks, clean/dirty policy, logical custody, native registration, endpoint
and operation receipt checks remain in the bound observation.

The historical instrumentation also printed argument/count pairs by effect class, repeated
predicates by repository role and four production call boundaries, and Python
`os.fsync` calls by boundary. Fetch is classified as a local mutation, even though
it also reads the remote. Push is a remote write; `ls-remote` is a remote read.
The before runs used the original nested `verify_submodules` call; after runs
used the direct recursive module check, with the same two-commit fixture and
measurement instrumentation. Linux / Python 3.14.10, local disposable remotes:

| Observation | Unchanged H before / after | Changed H before / after |
| --- | ---: | ---: |
| Owner Git launches | 361 / 319 | 393 / 339 |
| Local reads | 337 / 295 | 368 / 314 |
| Local mutations, including fetch | 9 / 9 | 10 / 10 |
| Remote reads | 14 / 14 | 13 / 13 |
| Remote writes | 1 / 1 | 2 / 2 |
| Worktree list | 23 / 16 | 27 / 18 |
| Worktree add/remove, explicit update-ref, checkout/reset, submodule update | 0 / 0 | 0 / 0 |
| SQLite connections, read-only / writable | 326:17 / 326:17 | 335:18 / 335:18 |
| Schema validations | 336 / 336 | 346 / 346 |
| SQLite total changed rows, including triggers | 35 / 35 | 38 / 38 |
| Python fsync calls | 21 / 21 | 21 / 21 |
| Owner elapsed, seconds | 3.194 / 4.453 | 3.588 / 4.346 |

Each of seven/nine bound observations loses six local commands: one worktree
list; common-directory queries in both product and workspace; workspace root,
symbolic HEAD and HEAD queries. The recursive Git tree walk remains. The local
observation regression requires one topology proof and no remote/ref effect;
existing real-submodule refusal tests still require dirty/wrong-HEAD rejection.

Both cases retain `fetch --prune origin devlegate/control` twice and
`fetch --prune origin main` four times. Both stage twice and commit/push the
control lifecycle once. Changed H additionally commits its technical checkpoint
and creates its immutable candidate using an absent-ref lease. Unchanged H reuses
the independently attributed existing candidate without a candidate push. There
are no new pins or transfer files. Both add the five worker/checkpoint/retirement
receipts, one report and the review ticket, removing the todo ticket. Changed H
also adds its worker source file. Native Git administration outside this file
inventory is not a filesystem write-volume measurement.

SQL execute verbs (identical before/after) for unchanged/changed H are PRAGMA
1068/1101, SELECT 1701/1751, BEGIN 186/192, INSERT 16/17, DELETE 2/2, WITH 5/5,
UPDATE 16/18. Trace counts are PRAGMA 348/359, SELECT 1701/1751, BEGIN 186/192,
COMMIT 22/23, INSERT 24/26, DELETE 2/2, WITH 5/5, UPDATE 21/27, ROLLBACK 1/1.
Before-trace connection setup still performs `busy_timeout` and `foreign_keys`
343/353 times each, `journal_mode=WAL` and `synchronous=FULL` 17/18 times each.
The fsync counter covers Python calls only, excluding native SQLite/Git fsyncs.
No durable-write or remote-effect reduction is claimed for this consolidation.

The fixture initializes the owner and completes its first two executions before
instrumentation. Startup/background costs are excluded, not measured separately.
The worker result is supplied at the supervisor seam; separate actual-worker
tests cover process/submodule preservation and delivery. The after sample ran
alongside focused tests, unlike the before sample. These elapsed values do not
support a latency comparison. Local-remote transport and instrumentation also
do not establish hosted latency.

Concrete remaining repeated chains include:

- `reviewed_continuation.require_assignment` observes product twice before launch,
  including two of the four product fetches; it rechecks control twice. These are
  separate preparation/final-launch boundaries in the existing protocol.
- `checkpoint_candidate.require_available` observes the same unchanged-H candidate
  ten times. Eight calls through `_require_report_source` also repeat its two
  endpoint queries. Changed H observes its source three times and its new candidate
  six times (two publication observations plus four availability observations).
- `_published_report` rereads the same immutable report through `retained_report`
  six/five times, each using `cat-file -e`, `-t` and `-p`.
- `_observe_local` still validates common directory and both endpoints seven/nine
  times at distinct caller boundaries. General connection/schema checks remain
  the counts shown above.

These are attributed observations for subsequent responsibility/lifetime work,
not permission to remove independent candidate, publication or launch gates.

### Execution/installation fact separation sample

The preceding SQL measurements predate schema 14. Repeating those former rows
after moving worker admission and installation effects out of custody produced
319/339 Git calls for unchanged/changed H, with the same effect groups, six
fetches, no worktree add/remove or explicit ref effects, and 21 Python fsyncs.
Elapsed was 3.112/3.227 s, with the same local-remote/instrumentation limitations.
Connections remained 326:17 / 335:18 read-only:writable; schema validations
remained 336/346; row changes including triggers remained 35/38. SQL execute verbs
were SELECT 1701/1751, INSERT 17/18 and UPDATE 15/17; other execute verbs and setup
pragmas were unchanged. Trace INSERT was 26/28 and UPDATE 19/25; other trace verbs
were unchanged. The worker admission now inserts an
immutable execution row instead of updating custody. This sample establishes no
remote/modifying-effect reduction and is not a completed cycle-custody comparison:
ordinary predecessor generation admission and settlement are still live.
