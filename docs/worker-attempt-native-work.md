# Native worker attempts after G5

## Production boundary

The worker cut introduced schema 20; fresh schema 22 also uses
[native preservation pins](native-pin-work.md) and relational
[scratch custody](scratch-transfer-work.md). Schema 20 replaced
`execution_worker_admission` and the worker operation
JSON family. There is no migration, old-file reader, history synthesis or external
file cleanup. Quiesce an incompatible installation with its admitting runtime;
preserve its SQLite/WAL, WIP and independent evidence. TASK-258 still owns the
other persistence families and final conformance; this is its worker slice.

`worker_attempt.py` defines the typed facts and constraints installed by
`SQLiteRuntimeStore`. `ResourceBinding` now exposes worker-specific native
admission, identity, settlement and historical queries. The generic operation
dispatcher, intent/receipt serializer, directory enumeration, sequence
reconstruction and journal-derived allocation key are removed. A worker launch
does not create a binding directory. Schema 22 removes the last scratch-transfer
file producer and the shared resource JSON helpers; pin ownership is relational.

### Facts and transactions

| Relation / transition | Required fact and permission |
| --- | --- |
| `worker_attempt`: admission | Execution FK (therefore immutable cycle), resource generation FK, positive per-execution attempt ordinal, unique 32-hex `launch_id`, immutable technical START, admission owner revision, expected containment ID, launch-root device/inode/path and boot. An immediate owner-CAS transaction commits before external allocation/spawn. The open cycle's exact latest execution, current custody and linked settled installation are required. |
| `admitted` → `identified` | Exact execution/boot/containment match; captured PID = PGID = SID and process birth become immutable. The owner's commit precedes its identity acknowledgement. |
| `admitted` → `closed` | Supervisor admission closed before allocation/process. This state and a proved rejected launch retain same-execution admission eligibility. The schema-24 transient interruption exception below also permits a new launch after a positively retired started worker. |
| `admitted` → `launch-failed` | A definitively rejected `Popen`, with the exact allocated boundary independently proved empty and destroyed. Missing callbacks, allocation errors or unknown spawn acknowledgements do not establish this outcome. |
| `admitted` → `fast-exit` | A process started but exited before captured identity; a known return code and independently proved containment retirement are required. This is a started lifetime, not retry permission. |
| `identified` → `retired` | Exact independently observed leader and containment retirement; preserve identity and any known return code. Recovery/RESET can leave return code unknown. A SQL row never proves present OS liveness or absence. |
| Known return, including normal retirement | A trusted supervisor's observed return code and exact boundary device/inode are appended once to the same admitted/identified attempt. `record_worker_return` commits them with the existing pending execution report and any eligible interruption under the current owner revision in the first return transaction, before recording retirement. This is not a settled state or launch permission. The report retains semantic/transport results independently of boundary cleanup. No additional report journal or JSON column is introduced. |
| `worker_attempt_stall` | Exact execution/attempt FK, decision owner revision, finite nonnegative idle interval and containment device/inode. Process, root and launch facts are referenced, not serialized again. This one native transaction is the watchdog decision; there is no second aggregate decision write. |

Admissions/updates reject stale owner revisions, foreign identities, conflicting
completion, identity replacement, duplicate facts and invalid lifecycle/custody
permission. Terminal outcomes cannot be overwritten or deleted. Historical
queries grant no historical mutation permission. Formation admission additionally
requires the latest exact attempt's START and a started, retired lifetime; a
closed or failed launch cannot authorize checkpoint formation.

The coordinator retains scheduler stages and unrelated interruption/report state.
It stores **no process identity** (a null pre-worker marker is harmless) and no
duplicate `worker_stalled` decision. `SQLiteRuntimeStore._read` reconstructs those
transient scheduler/status projections from the exact native attempt and stall
in the same SQLite snapshot as the aggregate. Inactive aggregate reads do not
query worker facts. A committed identity whose aggregate acknowledgement was
lost projects `worker-running`; a proved fast exit projects `post-worker`.
Closed/rejected launch acknowledgement loss projects the pending admission.
The admitted-but-unidentified external window remains HOLD. Local workspace
checks read formation and worker facts in one snapshot/connection rather than
repeating schema validation for two independent reads.

