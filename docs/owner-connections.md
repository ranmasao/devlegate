# Bounded owner connections

The current 0.5.8 source uses schema 24. The earlier O00/schema-23 audit and
prototype are historical motivation, not an implementation or cost contract.

## Lifetime and authority

`SQLiteRuntimeStore.owner_session()` retains a real SQLite connection on the
calling thread for a bounded operation. `run_iteration`, operator admission and
dispatch, RESET admission/advance, state saves and forced lifecycle saves enter
this scope. Nested operations on that thread share the scope. The existing
state-write and operator gates still determine admission; a session grants no
owner, revision, worker, Git or resource permission.

The engine explicitly supplies its existing store through the workspace manager
capability to `ResourceBinding`. Binding verifies the expected project database
path before using that store. Standalone managers construct their independent
store as before. Native store helpers receive the acquired raw connection;
there is no connection proxy, path registry, pool or retained row projection.

Explicit writer admission initializes a fresh owner database or validates the
existing complete schema, including triggers. Read-first admission opens in
`mode=ro` and validates without initialization; missing, version-0 and incompatible
databases refuse unchanged. A later explicit writer closes that read-only handle
and reopens/revalidates the same physical database with write authority. A
retained connection bypasses subsequent full DDL
comparisons, not native constraints or owner CAS. Each acquisition checks physical
database identity and refuses a replaced/missing database or an unfinished
transaction. A lost or failed commit still grants no effect permission through
the existing engine uncertainty policy. No schema conversion is introduced.

Helpers retain their existing transaction boundaries. Reads on the retained
handle enforce `query_only`, start their own snapshots where required, and roll
them back at method exit. Writers commit before returning, roll back exceptions,
and refuse an unexplained open transaction on normal return. Each borrow owns
its outcome explicitly (scoped release or a helper-local exceptional-exit flag);
an unrelated surrounding exception handler cannot hide a normal-return leak. A leaked writer
transaction poisons the scope. The handle closes on every scope exit.

Worker supervision suspends the scope and physically closes its handle before
launch/wait. Callbacks can use independent short mutation scopes; returning from
supervision restores the outer scope's identity, then physically reopens and
revalidates before further SQL. There is no retained owner handle across worker
lifetime or polling sleep. Connections can span Git/OS/provider observations in
a bounded owner pass; transactions cannot. Existing explicit native transaction
scopes remain local to their SQL effects.

Constructor/startup reads precede owner admission and remain independent. Other
threads (including authorized force ingress) use separate thread-local scopes
and actual connections under the existing gates. External inspection, published
status, receipt observations, telemetry, registry and distinct databases keep
their independent connections. External read-only handles still use `mode=ro`,
never initialize missing stores, and retain their existing snapshot boundaries;
they do not join an owner's write transaction.

## Exact owner revision writes

Ordinary saves and native admission, return, delivery, review, candidate and
formation writes supply the exact owner-observed revision to the SQLite write
transaction. The bounded session retains that revision with a reference to the
engine's existing state object, not another decoded row or an immutable-fact
cache. A successful coordinator commit advances the binding; status and other
read-only samples never advance it. The transaction still checks revision,
closed cycle and each native operation's current custody/identity conditions.
The duplicate pre-save `open_cycle` and native coordinator observations are gone.

Session entry or physical reopen reconciles the owner against a current snapshot.
The comparison accepts only its exact committed coordinator (with native worker
identity/stall fields excluded by the existing persistence representation) or
the exact native projection loaded on admission. Native worker facts can project
a different stage without rewriting the coordinator; arbitrary payload changes
cannot pass this comparison. Cleanup updates are supplied as save fields instead
of modifying owner state before commit.

Authorized cross-thread force writes still serialize through the existing state
gate and use their own session. They replace the engine state object, requiring
the interrupted owner pass to reconcile that exact new observation before its
next write. No stale-revision refresh/retry is performed. Closing, suspending or
reopening a handle discards its revision binding, as does a failed write. An
uncertain write retains the engine's restart requirement. An exact closed-cycle
reactivation refusal is rolled back and reported without making later ordinary
recovery uncertain.

### Revision-write diagnostic comparison

