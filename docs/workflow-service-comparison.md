# Current workflow materialization: service comparison

## Reproduction and boundary

Measured on 2026-12-07 with Python 3.14.10, Git 2.56.1, Linux
7.3.6-arch1-1 x86_64. Baseline: actual source at
`af41d38018be3d2e8fe48bc3752a46f61a4aea2d`, exported without changing source
repository refs. Replacement: retained `9a0247a85cadca7f456bc7c978deebc4ce24f336`
implementation with this rework's status/publication corrections. This was a
one-off architectural investigation; its measurement driver is not a maintained
development tool and is absent from the final tree. The immutable driver and
measured replacement source are available in ancestor checkpoint
`436488adc1233dbfdad4625fb8f812e53cc1522a`. To reproduce, export those sources
and run that driver in separate Python processes, importing each tree's runtime
and fixtures (use a development interpreter with pytest installed):

```sh
mkdir -p build/task241-baseline build/task241-replacement
git archive af41d38018be3d2e8fe48bc3752a46f61a4aea2d | tar -x -C build/task241-baseline
git archive 436488adc1233dbfdad4625fb8f812e53cc1522a | tar -x -C build/task241-replacement
git -C src/devlegate/_vendor/nanoyaml archive HEAD | tar -x -C build/task241-baseline/src/devlegate/_vendor/nanoyaml
git -C src/devlegate/_vendor/nanoyaml archive HEAD | tar -x -C build/task241-replacement/src/devlegate/_vendor/nanoyaml
python3 build/task241-replacement/tools/measure_workflow_service.py build/task241-baseline
python3 build/task241-replacement/tools/measure_workflow_service.py build/task241-replacement
```

The vendored NanoYAML revision is unchanged between these sources. The driver
uses existing Git fixtures, disposable local bare remotes, actual
`ServiceEngine.serve(..., once=True)`, SQLite and peer-authenticated Unix IPC.
It first moves the fixture's single ticket from TODO to BACKLOG and completes a
warm owner iteration. It then measures ordinary `inspect` requests with identical
payloads, checking state, title and exact observed SHA on both revisions.

Git counts intercept actual `subprocess.Popen` calls in owner and IPC threads.
Parses count `parse_ticket_content`; bindings count `bind_ticket_content` calls.
SQLite counts are actual affected rows from `total_changes`, separated between
`workflow_*` and operational statements, **not physical disk writes**, WAL bytes
or fsyncs. Body loads count non-NULL normalized bodies fetched from SQLite, not
raw Git body bytes. Graph construction counts use baseline `_build` and
replacement `_assemble`; replacement `_build` calls invoke `_assemble` and must
not be added to its count.

The ordinary read compares the old public default (v2 exact text/history) with
the selected new default (v3 known normalized facts), rather than silently giving
the baseline a new contract. Neither query requests an owner refresh. Service
scenarios measure full owner passes, including working/ref/registration proofs
and local remote synchronization. Fixture commits/pushes happen between samples
and are excluded from measured passes.

## Actual samples

Authenticated ordinary ticket IPC, three consecutive requests after warm-up:

| Source | Git/request | Parses/request | Bindings/request | SQLite rows/request | SQL bodies/request | Elapsed ms (three requests) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Baseline v2 | 13 | 1 | 1 | 0 | 0 | 43.29, 30.53, 29.41 |
| Replacement v3 | 0 | 0 | 1 | 0 | 1 | 9.63, 1.82, 1.44 |

Both return their exact observed control SHA and BACKLOG ticket. The replacement
does not reconstruct a graph for the requested ticket. The baseline obtains its
body from Git and also reads path history; zero SQL bodies is not zero body
acquisition. These are local samples, not latency guarantees.

Owner passes, one sample per transition (all paired numbers baseline/replacement):

| Scenario | Git | Parses | Bindings | Facts rows | Operational rows | SQL bodies | Elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Unchanged idle | 64 / 29 | 0 / 0 | 0 / 1 | 0 / 0 | 1 / 1 | 0 / 1 | 412.31 / 322.43 |
| Unrelated control commit | 64 / 29 | 0 / 0 | 0 / 1 | 0 / 1 | 1 / 1 | 0 / 1 | 382.17 / 307.44 |
| Same-blob BACKLOG → DONE move | 66 / 31 | 0 / 0 | 1 / 1 | 0 / 5 | 1 / 1 | 0 / 1 | 366.83 / 463.09 |
| Amended DONE ticket | 67 / 31 | 1 / 1 | 1 / 1 | 0 / 6 | 1 / 1 | 0 / 1 | 317.50 / 378.93 |
| Restart, unchanged workflow | 114 / 41 | 1 / 0 | 1 / 1 | 0 / 0 | 2 / 2 | 0 / 1 | 1451.87 / 1424.54 |
| Runnable assignment through REVIEW publication | 711 / 401 | 3 / 4 | 7 / 9 | 0 / 11 | 9 / 9 | 0 / 3 | 5455.34 / 4381.50 |

Restart includes constructing a new owner and its first complete idle pass
against the same operational database. It is not a filesystem-cold boot or an
independently timed daemon exec. For assignment, DONE is moved to TODO and the
existing worker interface returns a deterministic completed claim with no product
edits. Admission, workspace generation, checkpoint checks, execution report and
REVIEW Git publication are real; no worker subprocess/model latency is included.
This measures actual selection/assignment/publication, not only acquisition.

