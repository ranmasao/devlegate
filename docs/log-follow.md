# Ticket log streaming and lifecycle observation

`devlegate logs ticket T-1 --follow --all` spans attempts until committed `done`
or `abandoned`. `logs execution ID --follow` stays bound to exactly that attempt;
departure without a report is an error, not ticket completion. Snapshot/global
tail selection, zero-tail continuation, execution headers, terminal markers,
`--suppress-markers`, raw stdout and interruption (exit 130) retain their contracts.

## Read boundaries

The open byte cursor drains every 100 ms. Appends and unchanged EOF polls do not
run Git, query/reconnect SQLite, enumerate reports or walk history. There is no
new watcher, worker thread, persistent cache or owner request that performs Git.
Lifecycle reads run separately, two seconds after the preceding observation
finishes, using monotonic elapsed time. This also bounds retries. Execution-scoped
follow uses the same independent lifecycle cadence for its existing exact-report
and exact-active-execution reads.

Ticket follow starts with the existing coherent committed observer and immutable
report/artifact checks. It selects active execution through
`SQLiteRuntimeStore.observe_operation()`: the durable admission supplies ticket
and execution identity; only `agent_pending`/`agent_running` count as active.
An immutable admission alone is not proof of a currently active worker.

At subsequent lifecycle deadlines the follower requests ordinary ticket inspection
over the existing project Unix socket. `dispatch_read_only` →
`ServiceEngine._inspect_current_ticket` → `workflow_index.current_ticket` copies
the owner's attributed observation in a read transaction. This route does no Git
and does not enter the repository-owner slot or reconstruct the operational
workflow graph. Production publishers are `_observe_workflow_index` following
control synchronization and `_observe_published_workflow_index` after verified
lifecycle publication. Unknown/initializing observations are not current facts.

A current resolved owner observation naming the already verified control commit
is sufficient to reuse the follower's committed sample. It does **not** attest to
every intervening local/remote ref generation, nor does it turn a retained SQL
projection into a fresh observation after owner loss. Discovery through a healthy
owner follows that owner's existing control-sync/publication boundaries. No new
owner polling is introduced for subscribers.

On a different owner revision, missing/stale/unknown projection, stopped service,
or failed IPC request, the follower samples local committed HEAD independently.
It never adopts the owner's revision as HEAD merely because it was retained in
SQL. Fallback is at most once per two-second lifecycle interval, not per byte
poll. This is necessary for stopped-service and history-only use, including
histories predating admission/publication relations. If HEAD is unchanged, there
is only one Git process and no tree enumeration, parsing or history walk.

The existing `report_publication`/review relations retain exact facts about
admitted executions; `live_publications` traverses the **open cycle's admission
order**. Ticket logs instead span cycles and use **first-parent publication
order**, including historical reports outside relation coverage and reportless
departures. Those relations neither prove coverage of that history nor detect
alteration/removal in a newer committed snapshot. They are consequently not a
replacement inventory/chronology authority for this reader. Initial/history
selection and changed control observations retain the coherent committed path.
An unchanged report publication tip and inventory reuse previous validation;
only newly published report blobs/artifacts are parsed. No timestamp, filename
ordering or mutable-checkout rematerialization can supply publication chronology.

Outgoing cursors remain open through reportless departure and idle/review. The
follower drains outgoing bytes before handoff, opens the exact next log once,
and waits for delayed log/report creation. Retry/reset/rework and owner restart
do not reset byte positions. Terminal state is taken only from verified committed
evidence; stale samples are never used to declare completion after a failed read.

## Observation outages and operator output

After exact identity establishment, narrowly classified process/read availability
errors (including Git launch `ENOENT`, and SQLite busy/locked/cannot-open/I/O
errors) retain the cursor and retry at the lifecycle cadence. SQLite extended
error codes are classified by their primary code. IPC loss uses the independent
committed fallback; it need not degrade streaming if that fallback succeeds.
Malformed reports, changed/removed committed blobs, ambiguous state/chronology,
invalid schema and Git failures reporting invalid evidence remain fatal.
An initial unknown ticket or unresolved log fails clearly.

One diagnostic is written to stderr on entering an unavailable-observation
episode. For an injected launch outage, representative stderr is:

```text
devlegate: log observation unavailable; continuing log bytes; retrying for up to 60s: cannot read committed ticket or log evidence: [Errno 2] injected launch outage: 'git'
```

Stdout continues containing only the selected raw records and enabled markers:

```text
===== execution aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa state=active =====
initial
during outage

===== execution bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb state=active =====
replacement
```