A closed/proved-rejected launch retry revalidates the settled installation and
current checkout without reacquiring its released scratch candidate. The existing
attempt still prevents classifying that installation as never admitted. Missing
launch-root evidence refuses admission before any native worker fact or spawn.

Native write failures enter the existing owner's uncertain-write gate. They grant
no launch, fallback signal, checkpoint or cleanup permission. Restart observes
committed native facts and the OS instead of replaying the external action.
A lost semantic worker claim is not reconstructed from a return code: the existing
process-loss policy may authorize a **new execution** preserving WIP, never a
second started attempt in the old execution. Closed/proved-rejected launches
instead retain the same execution and admit a distinct launch key.
When a return **is** captured durably, retirement failure does not discard it:
repeated scheduler passes and owner reopen HOLD the same attempt/report. Recovery
checks exact report/execution/START attribution, captured leader absence and,
while unsettled, current launch root/boot and boundary device/inode. It retires
only that empty boundary
without signalling. It then uses ordinary checkpoint/publication recovery. Lost
return acknowledgements observe the atomic native/report commit; a rolled-back
commit retains neither a guessed report nor a new same-execution launch grant.

### Schema 24: exact-session transient continuation

Fresh schema 24 adds one immutable child, `worker_attempt_interruption`, keyed by
the exact `(execution_id, attempt)` FK. Its scalar values are the actually observed
session ID (not unique across attempts or executions), kind (`transient` or
`allowance-exhausted`), finite observed Unix wall time, nullable normalized
reset wall time, and exact decision owner revision. TASK-245 uses the existing
allowance/reset fields and extends the same native admission predicate to that
kind, without another schema increment. There is no migration, legacy reader, synthetic
history, automatic repair, session registry or raw conversation storage. Preserve
real state and WIP; conversion is a separately authorized quiescent operator task.

`ServiceEngine._eligible_worker_interruption` is the production decision producer.
It requires a started returned process, complete valid transport, a normalized
terminal transient or confirmed allowance CLI provider error attributed to its observed session, unchanged
START/current generation/custody and no lifecycle, stall or RESET cancellation.
`WorkerEgressParser.report_invoked` supplies typed negative report evidence: any
reserved invocation, including invalid, duplicate, incomplete or blocked claims,
prevents continuation. Reports are never promoted after a provider failure.
`SQLiteRuntimeStore.record_worker_return` is the only production interruption
writer. It commits the fact with the first observed native return and pending
report, on both ordinary and retirement-unproven paths. UPDATE, DELETE and duplicate
insertion refuse. Permission requires exact current cycle/custody and owner revision.
Independent workspace/START observation refusal omits the optional interruption,
without suppressing known native return/retirement. Ordinary post-worker integrity
failure preserves WIP and refuses checkpointing; contradictory native settlement
authority still fails closed. RESET/force cancellation racing retirement retains
an already committed fact without turning it into launch or checkpoint authority.

After positive retirement `_read` and `_recover_no_start` project the same held
`agent_pending` execution. Before that, known-return recovery holds without another
launch or checkpoint and independently proves exact leader/boundary retirement.
Before the first return commit ordinary process-loss recovery still applies.
The native admission trigger allows only closed/rejected predecessors or settled
started predecessors with exact interruption facts and matching START/generation.
The fact does not replace owner eligibility, the launch grant, installation,
workspace, workflow, drain or containment checks. Every launch has a new attempt,
launch key and containment, with one final report/checkpoint for the execution.

