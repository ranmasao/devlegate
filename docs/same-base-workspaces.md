# Same-base reviewed continuation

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

## Effect comparison

`./dev test -q -s
tests/test_rework_handoff.py::test_reviewed_route_effect_measurement` counts actual
owner Git launches and SQLite trace statements, plus file inventory differences.
The setup uses disposable local Git remotes, real SQLite and two ordinary reviewed
implementation commits; the measured third execution reuses unchanged H. Worker
results in this measurement are supplied at the supervisor seam. The separate
real-worker/submodule test covers process retirement, preserved checkout contents
and exact delivery for unchanged H and changed implementation.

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
observations and control publication. The command's output includes the actual
remote/ref/worktree argument lists and SQL verb counts for reproduction.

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
sample uses the command above. Both use local disposable remotes and mocked worker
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
for unchanged H or touches a recovery ref. The command prints full argument lists;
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