Successful observation silently ends the episode without replaying records or
adding recovery markers. A later distinct outage can produce a new diagnostic.
After 60 monotonic seconds of sustained required-observation failure, the CLI
exits nonzero with `log observation unavailable for 60s; cannot determine
completion: ...`; it emits no successful terminal marker. The window starts at
the first failed required observation; an in-flight read retains its existing
bounded transport/Git/SQLite timeout. No package-management or mutation/recovery
authority is involved.

## Reproducible cost and continuity checks

```sh
./dev test -q -s tests/test_log_follow_observation.py
./dev test -q tests/test_log_reader.py
```

The real trace enters the production CLI `main()` (including argument parsing,
project resolution and `_logs_command`) with `--follow --all --suppress-markers`,
a disposable real Git/SQLite history containing two reports,
an active third execution and five appended records. It measures startup,
active, transition to review, unchanged review, a required Git-launch outage,
recovery/new execution, new report and final done. The owner-backed variant uses
the real `ServiceEngine` inspection handler and real authenticated Unix IPC;
the producer is gated rather than running the scheduler concurrently. The
outage stops that endpoint and injects `ENOENT` at `subprocess.Popen` for Git.
Producer commits, admissions, index publication and server startup are excluded
from reader counters and interval time. A separate real foreground-service and
CLI-process test proves continuity across two owner process instances and later
publication from an independent publisher. It includes historical reports with
no operational publication rows.

Instrumentation counts all Python-launched Git processes, including shared
tree/blob/history helpers and indirect IPC handler effects, all SQLite
connections/statements (trace installed at `sqlite3.connect`), IPC requests,
report-tree enumerations, full history walks, report parses and log opens.
Read-only Git disables hooks/filters/lazy fetching; these observation commands
have no Git child commands. SQL columns below distinguish SELECT, PRAGMA and
total statements, including transaction statements. All unspecified effect counts
in a row are zero.

### Historical baseline measurement

Pre-replacement `log_reader.py` source SHA-256:
`2144213f9b0d381fdb7dfbfa8d33bb8d54dd1273d8f4e575bbe193ee3d45e86e`.
The original source was loaded into an isolated module and bound to the CLI's
`follow_ticket` call for equivalent disposable trace fixtures. Only the loader
and old-rate assertions were temporary; no production emulation is retained.
The baseline cannot run a recovery phase: that implementation treats the
injected required Git launch failure as fatal. Healthy phases and report
transition used the same producers, instrumentation and 100 ms byte sleeps.
Linux, Python 3.14.10; single local samples, not timing guarantees:

| Baseline phase | Seconds stopped / owner | Git | SQL connections | SELECT / PRAGMA / statements | Other effects |
| --- | ---: | ---: | ---: | ---: | --- |
| Startup | .044 / .050 | 9 | 2 | 14 / 6 / 22 | 1 inventory, 1 history, 2 parses, 3 log opens |
| Active + appends | 2.207 / 2.242 | 21 | 21 | 147 / 63 / 231 | none |
| Review transition | 2.235 / 2.227 | 23 | 21 | 105 / 63 / 189 | 1 inventory |
| Unchanged review | 2.220 / 2.203 | 21 | 21 | 105 / 63 / 189 | none |
| New execution | 2.240 / 2.236 | 21 | 21 | 147 / 63 / 231 | 1 log open |
| New report | 2.243 / 2.234 | 25 | 21 | 105 / 63 / 189 | 1 inventory, 1 history, 1 parse |
| Done transition | .111 / .112 | 3 | 1 | 5 / 3 / 9 | 1 inventory |

The original owner-backed follower made no IPC calls: it independently polled
Git/SQL. Maximum observed append latency was .107 s in both variants; next
execution delivery was .106 / .116 s. The stopped active sample measured
21 / 2.207 = 9.52 Git launches and SQLite connections per second: 571/minute,
34,255/hour **extrapolated**, not an hour-long host measurement. The nominal
source-derived upper rate was 10/s, 600/minute, 36,000/hour excluding operation
duration. History size did not bound this amplification.

A separate original-source CLI outage trace used the same two historical
reports and active third execution. After five appends and ten real 100 ms
waits, the next actual Git `Popen` raised injected `ENOENT`. The CLI exited 1
after 1.130 s total: 19 Git launch attempts (18 successful launches, one failed
attempt), 12 SQL connections and 132 SQL statements. Stdout contained the two
historical records, initial active record and five ordered appends. The record
appended at outage entry was not drained before the original reader exited.
Stderr was `devlegate: cannot read committed ticket or log evidence: [Errno 2]
injected launch outage: 'git'`. The replacement's real outage phases below
instead retained the same cursor and delivered outage bytes and later work.