Baseline graph builds for those six scenarios: **0, 0, 1, 1, 1, 6**.
Replacement assemblies: **1, 1, 1, 1, 1, 8**; the final sample includes **5**
historical `_build` calls within those assemblies. Ordinary reads build neither.
Replacing the owner LRU has a measurable reconstruction cost. Current blobs are
not re-parsed on moves/restart, but independent historical parsing remains: the
full assignment sample has one additional parse and two additional bindings.
The current-only database is not a permanent cache of historical graphs.

The driver ran alongside focused checks; elapsed differences are single local
samples with shared machine load, not controlled throughput or tail-latency
conclusions. Counts are directly instrumented. The small fixture does not establish
large-graph reconstruction cost, remote network behavior, real worker latency or
cold OS-cache performance. The archived 100-ticket acquisition comparison below
is supplementary. Schema-creation atomicity was subsequently
corrected; these warm samples do not measure initial schema DDL.
Subsequent schema initialization now uses a read-only presence check, avoiding
the schema write transaction on repeated owner publications. The affected-row
counts above are unchanged; they did not count write-lock acquisitions. A
regression traces the actual owner publication path to verify that an unchanged
observation opens no write transaction and issues no semantic writes.

## Archived acquisition-only experiment

The removed `test_comparable_projection_acquisition_cost` compared the retained
projection-cache algorithm with relational facts on the same disposable
100-ticket repository and successive commits. It did not execute a baseline
service. Its source is archived at checkpoint
`436488adc1233dbfdad4625fb8f812e53cc1522a`; after exporting that checkpoint and
the unchanged NanoYAML vendor as above, reproduce with:

```sh
PYTHONPATH=build/task241-replacement/src python3 -m pytest -q -s build/task241-replacement/tests/test_workflow_projection.py::test_comparable_projection_acquisition_cost
```

Git counts are calls to the Git observation runner; rows are SQLite
`total_changes`, including attribution, not physical disk writes. Each pair
asserted equivalent graphs. The original local sample was:

| Scenario | Cache Git / parses / rows | Facts Git / parses / rows | Cache / facts ms |
| --- | ---: | ---: | ---: |
| Initial | 5 / 100 / 0 | 5 / 100 / 207 | 34.39 / 91.26 |
| Unchanged | 2 / 0 / 0 | 2 / 0 / 0 | 5.85 / 10.27 |
| Unrelated commit | 2 / 0 / 0 | 2 / 0 / 1 | 4.83 / 44.21 |
| Same-blob move | 5 / 0 / 0 | 4 / 0 / 5 | 17.29 / 54.53 |
| Amendment | 6 / 1 / 0 | 4 / 1 / 6 | 18.98 / 55.06 |
| Restart | 6 / 100 / 0 | 2 / 0 / 0 | 26.18 / 6.44 |

Timings are single samples including local SQLite commits, not a general speedup
claim. This one-off measurement is archived rather than maintained as a test.
Incremental acquisition/parse/write/retention assertions and graph equivalence
for reservations, ordering and terminal dependencies remain regression coverage.

## Structural accounting

| Mechanism | Baseline | Replacement |
| --- | --- | --- |
| Owner committed retention | Owner graph/blob LRUs | Retired from owner; one current SQL set of directories, placements, parsed blobs and edges |
| Scheduler/assignment | Committed LRU graph plus working proof | Short-lived graph from shared exact-head facts, plus independent working proof |
| Queue/status copies | `_publish_ticket_projection`, `ServiceSnapshot` queue/count fields, `_published_status_snapshot`, `_publish_status_snapshot` | Retired; ordinary status derives counts/queues in its read transaction |
| Status refresh producer | Guarded `status_view` acquisition at progress refreshes | Owner progress publication; ordinary readers do not trigger working observation |
| Ordinary ticket producer | Git capture, requested blob/dependencies, path history | SQL snapshot of ticket/direct dependencies, no Git/history walk |
| Drop candidate copy | `_published_drop_candidates` | Retired; derived from operational state |
| Retry discovery | Guarded discovery and admission | Scheduler publishes display candidates from existing proofs; actual admission/standalone selection still obtains its own proof |
| Historical graph mechanism | Projection cache and ticket-cycle observations | Retained for independent historical reopening/lineage checks; no live owner graph LRU |
| Working store | Working files and graph validation | Retained for dirty/staged/ignored canonical changes, registration, ref and effect guards |
| Exact inspection | Independent bounded observations | Retained; exact ticket text/history is explicit `--exact`; execution/workspace guarantees preserved |

There is a new domain-specific facts module and five current-only tables, no
second operational authority or permanent revision store. SQL rows add durability
and encoding work; the replaced progress-time producer and ordinary Git/history
reader remove actual redundant acquisition. Measured Git savings are 35 launches
per unchanged idle pass, 73 on this restart path and 310 on this assignment path.
Unchanged idle facts have zero affected rows. These savings do not imply fewer
physical writes or less reconstruction in every scenario.

Historical graph reuse, immutable exact inspection, working evidence, topology
and crash-boundary tests remain. Tests accessing removed owner-cache internals or
requiring maintained queue copies now assert shared facts/attribution. Existing
v2 evidence assertions use the explicit exact route; v3 assertions exercise the
new ordinary default, not a dual default. Added facts regressions cover directory,
blob, parse and write reuse, retention, restart, invalid evidence, graph errors,
acquisition failure, atomic observation publication and independent IPC reads.
This rework additionally tests atomic schema creation and status during its
interleaved publication. Readiness tests wait separately for the first owner plan;
real worker/process, Git effect and recovery checks remain in place.