The existing profiler commands below reproduce the current call-phase SQL
observations. The baseline uses the four admitted owner save/native retention
methods in memory against unchanged SQLite SQL paths; it matches the prior
connection-retention samples below. It is not a schema-23 prototype comparison.

| Witness | SELECTs before → after | COMMITs | Opens | Schema validations |
| --- | ---: | ---: | ---: | ---: |
| Completed worker/checkpoint/review | 604 → 541 | 29 → 29 | 6 → 6 | 6 → 6 |
| Worker plus exact acceptance | 939 → 836 | 53 → 53 | 8 → 8 | 8 → 8 |

An independent direct-`execute` counter around `run_iteration` measured the fresh
execution at 596 → 533 SELECTs, 18 → 18 coordinator writes and 51 → 51 total DML
statements. Its separate acceptance iteration measured 335 → 295 SELECTs,
14 → 14 coordinator writes and 35 → 35 total DML statements. Schema validation
counts within those iterations remained four and two, respectively. SQL outside
the iteration accounts for the different call-phase totals. These are operation
counts, not elapsed-time or physical-sync guarantees. The disposable direct
counter and omitted-guard probes are not retained tools or test-count oracles.

```sh
./dev test -q -s -p tools.sqlite_profile tests/test_control_recovery.py::test_completed_worker_is_checkpointed_published_and_submitted_to_review
./dev test -q -s -p tools.sqlite_profile tests/test_control_cross_layer.py::test_accepted_ticket_is_fast_forward_integrated_and_completed
```

The ordinary-save regression interleaves a real SQLite revision change between
owner observation and commit, both with changed payload and equal payload. It
requires refusal, preserved newer data, read-only observation isolation and
reopen before another save. The existing closed-cycle recovery witness now
asserts the transaction's diagnostic. Omitting either transactional revision
guard or closed-cycle guard in an in-memory negative control makes the
corresponding witnesses fail with a missing expected refusal. Existing force,
RESET, IPC, worker-return and reopen witnesses retain their separate boundaries.

## Historical connection-retention diagnostic measurements

These are in-process `sqlite3.connect` calls, actual full runtime schema
validations, traced SELECT statements and transaction COMMIT statements. They
cover the pytest **call phase**, including inline setup/reopen and independent
test observations, but exclude fixture setup and SQL in separate Python
processes. They are diagnostic measurements, not historical-target assertions,
latency promises or a claim about storage-device sync counts.

| Existing witness / measured scope | Opens before → after | Schema validations | SELECTs | COMMITs |
| --- | ---: | ---: | ---: | ---: |
| `test_completed_worker_is_checkpointed_published_and_submitted_to_review` (stub execution) | 306 → 6 | 299 → 6 | 1483 → 604 | 29 → 29 |
| `test_accepted_ticket_is_fast_forward_integrated_and_completed` (stub execution **and** acceptance) | 466 → 8 | 451 → 8 | 2268 → 939 | 53 → 53 |
| `test_hosted_idle_reuses_observations_and_discovers_control` (three idle passes plus inline setup/status) | 27 → 14 | 18 → 11 | 130 → 109 | 14 → 14 |
| `test_reset_stopped_dirty_generation_restarts_without_old_content` (RESET, reopen, fresh stub execution and note observations) | 482 → 13 | 473 → 13 | 2347 → 967 | 51 → 51 |
| `test_post_publication_recovery_replays_lifecycle_without_worker` (execution, cut and reopen/recovery) | 362 → 12 | 355 → 12 | 1741 → 712 | 29 → 29 |
| `test_retry_submission_runs_on_service_owner_thread` (real socket/owner handoff and stub worker) | 290 → 16 | 280 → 16 | 1409 → 617 | 30 → 30 |
| `test_real_fast_exit_before_identity_capture_keeps_started_attempt` (real supervisor/child, reopen and direct inspection) | 292 → 17 | 284 → 16 | 1415 → 611 | 28 → 28 |

The after samples include the read-first authority correction. The first six
before samples were measured on admitted source before editing.
The real-supervisor before sample uses the final diagnostic plugin's explicit
no-retention negative control: independent acquisition/validation remains intact,
but owner scopes do not retain connections. It is not a historical-source run.
Read snapshot ROLLBACKs become explicit instead of being implicit in close;
transaction COMMIT counts are unchanged in these samples.

