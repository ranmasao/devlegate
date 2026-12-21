# Worker attempt persistence: staged implementation

## Status and boundary

This is unfinished post-G5 work for TASK-258. `worker_attempt.py` contains a
typed relational model and owner transaction primitives. Its declarations are
**not installed by the production store**, and no live owner calls these
primitives. Tests install them explicitly alongside the existing fresh schema.
The worker JSON protocol and `execution_worker_admission` remain live. There is
no migration, old-file adapter, or external-data cleanup.

The live supervisor now distinguishes a definitively rejected `Popen` from an
unknown spawn acknowledgement. `ExecutionContainment.spawn` raises
`ContainmentSpawnRejected` only when `Popen` raises an OS initialization error
after reaping its child. `_run_opencode` additionally observes the exact boundary
empty and destroys it before returning a retryable, not-started retired result.
An ordinary provider error cannot authorize boundary destruction or a retry;
`WorkerSupervisor.run` no longer treats a missing started callback as retirement
proof after allocation failure. A joiner that started and then failed workload
exec remains a started lifetime, even without captured process identity.

These are live process-proof corrections needed by the native `launch-failed`
transition, **not the owner persistence switch**. The store still does not install
the staged tables, and no worker file mechanism has been removed. The RESET
failure/reopen/retry regression now uses the real supervisor, a real rejected
`Popen`, kernel cgroup retirement and a real reporting worker rather than mocked
retirement booleans. It proves one workload launch under the same execution after
reopen and checks its report and Git contribution. Real cgroup tests additionally
cover a populated rejected-spawn boundary and a started joiner exec failure;
durable test-provider processes cover lost spawn acknowledgement and foreign
allocation without inferred retirement. Real cgroup tests skip explicitly on
hosts without delegation.

The live implementation launcher now passes a distinct launch allocation key to
`WorkerSupervisor.run`. Process identity, report, prompt and log attribution keep
the execution ID. Watchdog root observations, lifecycle retirement and RESET's
captured launch evidence select the same exact allocation key. Retirement checks
the captured leader's boot/start/group/session before allowing the provider to
signal it; an absent or reused PID permits observation only, never termination
of its replacement. A second simultaneous launch cannot replace the supervisor's
active entry for the same execution.

**Transitional only:** while the old journal is still authoritative, the key is
derived from its immutable execution/sequence pair, without another persisted
record or new journal field. `ResourceBinding.worker_launch_key` must be deleted
when the native attempt's `launch_id` becomes the sole allocation key. This is
not a file-to-SQL switch or a supported old-file compatibility path.

Do not install the new schema or switch just the launch writer: every retained
reader and the runtime worker projection must switch at the same boundary.
The staged model does not itself enforce the existing execution-admission,
custody-release, RESET, publication, or aggregate-state transaction boundaries.
Its isolated constraint tests are not evidence of live lifecycle conformance.

## Model derived from the launch/return consumers

`runtime._record_worker_identity` captures identity before the supervisor's
optional acknowledgement. The launch `finally` block separately records
retirement. `WorkerAdmissionClosed` has no process; a returned run can instead
report no process started, a fast process without captured identity, or an
identified process. These are different outcomes.

| Native fact | Columns / invariant |
| --- | --- |
| `worker_attempt` admission | Exact execution FK (therefore immutable cycle), resource generation FK, per-execution attempt ordinal, unique launch key, immutable START, admission owner revision, expected containment and launch root/device/inode/boot |
| Captured identity | PID = PGID = SID, process start time, and admission's exact execution/boot/containment; initially absent and subsequently immutable |
| Known outcome | `admitted` is unknown; `identified` is not retired; `closed` means admission closed before launch; `launch-failed` means safely observed failed launch; `fast-exit` requires known return code and independently proved retirement; `retired` retains captured identity and optionally a known return code |
| `worker_attempt_stall` | Exact execution/attempt FK, decision owner revision, finite nonnegative idle interval, containment device/inode; launch/root/process facts are referenced rather than serialized again |

Only closed admission or safely failed launch permits another attempt under the
same execution. A fast exit or retired process does not grant another launch.
An attempted admission is not an unlaunched installation, even when it closes.
No state implies success or a worker claim. Unknown remains HOLD.

The launch-root device/inode and boot fields describe the delegated containment
root for its native process-proof consumer. They are not a workspace continuity
witness. They cannot establish cross-boot retirement, justify a destructive
stopped-copy cleanup, or turn a missing process/containment into a retryable
failed launch. Native integration must keep this boundary explicit.

`admit_attempt`, `identify_attempt`, `advance_attempt`, and `record_stall` begin
an immediate transaction and compare the current owner revision. Commit remains
the existing store's responsibility, before external effects/acknowledgement.
Identity, outcome, and stall writes reject stale subjects, replacement and
conflicting completion; rollback is explicit on failure. Reads permit historical
subjects. Triggers deny historical mutation after current execution/custody
permission changes. Operator disposition is not yet implemented and is not
implicitly authorized by these primitives.