The existing TASK-274 eligibility function derives the latest session, finite
automatic allowance and due time from native history. The three automatic started
transient continuations wait 5/15/45 seconds from the corresponding immutable
observations. Each started continuation is charged to its latest preceding
interruption, across intervening closed/no-start receipts. Allowance continuations
neither spend nor reset the lifetime transient budget, including after restart.
Closed/rejected launches do not consume started allowance. Exhaustion retains WIP
and requires explicit retry; the existing receipt grants one launch and its launch
key is consumed by native admission, without replenishing automatic allowance.
Confirmed terminal OpenAI allowance exhaustion instead derives one deadline from
each immutable interruption. Reliable absolute Unix seconds and relative seconds
are combined conservatively (never before either), anchored to observation and
floored at observation plus 60 seconds. Unusable or absent reset hints mean unknown
restoration: hold until an explicit scoped one-shot retry. Ordinary interactive
`retry` and explicit `retry T` can authorize that same one-shot continuation before
a known deadline too. Admission wakes the owner and schedules a normal pass
immediately, retaining the exact execution/session/WIP and all independent gates.
Repeated exhaustion writes a new observation/deadline; restart, elapsed time with
unknown restoration, or configuration/model changes cannot release it. This is the
bound execution's hold, not an account registry, quota counter or provider probe.
Silent in-process waits remain subject only to the existing watchdog; TASK-286
owns their correction.
The service's interruptible wait uses the freshly published owner observation to
shorten its interval only to a future deadline, with its existing floor. An expired
deadline behind independent workflow refusal uses ordinary wait/wake semantics;
idle timing does not query SQLite continuation authority.
Held continuation retains the singleton execution, admitted base and dirty checkout;
started-attempt classification prevents unlaunched REWORK/transfer supersession.
Final product drift retains the ordinary running-worker checkpoint policy. Forced
stop holds for explicit retry; forced restart retains the hold/due observation.
RESET uses the settled-worker disposition and invalidates the old subject.

`OpenCodeAdapter.prepare(session_id=...)` stages current scoped tools/config for
each launch and passes only explicit `--session`. The decoder keeps expected and
observed session identities separate and refuses a mismatch at the first event.
Continued configuration pins `compaction.prune=false`, retaining ordinary automatic
compaction. Missing sessions use ordinary failed-attempt/checkpoint handling; no
fresh/fork/fallback conversation is inferred. This preparation seam supplies no
cross-execution continuation authority; TASK-300 must establish its own completed
predecessor attribution before opting in. Advisory telemetry remains per launch.

Machine and human status expose derived continuation kind, state, reason, known or
unknown allowance restoration and due time
beside independent workflow/owner blockers. Read-only IPC stays available. A ticket
amendment or abandonment refusal does not discard WIP or free the bound slot.

The focused continuation proof is maintained in the existing
`test_worker_attempt_store.py` budget/transaction witness and
`test_no_start_retry.py` owner/reopen witness. The latter runs inert JSONL workers
in real delegated containment, including first-return/admission cuts, held lifecycle
and RESET, workflow blockers, the bounded interruptible wait, and failed-checkpoint
exits for missing or mismatched sessions. The existing advanced REWORK admission
witness in `test_rework_handoff.py` also covers held same-base/transfer product drift.
Run the installed CLI seam independently with
`DEVLEGATE_LIVE_OPENCODE=1 ./dev test -q
'tests/test_diagnostics_plugin.py::test_live_opencode_loads_hook[continuation]'`.
Its provider is a loopback HTTP fixture; it proves explicit same-session launch,
fresh report tools, disjoint old/new event IDs and missing-session refusal without
external provider requests. These boundaries do not substitute for each other.

The `allowance-known-manual` owner/reopen case extends this native witness with
independent CLI processes, a real terminal for interactive selection, served IPC,
and the real owner's interruptible wait. The reproduced interactive failure was
`devlegate: service error: service retry candidates are not ready`: the service
blocker handler discarded discovery already validated by its scheduler. Explicit
target discovery could still bind the execution, but an accepted retry's wake was
cleared by the following wait, delaying dispatch until the next polling interval.
The handler now retains discovery for the identical validated blocked plan. A
newly returned bound `agent_pending` hold obtains fresh guarded discovery, since
its pre-launch plan cannot describe the new interruption. Idle and post-worker
recovery blockers do not query retry authority. An accepted exact grant receives its normal
scheduler pass before waiting again.
The witness checks one launch per request, a fresh hold after another terminal
429, and one final report/checkpoint in the same execution. This reproduces a
source defect with an inert provider. The operator subsequently supplied the same
stderr; the operator's installed CLI/service artifact identities remain unverified.

