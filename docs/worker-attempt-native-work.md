# Native worker attempts after G5

## Production boundary

Fresh schema 20 replaces `execution_worker_admission` and the worker operation
JSON family. There is no migration, old-file reader, history synthesis or external
file cleanup. Quiesce an incompatible installation with its admitting runtime;
preserve its SQLite/WAL, WIP and independent evidence. TASK-258 still owns the
other persistence families and final conformance; this is its worker slice.

`worker_attempt.py` defines the typed facts and constraints installed by
`SQLiteRuntimeStore`. `ResourceBinding` now exposes worker-specific native
admission, identity, settlement and historical queries. The generic operation
dispatcher, intent/receipt serializer, directory enumeration, sequence
reconstruction and journal-derived allocation key are removed. A worker launch
does not create a binding directory. Pin/transfer producers still need the
shared safe-path and immutable-file helpers; they remain separate owners.

### Facts and transactions

| Relation / transition | Required fact and permission |
| --- | --- |
| `worker_attempt`: admission | Execution FK (therefore immutable cycle), resource generation FK, positive per-execution attempt ordinal, unique 32-hex `launch_id`, immutable technical START, admission owner revision, expected containment ID, launch-root device/inode/path and boot. An immediate owner-CAS transaction commits before external allocation/spawn. The open cycle's exact latest execution, current custody and linked settled installation are required. |
| `admitted` → `identified` | Exact execution/boot/containment match; captured PID = PGID = SID and process birth become immutable. The owner's commit precedes its identity acknowledgement. |
| `admitted` → `closed` | Supervisor admission closed before allocation/process. Only this state and a proved rejected launch permit a subsequent attempt in the same execution. |
| `admitted` → `launch-failed` | A definitively rejected `Popen`, with the exact allocated boundary independently proved empty and destroyed. Missing callbacks, allocation errors or unknown spawn acknowledgements do not establish this outcome. |
| `admitted` → `fast-exit` | A process started but exited before captured identity; a known return code and independently proved containment retirement are required. This is a started lifetime, not retry permission. |
| `identified` → `retired` | Exact independently observed leader and containment retirement; preserve identity and any known return code. Recovery/RESET can leave return code unknown. A SQL row never proves present OS liveness or absence. |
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

Paths are relative to their owning state/workspace root. Retention describes the
actual consumer, not permission to delete external evidence.

| Family | Producer / consumer / authority / lifetime | Disposition |
| --- | --- | --- |
| Former `bindings/.../worker-intent.json`, numbered attempts, receipts, `worker-retired.*.json`, `worker-stall.*.json` | Former generic `ResourceBinding` operation writers and owner/recovery/cleanup/historical readers. | **Removed** with discovery, serialization and duplicated admission. Unique facts are native typed relations, not a SQL journal. Existing external files are untouched and unread. |
| Native worker facts and aggregate projection | Owner-only SQLite transactions; supervisor/runtime, resource/source/history consumers. Retained exact admission/identity/outcome/stall observations. | **Deduplicated**: replaces both the old admission relation and file protocol; removes stored aggregate process identity and stall decision. Not current external liveness proof. |
| Pin `intent.json`, `local.json`, `remote-intent.json`, `remote.json` | `abandonment_refs.create_pin` / `publish_pin`; `require_pin`, drop/force/recovery and abandonment publication/inspection. Exact generation/ref/head/remote attribution retained as preservation evidence. | **Remaining slice**: native unique pin effect facts; preserve actual Git refs/objects. No pin protocol change here. |
| `transfers/<attempt>.json`, `<attempt>.released.json`, scratch directory and released grave | `implementation_transfer.ReworkTransfer._observe` / `release`, transfer callers and unlaunched-install proof. Scratch identity, consumed candidate and release attribution; native Git/index content has independent postconditions. | **Remaining slice**: deduplicate against relational aggregate/reconciliation/application facts. Preserve unresolved scratch content; do not relocate it just to eliminate JSON. |
| `prompts/<execution>.json` | `worker_prompt` writes exact private payload/components/digest/review binding and constructed/sent diagnostics; `prompt_journal` validates bounded explicit inspection. Retained by exact execution. | **Content exception**. Delivery diagnostics confer no launch, retirement, success or retry authority. |
| Kernel cgroup membership/events/kill files | `ExecutionContainment`, supervisor, watchdog and recovery; actual boundary/device/inode observations through independently proved retirement and normal boundary destruction. | **Native observation exception**. Retain exact leader/group/descendant and foreign/replaced/indeterminate refusal gates. |
| Test provider state, `.pid`, `.exit`, `.members`, `.identity-ack` | Durable deterministic monitor and cooperative CLI fixtures; process handoff/diagnostics surviving test owner restart. | **Test-only handoff exception**. Not enduring production owner facts; no SQL writer is handed to the process. |
| Worker tool/config files, evidence manifests, sockets and analysis scratch | Supervisor, `evidence_worker`, change/blackboard/evidence channels; exact content or authenticated IPC endpoints, bounded by worker/channel lifetime. | **Payload/handoff exception**. Analysis remains its separate one-shot protocol; no analysis/pin/transfer redesign here. |
| `lifecycle/<state-key>.<request-digest>.json` and latest-outcome file | Host daemon/lifecycle receipt writer under authority fd; CLI exact stop/restart waiter and native-install inventory. Instance/request outcome and across-exec handoff outlive the retiring owner. | **Separate host-process boundary**. Later evaluate latest-view deduplication independently; host receipt is not worker-retirement proof. |
| Diagnostic/installation JSON and project alias registry | `service_diagnostics`, `host_installation`, `project_registry`; CLI/installation/status and host/user configuration consumers. | **Separate configuration/diagnostic lifetime**. No worker authority. |
| Generated project-template source manifest | `agent_protocol` source/template installation and upgrade readers. Identifies generated payload sources. | **Content/configuration exception**, not operational launch permission. |
| Execution reports, reviews, reset audit, abandonment manifests and drop disposition blobs/refs | Execution-result and lifecycle writers; published control Git plus inspection/source/cleanup consumers. Immutable published evidence or retained preservation artifacts. | **Git content exception**. Preserve actual artifacts and attribution; these are not the removed local operation journal. |
| Operational/service/worker logs and SQLite WAL/SHM | Logging and SQLite durability/recovery; diagnostic and native database consumers. | **Justified content/native durability**. Preserve. Other coordinator/reconciliation/analysis JSON in SQLite remains owned by its existing protocol. |

Remaining TASK-258 slices, in order: (1) pin ownership/local/remote publication
facts, (2) scratch-transfer intent/release deduplication against existing native
facts, (3) final producer/consumer conformance and justified content/host handoff
exceptions. These are proposals, not changes adopted in this worker slice.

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

One sequential Linux/Python 3.14 sample with real delegated cgroups (baseline →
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