Tests cover actual SQLite rollback, independent connections and fresh-process
reads across committed/uncommitted identity and retirement cuts. The real cgroup
test separately captures `/proc` identity and observes exact containment empty
and leader absence before recording retirement. A row is never used as proof
that the OS is currently absent. Constraint-only tests use synthetic identity
values and make no OS-liveness claim.

### Process boundary to preserve

`WorkerSupervisor.run` closes admission under its supervisor lock and registers
the execution before `ContainmentProvider.create`/spawn. Production
`ExecutionContainment.spawn` runs an isolated joiner that joins the cgroup before
exec. It does **not** wait for durable identity registration before executing
workload code. `_run_opencode` starts prompt delivery before capturing identity;
its later `acknowledge_identity` call is optional. The durable deterministic test
provider supplies an acknowledgement file for cooperative test workers, not a
production execution barrier. Keep the supervisor admission gate, exact native
containment and conservative unknown-outcome behavior; do not assume that test
acknowledgement files establish a production guarantee.

The live launcher uses the distinct attempt allocation key for retries, while
process identity and reports retain the execution ID. RESET reopen, lifecycle
retirement and stall observation use that same key, rather than an execution-only
containment path. Analysis workers retain their independent one-shot analysis
execution allocation contract. Native integration must replace the transitional
journal-derived key with the exact admitted row's immutable `launch_id` at all
these call sites together. No additional key needs to be added to coordinator
JSON or to RESET's immutable admission.

## Actual post-G5 file inventory

Paths below are relative to their owning state/workspace root. Classification
describes the intended worker slice or a remaining TASK-258 investigation, not
authorization to change another protocol.

| Family | Actual producer / consumer / authority / lifetime | Disposition |
| --- | --- | --- |
| `bindings/.../worker-intent.json`, `worker.<sequence>-intent.json`, corresponding receipts, `worker-retired.*.json`, `worker-stall.*.json` | `ResourceBinding.begin_operation`, `finish_operation`, retirement/stall methods; owner runtime, RESET and indirect recovery/formation/cleanup/source readers. Owner launch/identity/outcome authority retained for historical execution proofs. `_attempts` enumerates directories and reconstructs sequence. | Remove, together with generic worker operation dispatch, discovery and receipt validation. Replace unique facts with native attempts; delete no pre-existing external files. **Still live.** |
| `execution_worker_admission` in SQLite | `runtime_store.admit_worker_operation`; workspace-head producer selection, unlaunched classification and formation admission. Exact cycle/custody permission, but no launch identity or retry ordering. | Replace with attempt existence/identity queries, not a second admission effect. **Still live.** |
| Runtime worker fields in `runtime_state.payload` | `runtime._save_state`, recovery/status/IPC; `worker_identity`, execution stage and interruption fields currently participate in owner decisions as well as display. | Remove duplicated identity/outcome authority at integration. Retain only justified scheduler/projection state with documented transaction coupling. Do not remove unrelated aggregate state mechanically. |
| Pin `intent.json`, `local.json`, `remote-intent.json`, `remote.json` | `abandonment_refs.create_pin` / `publish_pin`; `require_pin`, runtime drop/force/recovery and abandonment publication/inspection. Exact generation/ref/head and optional remote endpoint prove pin creation/publication. Retained while preservation evidence is needed. | Separate effect owner: inventory and propose native unique pin facts later; keep actual Git refs/objects. No pin changes in this slice. |
| `transfers/<attempt>.json`, `<attempt>.released.json`, scratch directory and released grave | `implementation_transfer.ReworkTransfer._observe` / `release`; active/sequential transfer callers and `ResourceBinding.require_unlaunched_install`. Scratch identity, consumed candidate and attributed release; native Git/index content has its own postconditions. | Separate effect owner: later deduplicate against relational aggregate/reconciliation/application facts. Preserve scratch content needed for unresolved work; do not relocate it merely to eliminate JSON. |
| `prompts/<execution>.json` | `worker_prompt.write_worker_prompt_artifact` and `mark_worker_prompt_sent`; runtime and explicit prompt inspection. Private exact payload/components, digest, review binding and delivery diagnostic. Written before delivery, atomically updated after successful stdin delivery. | Justified private content/diagnostic exception. Not launch, retirement, success or retry authority. Keep content and attribution. |
| Real cgroup membership/events/kill interface | `ExecutionContainment`, supervisor, watchdog and observe-first recovery. Kernel boundary and device/inode identity, not owner journal files. Lifetime is the allocated containment, through proved empty and destruction. | Preserve independent native observation, exact leader/group/descendant handling, and refusal on foreign/replaced/indeterminate identity. |
| Durable deterministic provider's state, `.pid`, `.exit`, `.members`, `.identity-ack` | `execution_containment` test monitor and cooperative CLI fixtures; test-only process handoff/diagnostics surviving test owner restart. `.identity-ack` is a cooperative test boundary. | Test handoff exception, not enduring production owner authority. Do not translate it into SQL or claim a production gate from it. |
| Generated worker tools/config, evidence manifests and sockets | `worker_supervisor`, `evidence_worker`, change/blackboard/evidence channels; live worker reads payload or sends authenticated owner requests. Temporary workspace/tool directory and channel lifetime. | Payload/IPC handoff exception; owner remains the database writer. Do not store authentication handoffs as attempt facts. |
| `lifecycle/<state-key>.<request-digest>.json` and latest-outcome file | `daemon` / `lifecycle_receipt`; CLI exact stop/restart waiter and native-install inventory. Exact instance/request outcome and across-exec handoff; writes are serialized by authority fd. | Separate host-process boundary; retain here. Later evaluate latest-view deduplication independently of worker facts. A lifecycle file does not replace worker retirement observations. |
| Service diagnostic JSON, host installation JSON, project alias registry | `service_diagnostics`, `host_installation`, `project_registry`; CLI/installation/status readers. Diagnostics and user/host configuration outlive individual executions. | Justified separate lifetimes; not worker attempt authority. No change here. |
| Execution reports, reset audit, abandonment manifests and drop disposition blobs/refs | `execution_result`, ticket reset, abandonment publication/evidence, runtime drop paths; published control Git and inspection/source consumers. Durable published evidence or retained Git preservation artifacts. | Keep actual Git evidence/content. Do not classify Git JSON blobs as the removed local operation journal. |
| Operational/service/worker logs and SQLite WAL/SHM | Operational logging and SQLite; diagnostic readers and native database recovery. | Preserve logs and database durability mechanisms; they are not parallel worker authority. |