### Ordinary return crash-cut audit

The integrated schema-24 return transaction already closes the schema-23 O00 R1
report-loss window. The owner calls `record_worker_return` for a started, observed
return with its captured boundary stamp, passing the exact pending report and any
eligible provider interruption. `_replace` validates the current attempt,
admission, revision and report identity, then commits the native return and report
in one transaction. Retirement settlement remains a separate write. Reopen consumes
that known return through `_recover_known_worker_return`; optional provider
continuation is selected from its native interruption, not inferred from an
ordinary failed or missing claim. No new marker, schema or runtime change was
needed for this audit.

The maintained real-service witness is:

```sh
./dev test -q -s tests/test_cli_topology.py::test_real_service_durable_worker_return_recovers_without_resume
```

It SIGKILLs the real owner immediately after the first-return SQLite commit,
immediately after retirement settlement, or after the remaining `post-worker`
marker. At first acceptance it covers success, a nonzero process exit, an invalid
claim and no claim; the later cuts reuse success without a Cartesian matrix.
Each cut precedes checkpoint formation. The reopened owner retains the exact
prior report except for its subsequently filled checkpoint/publication fields,
one execution, one checkpoint and one final published report. The test counts
supervisor entries independently in **both** owner processes and actual child
invocations in a shared append-only fixture file. It cannot pass merely because
the final state happens to match after a relaunch.

Local diagnostic measurements, excluding fixture construction and engine
construction, count completed `SQLiteRuntimeStore._commit` operations from driver
instrumentation through observed idle settlement. The original post-worker
witness measured 9 first-owner + 13 reopened-owner commits before the proof
extension; after extension it again measured 9 + 13. First-return cuts measured
7 + 14 for each report shape; settlement measured 8 + 13. Every case measured
supervisor launches 1 + 0 and one child invocation. These are integrated recovery
path counts, not a reproduction of the historical schema-23 uninterrupted
26-commit interval or a claimed 26-to-24 optimization. Runtime writes are unchanged.

The nearest retirement-hold/acknowledgement witnesses in
`test_worker_retirement.py` remain independent: they prove rolled-back first-return
evidence stays unknown, exact retirement gates later effects, and replaced or
contradictory boundaries refuse recovery/RESET/force retry. The native store
atomicity and provider-continuation owner/reopen witnesses also remain. This
extends the existing topology case from one to six collected cases (net +5),
without retiring or merging other tests. Post-worker workspace/submodule integrity
refusal retains its separate control-recovery witness.

### Independent process and disposition boundary

The supervisor still serializes its launch gate against drain, refuses concurrent
registration for an execution and allocates containment using the admitted
`launch_id`. Identity, reports, prompts and logs retain execution attribution.
Linux joins the cgroup before workload exec. Its optional later identity
acknowledgement is **not** a production pre-exec barrier; cooperative test-provider
acknowledgement files must not be mistaken for one.

Restart retirement checks the captured leader's boot/start/group/session before
giving the provider signalling permission. A reused PID is not permission to
signal its replacement. After the provider reports absence, the supervisor also
waits boundedly for exact leader absence. A live captured leader outside an
empty/missing boundary is contradictory evidence: HOLD without signalling or
recording retirement. Unknown root, membership, leader or descendant state also
holds. Ordinary return still independently waits for leader and containment;
stdout EOF, matching Git HEAD or an empty Python registry proves none of these.

Linux now distinguishes `empty` (an existing boundary with exact observed
`populated 0`) from `absent` (the boundary is gone). `destroy` opens the owned
directory without following symlinks, verifies its device/inode, rechecks empty
membership in each nested cgroup and removes children bottom-up. It never unlinks
controller files. Removal is bounded by one second and 128 child groups, with
short EBUSY retries; unknown/populated/replaced boundaries remain HOLD. Lost-owner
and watchdog recovery must finish boundary destruction before recording absence;
watchdog cleanup additionally uses its captured boundary stamp. An empty path
without a pre-existing exact allocation stamp remains HOLD: root/boot/path alone
cannot identify its current occupant. Independent destruction by the original
allocation handle can subsequently establish absence. Recovery never opens a
fresh empty occupant and adopts its inode as ownership proof.

