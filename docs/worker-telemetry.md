# Local worker telemetry

Worker supervision collects advisory observations at the admitted native launch
boundary. `WorkerSupervisor` supplies the local project state key, ticket,
execution, launch and (for implementation workers) exact resource generation.
Analysis launches use their analysis execution identity and have no resource
generation. Preparation failures before supervisor admission and drain-refused
launches are not attempts. After admission, containment/spawn failures are retained
as partial observations. Each resumed native launch has its own launch key.

## Location, authority and retention

The separate database is `STATE_DIR/telemetry/workers.sqlite3`, under the existing
external local state directory, outside Git and the authoritative runtime database
and WAL. Its `attempt`, `step` and `tool` tables are written only by the telemetry
sink. There is no runtime schema change, migration, historical import, exporter
or additional service. The separate [telemetry inspection domain](inspect.md#telemetry)
reads these observations. Runtime and supervisor results never read
this store to make decisions. A worker `report_status` is its semantic claim, not
review acceptance or integrated delivery.

Rows, including unfinished attempts and steps, are retained indefinitely. This
small initial slice has no automatic expiry. To discard observations, an operator
may remove this separate telemetry database while the owner and its collectors
are stopped; this does not remove or repair any execution authority. No restart
rewrites or completes old rows. Storage grows with compact logical steps/tools,
not event transcript size. Plan disk retention accordingly.

`TelemetryStore.attempts(execution=..., ticket=..., project=..., limit=..., offset=...)`
selects indexed attributed scopes (multiple supplied filters are conjunctive).
`steps(launch, ...)` and `tools(launch, ...)` return ordered bounded child pages.
The default page is 100 rows, maximum 1,000, with offsets bounded at 100,000.
Readers open SQLite in `mode=ro`, do not create schemas, and return detached scalar
row dictionaries. An absent, busy or unreadable database raises an observation
error; it is not an empty/zero observation. `inspect` reads one scoped snapshot
with SQL totals and bounded attempt, model, execution and child details. These
read methods require no running service.

## Interpretation and limits

* Configured harness/model/provider route are configuration, not serving identity.
  The current CLI envelope supports a session ID and harness event attribution;
  it does not establish a serving model/provider or variant. Those columns remain
  NULL. No version probe or external provider call is made.
* `started`/`ended` are local Unix wall-clock observations. `elapsed` is sampled
  from the collector process's monotonic clock, from admitted supervision through
  returned supervision, excluding adapter preparation and later checkpoint/review.
  It includes containment and drain overhead, not just model inference. While
  running, the writer samples a lower bound at approximately one-second idle
  intervals and event writes. A process/boot interruption preserves that last
  committed lower bound, NULL end/outcome, and `partial=1`; clocks from a later boot
  are never subtracted. There is no claim of unobserved worker duration.
* Terminal `outcome`, process-start acknowledgement, observed return code,
  transport status and semantic report validity are independent facts. The
  existing provider normalizer separately supplies `provider_kind` (including
  attributed temporary allowance refusal). A failed/missing report is not an
  integration decision. An unobserved return remains partial.
* OpenCode `step_finish.part.tokens` reports **per-step totals**, not deltas or
  session cumulative totals. Input, output, reasoning, cache read and cache write
  stay separate. A reported zero remains zero; absent/invalid values remain NULL.
  The reported step cost is stored only when it is a nonnegative finite number.
  No billing currency, subscription use or quota consumption is inferred.
   Step start/finish association uses the decoder's one ordered step context with
   stable part identity and an explicitly matching, nonmissing message identity.
   This context advances even when enqueueing or storage loses a fact. A distinct
   finish cannot reuse an already finished start; repeated finish identities
   replace that step's totals, never add them. Missing/conflicting message identity
   leaves a finish standalone, rather than matching an unrelated surviving start.
* Tools are upserted by call ID, falling back to part ID. Repeated state events
   remain one logical tool. The decoder supplies a parent only for a matching,
   nonmissing message identity. Storage links only that exact retained parent;
   a lost parent leaves the tool's step NULL, never the latest surviving step.
   Conflicting/unknown parent evidence on repeated calls clears the association
   conservatively. Logical tool counts remain available independently of parents.
  Status and reported `state.time.start/end` milliseconds are retained; duration
  exists only when that pair is available and ordered. Tool-time sums can overlap
  and must never be labelled wall time. Bash remains bash: command arguments are
  never examined for Code Explorer attribution. Missing stable identities are
  counted as `identity_missing`, not invented exact calls or steps.
* Only allowlisted typed numeric/identity facts cross the decoder/sink seam.
  Prompts, arguments, result bodies, reasoning, report text, raw sessions/provider
  payloads and credentials are not retained in telemetry. Existing operational
  logging remains a separate mechanism.

## Loss and collection cost

At most **four outstanding collectors process-wide** may each own a background
writer thread, a 256-observation queue and batches of at most 128 typed facts
(test-configurable queues are bounded at 1,024). A nonblocking slot acquisition
bounds resources across supervisors and consecutive launches, including stalled
writers from completed attempts. Slots are released only when writers exit;
normal completion wakes idle writers immediately without a supervisor wait.
When all slots are occupied, only observation admission is refused: no writer,
retained queue or pending-attempt backlog is added. A payload-free service
diagnostic records `reason=collector-capacity` with project, ticket, execution,
launch and generation; no SQLite attempt row or zero totals are fabricated for
that launch. Subsequent launches can collect again once a slot is released.
Pipe readers only perform a nonblocking
enqueue. The supervisor never joins the writer, including on lifecycle drain or
egress failure. A full queue drops facts; terminal metadata uses a separate bounded
slot and cannot be displaced by a tool burst. SQLite uses zero busy timeout.
Failed transactions drop their batch and increment `write_failures`/`lost`;
later writes can retain these counters. Partial, identity-missing and lost data
must be considered before computing totals. Even an attempt with zero losses can
have NULL fields because the harness never supplied them.

An inaccessible database can prevent even the attempt/loss marker from being
written. The sink then emits an attributed, payload-free service diagnostic and
the observation remains unavailable; missing rows never mean no launch. Abrupt
process death can also lose queued facts or the final metadata slot. No telemetry
error changes pipe transport, worker claims, process ownership, retry, owner/egress
or integration authority. Slow storage does not impose a lifecycle wait.

Reproduce the inexpensive inert measurement with:

```sh
./dev test -q -s tests/test_worker_telemetry.py::test_inert_collection_overhead
```

It compares decoding with decoding plus enqueueing 550 JSONL fixture events and
separately measures through independent SQLite persistence. It uses no providers,
network, model sessions or timing thresholds. Host load, SQLite/fsync and Python
scheduling affect timings; these are observations, not latency guarantees.

The telemetry regressions retain existing worker transport/logging tests. New
proofs cover actual JSONL supervision plus independent SQLite reopen, distinct
launches/models for an execution, reported cache/zero/missing fields, duplicate
step/tool events and overlapping times; deliberately lost starts and missing or
conflicting message identities without false associations; bounded burst across
repeated actual launches with stalled writers, unchanged egress/drain and recovery;
real SQLite busy and injected failed writes; a separate process exiting without
terminal metadata; and actual worker cancellation. None claims a real machine
reboot, hosted CI success or integration acceptance.