Replacement measurements are recorded below with their actual final trace
results. Re-running the retained trace prints fresh absolute counters and
latencies; do not treat short intervals as sustained host performance traces.

### Replacement measurement

| Phase / route | Seconds | Git | SQL connections | SELECT / PRAGMA / statements | IPC | Other effects |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Startup / stopped | .072 | 8 | 1 | 7 / 3 / 11 | 0 | 1 inventory, 1 history, 2 parses, 3 opens |
| Startup / owner | .044 | 8 | 1 | 7 / 3 / 11 | 0 | 1 inventory, 1 history, 2 parses, 3 opens |
| Active + appends / stopped | 2.211 | 1 | 1 | 7 / 3 / 11 | 0 | none |
| Active + appends / owner | 2.217 | 0 | 2 | 12 / 5 / 20 | 1 | none |
| Review transition / stopped | 2.215 | 3 | 1 | 5 / 3 / 9 | 0 | 1 inventory |
| Review transition / owner | 2.220 | 3 | 2 | 10 / 5 / 18 | 1 | 1 inventory |
| Unchanged review / stopped | 2.211 | 1 | 1 | 5 / 3 / 9 | 0 | none |
| Unchanged review / owner | 2.208 | 0 | 2 | 10 / 5 / 18 | 1 | none |
| Required launch outage / stopped | 4.414 | 2 attempts | 2 | 10 / 6 / 18 | 0 | none |
| Required launch outage / owner endpoint stopped | 4.415 | 2 attempts | 2 | 10 / 6 / 18 | 0 | none |
| New execution after recovery / stopped | 2.213 | 1 | 1 | 7 / 3 / 11 | 0 | 1 log open |
| New execution after recovery / owner | 2.210 | 0 | 2 | 12 / 5 / 20 | 1 | 1 log open |
| New report / stopped | 2.221 | 5 | 1 | 5 / 3 / 9 | 0 | 1 inventory, 1 history, 1 parse |
| New report / owner | 2.224 | 5 | 2 | 10 / 5 / 18 | 1 | 1 inventory, 1 history, 1 parse |
| Done transition / stopped | .412 | 3 | 1 | 5 / 3 / 9 | 0 | 1 inventory |
| Done transition / owner | .215 | 3 | 2 | 10 / 5 / 18 | 1 | 1 inventory |

Outage entries count failed launch **attempts**; no Git child was created for
those two `ENOENT` failures. Each produced one degraded diagnostic. Ordered output
was exactly the three initial records, five appends, `outage bytes`, and `next`.
No outgoing log was reopened and no old report was reparsed. Maximum observed
byte latency was .100 s stopped / .112 s owner; next execution appeared .810 /
.721 s after admission and restoration. Done discovery was .412 / .215 s after
publication. Sampling phase affects transition latency; these are observations,
not strict microbenchmark thresholds.

Healthy owner-backed unchanged intervals measured **zero Git**, with one IPC
request and two SQL connections in about 2.2 s. The stopped active interval
measured .452 Git launches/SQL connections per second, 27.1/minute and
1,628/hour extrapolated. The schedule's conservative sustained bounds, excluding
observation duration, are 0.5 lifecycle reads/s (30/minute, 1,800/hour), zero
healthy unchanged owner-backed Git, or 0.5 fallback Git/s. Owner-backed SQL is
at most one connection/s (one runtime read plus one index read per observation),
60/minute, 3,600/hour; stopped SQL is at most 0.5 connections/s. These are
source-derived bounds, not measurements over a minute/hour. Changed evidence
adds the explicit transition costs above, not periodic full validation.

The before/after comparison isolates follower demand; it does not measure normal
owner synchronization/scheduling work, host package maintenance or disk-cache
effects. The real-service restart proof is separate from cost instrumentation.
The fixture intentionally contains no operational report-publication rows, so
historical coverage is exercised rather than manufactured. Deterministic clock
tests additionally prove two-second SQL/retry gates, continued ordered byte
delivery during actual Git `Popen` failure and SQLite busy errors, exact cursor
retention, recovery, execution-follow isolation, and the 60-second sustained
failure outcome. Existing committed alteration/removal/chronology, malformed
requested versus unrelated evidence, delayed-log/report, retry/reset/rework,
terminal drain, snapshot-tail parity and interruption regressions remain active.

Install matching CLI and owner artifacts only under the existing quiescent
upgrade procedure in [Development](DEVELOPMENT.md#lifecycle-outcomes-and-quiescent-upgrade).
This changes no schema/report format and performs no installed-runtime
conversion or automatic admission across an incompatible runtime boundary.