A returned attempt's saved result never authorizes killing a contradictory live
member or an escaped/reused leader. FORCE RETRY rejects a known return before
any recovery effect. RESET uses the same no-signal, saved-stamp retirement as
normal known-return recovery, including a genuinely known fast return without
captured PID; it may then discard the semantic result under its exact authorized
disposition. Settlement's native fast-exit stage projection is reflected locally
before RESET compares its coordinator state, without another authority/write.

Settled predecessor facts are immutable historical attribution. Reading them for
handoff does not require the old boot/root inode to equal a newly configured
launch root. It still refuses contradictory live or indeterminate observations,
and grants no signal or historical SQL mutation permission. Unsettled recovery
continues to require exact current launch-root/boot and captured process birth.

Real delegated Linux tests reproduce the empty-nested-cgroup rmdir failure class,
prove bounded transient/stuck EBUSY behavior and compose known completed workers,
temporary retirement failure, scheduler repetition, SQLite reopen and later
publication with one worker invocation. They preserve an unrelated live process
and HOLD a contradictory live boundary member. This substantiates a possible
failure mechanism, not the unobserved contents of earlier service boundaries.
Boot-change semantics are injected evidence tests; no actual reboot is claimed.

RESET's immutable disposition names its exact resource/execution/cycle and the
selected native `worker_launch_id` (null when no launch was admitted). It verifies
that reference and the native identity before retirement, including after owner
reopen; it does not derive permission from an allocation key alone or from the
aggregate's empty identity projection. Already-settled attempts are re-observed
before disposition. A never-launched RESET writes no synthetic attempt, identity,
return or retirement. Attempted admission, including a closed gate, is not an
unlaunched advanced installation. Unknown launch outcome preserves the workspace.

### Actual reader switch

The native binding queries serve workspace-head source selection, unlaunched
installation/handoff, reviewed continuation, forced retry, formation/publication,
recovery/quiescence, RESET, drop/abandonment/terminal cleanup and the indirect
historical inspection, Change Explorer and source-packaging paths. Those paths
no longer read or discover worker operation files. Actual OS observation remains
in supervisor/runtime recovery, handoff, watchdog and lifecycle boundaries.
Old file-mutation fixtures are retired; still-valid WIP, independent-root,
source/report and refusal tests use native facts or real pre-commit cuts.

## Durable operational file inventory

This inventory records the worker/schema-20 cut, with the pin/schema-21 and
[scratch/schema-22](scratch-transfer-work.md) dispositions updated below.

Paths are relative to their owning state/workspace root. Retention describes the
actual consumer, not permission to delete external evidence.

