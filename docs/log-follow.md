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
`SQLiteRuntimeStore.observe_ticket_logs()`: the durable admission supplies ticket
and execution identity; only `agent_pending`/`agent_running` count as active.
An immutable admission alone is not proof of a currently active worker.

That read includes the ticket's retained admissions in the **same SQLite read
transaction and connection** as the active binding. Initial selection pins an
admission boundary before reading committed history; it does not replay older
reportless logs. At subsequent deadlines one recursive relational query walks
back from cycle latest executions to the previously observed cycle tips. It
returns only new admissions, including attempts that ended without reports
entirely between samples or during an observation outage. There is one extra
read statement per lifecycle observation, no per-attempt connection/schema
probe, and no new persistent state. The trace counts the recursive `WITH` read
as a SELECT as well as a total statement.

Immutable predecessor links order attempts within a cycle. The one-open-cycle
constraint and irreversible closure put a continuing observed cycle before a
new cycle. When several previously unseen cycles arrive together, distinct
admitted control commits on the sampled first-parent history can establish their
order (one transition-only `rev-list`, never periodic Git). SQLite has no
cross-cycle predecessor. If their control observations are identical or not on
that history, the reader refuses with `cannot establish chronology across
unsampled admission cycles; no cross-cycle predecessor or distinct first-parent
control boundary`. It does not sort IDs, timestamps, query rows or filenames.
Admission order and committed report publication order must have a unique,
consistent combined ordering; ambiguous or contradictory evidence fails.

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
order**, including historical reports outside relation coverage. Admission
chains additionally establish newly observed reportless attempts. Those relations
neither prove coverage of the entire historical publication inventory nor detect
alteration/removal in a newer committed snapshot. They are consequently not a
replacement inventory/chronology authority for this reader. Initial/history
selection and changed control observations retain the coherent committed path.
An unchanged report publication tip and inventory reuse previous validation;
only newly published report blobs/artifacts are parsed. No timestamp, filename
ordering or mutable-checkout rematerialization can supply publication chronology.

Outgoing cursors remain open through reportless departure and idle/review. The
follower drains outgoing bytes before handoff, opens the exact next log once,
and waits for delayed log/report creation. A delayed intermediate log holds back
later logs to preserve order. Admission, however, precedes preparation and launch
(`runtime.py` saves `agent_pending` before `_prepare_execution_workspace` and
`_workers.run`). `ticket_reset.advance` can retire a prepared pre-worker attempt
without manufacturing worker launch/retirement facts; even a native worker
admission alone is not a log promise.
`worker_supervisor` opens the log later. The retained admission relation does not
universally prove which reportless departures reached that boundary, and the
reader does not reconstruct physical retirement proofs per lifecycle sample.

A departed **reportless** admission with no file gets five observation intervals
(10 monotonic seconds from its first missing departed observation) for delayed
creation. Within that grace its exact file is still discovered and ordered before
successors. On expiry the reader continues, emitting one stderr diagnostic:

```text
devlegate: no log observed for departed reportless admission aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa after 10s; continuing without an execution conclusion
```

There is no execution header or invented outcome for that absent log. This is a
bounded observation policy, not proof that no worker ran: creation later than
that grace is outside this continuation's coverage. A still-active nonterminal
attempt retains its delayed-log wait. A published report still requires its log;
its missing file remains fatal at terminal settlement, never omitted by this
policy. Retry/reset/rework and owner restart
do not reset byte positions. Terminal state is taken only from verified committed
evidence; stale samples are never used to declare completion after a failed read.
At a terminal control observation only, SQL is re-read after control/IPC: a changed
runtime revision defers completion until the next lifecycle deadline and includes
the newer admissions. Initial terminal selection likewise checks the revision,
keeping newly admitted reports in continuation alongside reportless intermediate
attempts instead of printing them ahead of the old active log. This adds bounded
completion-boundary reads, not routine nonterminal SQL or Git polling.

## Observation outages and operator output

