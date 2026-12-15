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

One local before/after sample on the same host and fixture shape:

| Effect | Prior physical route | Logical route (final sample) |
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