| Family | Producer / consumer / authority / lifetime | Disposition |
| --- | --- | --- |
| Former `bindings/.../worker-intent.json`, numbered attempts, receipts, `worker-retired.*.json`, `worker-stall.*.json` | Former generic `ResourceBinding` operation writers and owner/recovery/cleanup/historical readers. | **Removed** with discovery, serialization and duplicated admission. Unique facts are native typed relations, not a SQL journal. Existing external files are untouched and unread. |
| Native worker facts and aggregate projection | Owner-only SQLite transactions; supervisor/runtime, resource/source/history consumers. Retained exact admission/identity/outcome/stall observations. | **Deduplicated**: replaces both the old admission relation and file protocol; removes stored aggregate process identity and stall decision. Not current external liveness proof. |
| Former pin `intent.json`, `local.json`, `remote-intent.json`, `remote.json` | `abandonment_refs.create_pin` / `publish_pin`; exact owner/recovery/disposition and historical readers. | **Removed in schema 21**: one native preservation identity and monotonic effects; cycle/generation/remote attribution derives from existing subjects. See [pin inventory and measurements](native-pin-work.md). Actual Git refs/objects remain. |
| Former `transfers/<attempt>.json`, `<attempt>.released.json`; native scratch directory and released grave | `ImplementationTransfer._observe` / `release`, shared transfer callers. | **Files removed in schema 22**. Installation supplies lineage/result custody; only random storage and cleanup disposition survive in `transfer_scratch`. Unknown/WIP pools remain in place. Native Git/index/alternate proofs remain independent. |
| `prompts/<execution>.json` | `worker_prompt` writes exact private payload/components/digest/review binding and constructed/sent diagnostics; `prompt_journal` validates bounded explicit inspection. Retained by exact execution. | **Content exception**. Delivery diagnostics confer no launch, retirement, success or retry authority. |
| Kernel cgroup membership/events/kill files | `ExecutionContainment`, supervisor, watchdog and recovery; actual boundary/device/inode observations through independently proved retirement and normal boundary destruction. | **Native observation exception**. Retain exact leader/group/descendant and foreign/replaced/indeterminate refusal gates. |
| Test provider state, `.pid`, `.exit`, `.members`, `.identity-ack` | Durable deterministic monitor and cooperative CLI fixtures; process handoff/diagnostics surviving test owner restart. | **Test-only handoff exception**. Not enduring production owner facts; no SQL writer is handed to the process. |
| Worker tool/config files, evidence manifests, sockets and analysis scratch | Supervisor, `evidence_worker`, change/blackboard/evidence channels; exact content or authenticated IPC endpoints, bounded by worker/channel lifetime. | **Payload/handoff exception**. Analysis remains its separate one-shot protocol; no analysis/pin/transfer redesign here. |
| `lifecycle/<state-key>.<request-digest>.json` and latest-outcome file | Host daemon/lifecycle receipt writer under authority fd; CLI exact stop/restart waiter and native-install inventory. Instance/request outcome and across-exec handoff outlive the retiring owner. | **Separate host-process boundary**. Later evaluate latest-view deduplication independently; host receipt is not worker-retirement proof. |
| Diagnostic/installation JSON and project alias registry | `service_diagnostics`, `host_installation`, `project_registry`; CLI/installation/status and host/user configuration consumers. | **Separate configuration/diagnostic lifetime**. No worker authority. |
| Generated project-template source manifest | `agent_protocol` source/template installation and upgrade readers. Identifies generated payload sources. | **Content/configuration exception**, not operational launch permission. |
| Execution reports, reviews, reset audit, abandonment manifests and drop disposition blobs/refs | Execution-result and lifecycle writers; published control Git plus inspection/source/cleanup consumers. Immutable published evidence or retained preservation artifacts. | **Git content exception**. Preserve actual artifacts and attribution; these are not the removed local operation journal. |
| Operational/service/worker logs and SQLite WAL/SHM | Logging and SQLite durability/recovery; diagnostic and native database consumers. | **Justified content/native durability**. Preserve. Other coordinator/reconciliation/analysis JSON in SQLite remains owned by its existing protocol. |

The current [TASK-258 conformance inventory](filesystem-persistence-conformance.md)
rechecks these retained exceptions and records the separately admitted complete
Blackboard store replacement. Scratch fact/recovery is in [scratch custody](scratch-transfer-work.md);
the integrated [pin inventory](native-pin-work.md) records the preceding cut.

## Comparable effect measurement

`tools/measure_worker_attempt_protocol.py` reuses the existing disposable
Git/control fixtures and SQLite/Git trace instrumentation. It runs real contained
reporting workers for ordinary launch/retirement, closed admission plus retry in
the same execution, and owner loss after identity commit followed by independent
process exit, reopen and WIP continuation in a new execution. Startup, external
exit and background cleanup are separately bracketed. Run once per source tree
in a fresh process, with materialized existing NanoYAML sources:

```sh
python3 tools/measure_worker_attempt_protocol.py --source SOURCE \
  --fixtures NEW_DISPOSABLE_DIRECTORY --output RESULT_JSON
```