After ticket identity establishment (including a resolved empty TODO/backlog
ticket waiting for its first admission), narrowly classified process/read availability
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
recovery/two unsampled reportless attempts plus a new active execution, new report
and final done. The owner-backed variant uses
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
| Startup / stopped | .067 | 8 | 1 | 8 / 3 / 12 | 0 | 1 inventory, 1 history, 2 parses, 3 opens |
| Startup / owner | .059 | 8 | 1 | 8 / 3 / 12 | 0 | 1 inventory, 1 history, 2 parses, 3 opens |
| Active + appends / stopped | 2.212 | 1 | 1 | 8 / 3 / 12 | 0 | none |
| Active + appends / owner | 2.216 | 0 | 2 | 13 / 5 / 21 | 1 | none |
| Review transition / stopped | 2.219 | 3 | 1 | 6 / 3 / 10 | 0 | 1 inventory |
| Review transition / owner | 2.217 | 3 | 2 | 11 / 5 / 19 | 1 | 1 inventory |
| Unchanged review / stopped | 2.211 | 1 | 1 | 6 / 3 / 10 | 0 | none |
| Unchanged review / owner | 2.209 | 0 | 2 | 11 / 5 / 19 | 1 | none |
| Required launch outage / stopped | 4.415 | 2 attempts | 2 | 12 / 6 / 20 | 0 | none |
| Required launch outage / owner endpoint stopped | 4.413 | 2 attempts | 2 | 12 / 6 / 20 | 0 | none |
| Three admissions after recovery / stopped | 2.208 | 1 | 1 | 8 / 3 / 12 | 0 | 3 log opens |
| Three admissions after recovery / owner | 2.209 | 0 | 2 | 13 / 5 / 21 | 1 | 3 log opens |
| New report / stopped | 2.223 | 5 | 1 | 6 / 3 / 10 | 0 | 1 inventory, 1 history, 1 parse |
| New report / owner | 2.230 | 5 | 4 | 22 / 10 / 38 | 2 | 1 inventory, 1 history, 1 parse |
| Done transition / stopped | .217 | 3 | 2 | 12 / 6 / 20 | 0 | 1 inventory |
| Done transition / owner | 1.825 | 3 | 3 | 17 / 8 / 29 | 1 | 1 inventory |

These updated measurements include intermediate admission discovery. The retained
BASE evidence above used only one recovery successor; its healthy startup,
active/review and report fixture shapes remain equivalent. The new three-attempt
transition has extra log opens; the owner report phase in this sample straddled
two observation deadlines. Terminal samples include one additional runtime
connection for revalidation. Neither those observations nor producer work are hidden in the
healthy steady-state rates.

Outage entries count failed launch **attempts**; no Git child was created for
those two `ENOENT` failures. Each produced one degraded diagnostic. Ordered output
was exactly the three initial records, five appends, `outage bytes`,
`intermediate one`, `intermediate two`, and `next`.
No outgoing log was reopened and no old report was reparsed. Maximum observed
byte latency was .100 s stopped / .111 s owner; the final new execution appeared
.606 / .515 s after admission and restoration, after both intermediate logs.
Done discovery was .217 / 1.825 s after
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
New real-SQLite/log deterministic cases admit and end multiple reportless and
reported attempts with no intervening follower sample, with and without Git/SQL
outages, delayed intermediate log creation, old-cursor departure, reset across
cycles and terminal settlement. They assert the actual `sqlite3.connect` calls
occur at 0, 2, 4, 6, 8 and 10 seconds, with a second terminal read at 10;
each exact log opens once, old reportless
history and arbitrary filenames are not adopted, and ordered raw output has no
duplicates. Empty-ticket tests cover both recovery to a first admission and
sustained unavailable failure. Cross-cycle tests cover proved first-parent order
and truthful refusal where the retained facts cannot distinguish cycles.
Real owner/reset regressions stop after actual preparation but before worker
launch, reset that exact durable admission with no log, and publish a successful
successor report. Attachment before and during the never-launched attempt covers
intermediate discovery. Deterministic transitions between SQL and committed
observation cover both initial and later terminal samples, including the real
reset path. The absent admission emits no execution conclusion; successor bytes
and the truthful abandoned marker remain observable after the bounded grace.

Install matching CLI and owner artifacts only under the existing quiescent
upgrade procedure in [Development](DEVELOPMENT.md#lifecycle-outcomes-and-quiescent-upgrade).
This changes no schema/report format and performs no installed-runtime
conversion or automatic admission across an incompatible runtime boundary.