Residual opens have real boundaries:

* Stub execution: two startup handles (probe and state snapshot), then one read-only
  and one explicitly authorized writer handle before supervision and again after
  it. Acceptance adds its own read-first/writer pass.
* Idle: three read-first/writer pairs; eight independent handles from probe (1), runtime
  snapshots (4), explicit committed-workflow setup (1) and published status (2).
* RESET: seven owner handles: writer-only admission and three read-first/writer
  pairs (advance, fresh pre/post-worker), plus
  six independent handles: note save/read (2), constructor probe/snapshot (2),
  pre-admission cycle and resource inspection (2).
* Recovery: three read-first/writer pairs (execution pre/post cut, recovery), two probes,
  two constructor snapshots, one exact admission and one resource observation.
* IPC: four read-first/writer pairs across scheduler/admission/dispatch work; eight
  independent handles: probe/snapshot (2), exact admission (2), cycle (2) and
  resource (2) observations outside those operations.
* Real supervisor: two read-first/writer pairs, one independent telemetry writer,
  and twelve independent startup/reopen, callback and test-observation handles:
  probe (2), state snapshot (2), exact admission (2), resource (3), worker attempt
  (2), formation (1). Telemetry's distinct database is not joined to runtime SQL.

Scheduling can change diagnostic counts; `open_boundaries` reports each actual
opening helper. A label identifies the helper opening the pass, not every helper
subsequently sharing it. Reproduce samples with the node IDs above, for example:

```sh
./dev test -q -s -p tools.sqlite_profile tests/test_control_recovery.py::test_completed_worker_is_checkpointed_published_and_submitted_to_review
./dev test -q -s -p tools.sqlite_profile tests/test_ticket_reset.py::test_reset_stopped_dirty_generation_restarts_without_old_content
./dev test -q -s -p tools.sqlite_profile tests/test_resource_binding_owner.py::test_real_fast_exit_before_identity_capture_keeps_started_attempt
./dev test -q -s -p tools.sqlite_profile --sqlite-profile-no-sessions tests/test_resource_binding_owner.py::test_real_fast_exit_before_identity_capture_keeps_started_attempt
```

## Regression retention

The existing store/trigger, native admission, delivery, resource authority,
RESET, force, IPC and reopen witnesses remain. The round-trip/revision witness
now also proves one validation/open per bounded pass and physical close/reopen.
Four component cases add distinct previously missing lifetime guarantees:
thread/reader separation with stale-CAS refusal; exception rollback and leaked
commit refusal; retained-handle replacement/malformed reopen; and worker
suspension with callback isolation and identity-preserving reopen.

The published-lifecycle `database_open` fault now targets `_acquire`, the actual
fact-acquisition boundary even when the pass already has a connection. It still
proves that failed derived acquisition cannot prevent durable lifecycle
settlement. Existing native-live-member, IPC duplicate receipt, and published
human-status witnesses now wait for their actual causal readiness (attached
child, second dispatch, and owner publication respectively), rather than relying
on the slower old observation path. No test cases were removed or merged and no
environment skips were added. The five initially collected domains (runtime
store, service snapshot, control recovery, RESET and IPC owner) collect 322 before
and 326 after; the four additions are all in `test_runtime_store.py`.

Rework extends those same missing-state, round-trip and lifetime cases without
adding collected cases (326 → 326). The missing-state witness now checks absent
directories and unchanged version-0 database bytes inside read-first scopes.
The lifetime witness omits the real store commit inside an unrelated `except
OSError` and requires rollback, refusal and poisoning before another writer.
The inspection missing-evidence cases first establish SQLite's read-side WAL
housekeeping, just like the existing read-only view witness, then retain their
byte-exact before/after filesystem assertion. An independent `mode=ro` SELECT
can recreate an empty WAL after the owner's final close checkpoints/removes it;
this was the entire observed delta in the three hosted failures. No durable
bytes, populated WAL, Git evidence or causal-readiness assertions are excluded.