The comparable admitted baseline is product
`6a73d2c92fa174109ed94f7708cabbafcea98c84` (schema 19), materialized with
`git archive`, not a production migration. The worker reports retain exact
commands/results. Measurements count owner Python metadata/JSON/fsync/discovery
calls, Git subprocesses, SQLite connections/trace callbacks/changed rows/schema
validations and elapsed time. They exclude Git/SQLite/kernel internal syscalls,
child-process internals and fixture construction. Trace callbacks can repeat a
statement for triggers; row effects include trigger effects. Timing is a local
sample, not a latency guarantee.

Historical, pre-retirement-correction sequential Linux/Python 3.14 sample with
real delegated cgroups (baseline →
native), excluding fixture creation and the separately reported phases:

| Owner interval | Seconds | Worker file reads / writes | Glob calls / worker entries | JSON file load / dump calls | Python fsync | stat / lstat calls | scandir |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Ordinary launch, retirement, formation and publication | 3.583 → 3.472 | 65/3 → 0/0 | 50/41 → 0/0 | 65/5 → 0/2 | 24 → 15 | 365/3228 → 353/2402 | 82 → 32 |
| Closed admission | 1.186 → 1.092 | 2/2 → 0/0 | 10/1 → 0/0 | 2/3 → 0/1 | 12 → 5 | 135/1112 → 140/1054 | 29 → 19 |
| Retry after reopen, same execution | 3.247 → 3.081 | 118/3 → 0/0 | 54/95 → 0/0 | 118/5 → 0/2 | 21 → 15 | 407/4027 → 368/2565 | 86 → 32 |
| Recovery and continuation after independently observed exit | 3.734 → 3.348 | 93/4 → 0/0 | 68/59 → 0/0 | 92/6 → 0/2 | 24 → 15 | 431/4217 → 417/3055 | 108 → 40 |

Metadata counts include path resolution and depend on fixture path depth.
Remaining JSON file dumps above are prompt payload/delivery diagnostics. Other
owner JSON `loads` calls fall 79→16, 6→5, 131→15 and 104→15 respectively;
`dumps` calls stay 42, 25, 41 and 41. `json.load` internally invokes `loads`, so
these API counters must not be added as independent serialized documents.

| Same owner interval | SQL connections | SQL trace callbacks | SQL row effects | Schema validations | Git subprocesses |
| --- | --- | --- | --- | --- | --- |
| Ordinary | 258 → 273 | 2306 → 2469 | 50 → 52 | 251 → 266 | 295 → 292 |
| Closed | 82 → 83 | 746 → 768 | 20 → 21 | 79 → 80 | 118 → 115 |
| Retry | 287 → 302 | 2504 → 2675 | 34 → 37 | 279 → 294 | 298 → 295 |
| Recovery/continuation | 313 → 339 | 2719 → 2985 | 37 → 40 | 303 → 329 | 349 → 346 |

The three eliminated Git commands in each interval are one `rev-parse` and two
`remote` reads formerly needed by the file-effect directory path. Mutating Git
command counts are unchanged: ordinary has two commits/two pushes/one update-ref,
closed has no commit/push and one update-ref, retry/recovery have two commits/two
pushes and no update-ref. Fetch counts are 4, 2, 4 and 6 respectively, unchanged;
worktree, submodule, staging and tree-writing command counts are also unchanged.

Native SQL costs **increase**: unique admission/identity/outcome writes replace
file effects, active aggregate reads reconstruct native worker projections, and
workspace reads acquire coherent snapshots. Commit counts are 29→31, 10→11,
26→29 and 28→31. This is not a general SQLite tuning change or a claimed latency
speedup. Exactly one process runs for ordinary and closed/retry; closed/retry now
retains two distinct native attempts instead of one admission plus numbered files.
Recovery retains two exact execution/attempt rows and runs one original worker
plus one policy-authorized continuation, with no replay of the original launch.