Shared `_read`, `_write_once`, `_publish_once`, `_safe_path` and directory fsync
helpers in `resource_binding.py` still have concrete pin/transfer callers.
Removing worker discovery does not justify deleting those helpers wholesale.

## Reader switch checklist and remaining slices

The native model is not a completed worker-family replacement. Next implement a
single live boundary covering:

1. Replace the old admission schema at the fresh-schema boundary, wire store
   transactions and exact launch-key queries, and remove old SQL predicates.
2. Switch runtime/supervisor admission, capture, return, retry, watchdog and
   shutdown persistence; replace the implemented transitional allocation key
   derivation with the admitted native attempt's `launch_id`.
   Replace duplicated aggregate worker authority and resolve acknowledgement
   loss by observing the exact native attempt plus OS, never blind replay.
3. Switch `ResourceBinding` and its workspace-head/unlaunched predicates;
   `checkpoint_formation`, `reviewed_continuation`, `active_transfer`,
   `transfer_transaction`, `recovery_workspace`, `recovery`, `clean_reset`,
   `ticket_reset`, abandonment admission, terminal/drop cleanup and runtime
   recovery/force/review paths. Preserve authorized RESET's exact resource/cycle
   disposition without manufacturing a launch/receipt for a never-launched row.
4. Audit status/IPC, `inspection` explicit prompt/source reads and
   `change_explorer` source selection. Inspection reconstructs the resource
   subject; the indirect `require_local`/expected-head paths must not retain a
   hidden journal read. Rewrite old receipt-mutation tests as real native
   boundary regressions, retaining useful WIP/independent-root protections.
5. Remove the worker file implementation and stale current documentation only
   after every live and retained path has switched. Run the required focused
   owner/process/IPC/Git/SQLite/lifecycle and historical checks.

Then propose separate TASK-258 slices for pin ownership/publication facts,
scratch-transfer intent/release deduplication, and final conformance of the
remaining justified content/host handoff exceptions. These are not changes
authorized by the present worker slice.

## Measurement boundary

No production mechanism has been eliminated yet: the new module is unimported
by live launch/inspection code. Production worker-journal discovery, serialization,
fsync, Git and SQL costs therefore have **no implemented persistence delta**. The new tests
add native table/trigger installation and real process/SQLite-cut coverage; the
fixture schema installation is test-only overhead.

Comparable before/after measurements remain required for ordinary
launch/retirement, closed-admission or failed-launch retry, and recovery /
continuation. Bound measurement to each owner effect after fixture/startup
preparation; separately count filesystem metadata/discovery, JSON operations,
file/directory fsync, Git reads/mutations, SQL connections/statements/affected
rows/schema validation and elapsed time. Report startup/background/test costs
separately. Do not label structural source counts or these staged SQL tests as
measured live performance improvement.

The rejected-spawn correction adds a bounded native emptiness observation before
destruction on a definitively rejected launch. Unknown provider failures now
preserve the boundary instead of attempting destruction. Ordinary launch/return
has no added observation from this correction. These are structural effect
differences, not the required comparable launch/retry/recovery measurements;
those measurements remain outstanding with the live persistence replacement.

The attempt-key change adds no durable record, SQL call, discovery scan or fsync
to the existing journal transaction. RESET and stall consumers derive the key
from the receipt they already read. It does add an independent `/proc` leader
observation before restart retirement may signal a captured PID. These are
structural observations, not before/after cost measurements. The closed-admission
regression now exercises the real supervisor drain gate and a real reporting
worker after reopen, rather than manufacturing a closed-admission exception and
a successful result. The failed-launch RESET regression observes two distinct
real cgroup allocations under the same execution and exactly one workload launch.
The retirement regression separately proves that a live worker survives both a
foreign launch key and mismatched captured process birth before exact authorized
retirement. None of these checks establishes completion of the native switch.