Separately: fresh owner startup used 2 connections/2 schema validations/3 Git
commands and 100→105 SQL callbacks (new declarations), with 9 stat/31 lstat calls
and no Python JSON/fsync/discovery effect. Its three baseline/native timings were
2.044/2.047, 2.087/1.957 and 1.901/2.278 seconds. Reopen used 4 connections/4 schema
validations/3 Git commands, 37→37 callbacks after a closed admission and 37→39
after identified owner loss; timings were 0.025/0.014 and 0.017/0.027 seconds.
External exit took 0.203/0.190 seconds, one remaining event JSON decode, and no
Git/SQL effect. Ordinary background had no effect; retry/recovery background used
6 connections, 60 callbacks, 1 row effect, 3 schema validations and 30 Git commands
on both versions (0.159/0.167 and 0.151/0.138 seconds).

Test-only delta is separate: owner fixtures use the existing durable deterministic
provider, and native lower-boundary fixtures run real contained processes instead
of manufacturing retirement receipts. Its monitor/handoff files and subprocess
costs are not production effects in the Linux measurement. Native constraint,
restart/rollback and real owner/process/IPC regressions replace obsolete mutable
worker-file corruption tests. No production pin, transfer or analysis protocol
was changed to obtain these results.

A repeat sequential sample reproduced every filesystem, serialization, SQL and
Git count in the two owner-interval tables. Baseline → native elapsed seconds were
3.513 → 3.673 (ordinary), 1.205 → 1.115 (closed), 3.713 → 3.379 (retry) and
3.236 → 3.756 (recovery/continuation), reinforcing that the eliminated file protocol
is not a latency guarantee. The baseline materialization was independently checked
against all 278 admitted-base regular files under `src`, `tests`, `tools` and
`docs`; all Git object hashes matched. Startup, reopen and background counts also
reproduced; external-exit timing and event decoding varied with process completion.

### Retirement-corrected measurement

The same instrumentation was rerun on the corrected native implementation with
real delegated cgroups. Relative to the historical native column above:

| Owner interval | Seconds (current sample) | stat / lstat | scandir | SQL connections / callbacks / row effects / schema validations | Git subprocesses |
| --- | --- | --- | --- | --- | --- |
| Ordinary | 5.924 | 357 / 2402 | 33 | 273 / 2469 / 52 / 266 | 292 |
| Closed admission | 1.870 | 140 / 1054 | 19 | 83 / 768 / 21 / 80 | 115 |
| Same-execution retry | 4.854 | 372 / 2565 | 33 | 302 / 2675 / 37 / 294 | 295 |
| Recovery/continuation | 4.775 | 432 / 3065 | 42 | 343 / 3018 / 40 / 333 | 346 |

Worker file reads/writes, glob calls and worker discovery entries remain **zero**
in all four intervals. JSON file load/dump counts remain 0/2, 0/1, 0/2 and 0/2;
Python fsync remains 15, 5, 15 and 15. Git read/mutation counts, SQL row effects and
commit counts are unchanged from the prior native sample. Ordinary/retry each add
one owned-cgroup scan and four stat calls. Recovery adds two scans, 15 stat/10
lstat calls and four SQL connections/schema validations (33 trace callbacks),
including checking whether an exact known return is pending and independently
retiring the old empty boundary. These are increased proof costs, not journal
discovery. Sampling alongside focused tests affects elapsed time; no latency
improvement is claimed.

Startup remains 2 connections/105 callbacks/2 schema validations/3 Git commands
with no filesystem serialization/fsync/discovery effect (3.340–5.302 seconds).
Reopen remains 4 connections/37 or 39 callbacks/4 validations/3 Git commands
(0.026–0.028 seconds). External exit is separately observed as empty membership,
not completed boundary destruction: 0.085 seconds, three stat calls, one event
decode, no Git/SQL effect. Ordinary background remains effect-free; retry and
recovery background remain 6 connections/60 callbacks/1 row effect/3 validations/
30 Git commands (0.250/0.200 seconds). Test bootstrap/monitor costs remain separate
from these production-provider owner intervals. The exceptional known-return
HOLD adds one atomic report/return transaction and bounded independent retirement
observations; it adds no transaction to an ordinary successful retirement.
