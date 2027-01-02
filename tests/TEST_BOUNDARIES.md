# Test Boundaries

This document is the maintained test-proof map for the current Devlegate 0.5
architecture. It describes what a test proves, not merely the behavioral
scenario in its name.

Test resources created outside pytest's normal temporary tree must have an
explicit owner with deterministic teardown. Resources retained during a crash
or recovery test are still owned by that test and must be removed when it
finishes.

## Proof Model

The suite uses three runtime proof layers:

```text
engine tests       -> semantic state transitions and durable invariants
IPC tests          -> transport, dispatch, and owner handoff
subprocess tests   -> production service/CLI/process topology
```

A test proves only the strongest boundary it actually crosses. Real Git,
SQLite, worktrees, and subprocesses used as a test driver do not by themselves
prove service topology. Tests may inspect durable files directly from pytest;
that is observation, not a production client bypass.

### Recovery Trace Design

Recovery tests assert durable evidence, revision bindings, allowed writes, and
the ordering of proofs before the writes they authorize. A read-only Git probe
can be required for a particular proof, but unrelated observations may be
added as validation improves. Tests therefore record the exact mutating
operations and safety-critical order while avoiding snapshots of every
read-only command. This keeps recovery coverage sensitive to missing evidence,
missing reproof, or an unauthorized mutation without tying it to incidental
implementation traces.

Workspace-generation and control-lineage tests use evidence state, required
proof probes, write allowlists, and safety-critical order. Exact command
assertions in `test_git.py` cover
the Git adapter's public command construction, and effect-only sequences
remain where a transport or mutation order is itself the contract.

### Taxonomy

| Layer | Actual execution path | Proves | Does not prove |
| --- | --- | --- | --- |
| Pure/component | codecs, parsers, stores, helpers, private deterministic functions | Local input/output, validation, serialization, persistence mechanics | Service ownership, CLI/service process separation |
| Engine semantic | `ServiceEngine`/`Devlegate` constructed directly; direct methods or `serve()` in a test thread | State-machine decisions, admission rules, recovery algorithms, Git/state invariants, worker-result handling | Independent CLI process lifetime or OS crash topology |
| IPC/owner handoff | Real Unix socket and `UnixIPCServer`; for mutable claims, a real `ServiceEngine.serve()` owner thread | Framing, connection isolation, dispatch, owner-thread serialization, receipt behavior | Independent service process, SIGKILL/restart, CLI survival |
| Production topology | `LiveService` starts `python -m devlegate foreground`, real CLI subprocesses use the real socket, or `recovery_driver.py` starts the real service engine | Service authority, independent CLI/service lifetime, real socket lifecycle, process identity, crash/restart and persisted recovery | Nothing beyond the scenario and assertions actually made |

## Suite Map

The map groups tests by their proof boundary. Use pytest collection for the
current test-case inventory; this map does not prescribe fixed suite counts.

| Test family/file | Layer | What it proves | Boundary caution |
| --- | --- | --- | --- |
| `test_agent_protocol.py` | Pure/component | Init, render, manifest safety, deterministic bootstrap file handling | CLI bootstrap is not production service coverage |
| `test_ipc_protocol.py` | Pure/component | Frame limits, chunking, codecs, request/response shape validation | No socket server or owner loop |
| `test_ipc_client.py` | Pure/component plus small IPC transport doubles | Client response decoding, request IDs, uncertain mutable delivery and replay identity, view round trips | `serve_once` is a fake socket peer; it is not `ServiceEngine` owner proof |
| `test_runtime_store.py` | Pure/component | SQLite schema, revisions, malformed data, atomic failed commit behavior | Direct database tests do not prove client access policy |
| `test_tickets.py`, `test_project_context.py`, `test_worker_prompt.py`, `test_execution_result.py`, `test_execution_workspace_submodules.py`, `test_helpers.py`, `test_terminal.py` | Pure/component | Ticket/context parsing, worker protocol data, report/workspace/terminal/helper behavior | Real files/Git are semantic realism, not process topology |
| `test_git_state.py`, `test_snapshot.py` | Engine semantic/component | Git observation, synchronization/recovery decisions and stable snapshot retries | No service or independent CLI path |
| `test_control_scheduler.py`, `test_control_workspace.py`, `test_control_recovery.py`, `test_control_cross_layer.py` | Engine semantic | Control-plane validation, workspace binding, checkpoints, lifecycle/publication rules, accepted integration state, reconciliation semantics | `invoke()` setup is a subprocess bootstrap helper; most assertions exercise direct engine methods |
| `test_service_snapshot.py` | Engine semantic | Immutable published projections, read-only snapshot behavior, worker lifecycle projection | The long-worker test uses a fake `WorkerSupervisor.run`; it proves engine publication ordering, not OS worker behavior |
| `test_daemon_host.py`, `test_daemon_lifecycle.py`, `test_daemon_recovery.py`, `test_daemon_cross_layer.py` | Engine/host component | Signal intent, checkpoint-aware drain, graceful stop/restart behavior, host delegation, selected engine error policy | Fake engines and monkeypatched iterations do not prove production service startup |
| `test_worker_supervisor.py` | Worker/process component | `WorkerSupervisor` live ownership, worker launch configuration, and process supervision seams | Component tests do not prove production service/CLI topology |
| `test_worker_protocol.py` | Pure/component plus worker protocol | `WorkerEgressParser`, typed claims, malformed/duplicate reports, transport-vs-claim status, reserved tool semantics, and worker process regression coverage | Some legacy process tests use real child processes, but this is the worker boundary, not production service/CLI topology |
| `test_worker_egress.py` | Pure/component plus worker transport | Worker stdout framing, report claims, schema rejection, duplicate/poisoned egress, and transport-vs-claim status | Shared worker fixtures live in support modules; no service topology claim |
| `test_diagnostics_plugin.py` | Hook component plus real worker JSONL; opt-in installed OpenCode | UTF-8 diagnostic/aggregate metadata budgets, redundant patch omission, preserved paths/counts/output, essential refusal; old unfiltered negative control and filtered report/exit through the supervisor | Node alone does not prove OpenCode loading. The local HTTP/TCP opt-in proves installed hook loading, actual deletions, recovered/final 429 and connectivity error envelopes; it does not call an external provider |
| `test_worker_process.py` | Worker/process component | Process groups, stdin prompt delivery, interruption classification, and worker identity failure cleanup | Real child processes prove worker process ownership only, not production service topology |
| `test_worker_logging.py` | Worker/process component | Execution-log sink ownership, sanitization, handoff markers, and launch/close ordering | Service log assertions are intentional cross-layer worker-supervisor proof, not daemon lifecycle proof |
| `test_worker_telemetry.py` | Worker/process and SQLite component | Actual inert JSONL attribution, idempotent step/tool facts, independent reopen, lost-parent/missing-message nonassociation, collector-process loss, signal cancellation, process-wide stalled-writer admission bound and recovery, storage-failure isolation | No provider calls, actual reboot, service topology or integration acceptance; burst uses an inert operational log sink to isolate telemetry backpressure |
| `test_telemetry_inspection.py` | SQLite component, real IPC and CLI subprocess | Scoped all-row totals, nullable coverage, bounded details, single-connection/schema runtime snapshot, real SQLite contention and cancellation, retry/reopening identities, malformed scalar/encoding refusal without initialization, exact active admission without report during a gated worker boundary and held owner lock; JSON/YAML agreement and compact identity-preserving narrow/wide history tables | Worker boundary is gated in-process; does not claim independent service process lifetime or provider serving identity |
| `test_project_registry.py` | Pure/component plus CLI semantic | Alias validation, registration uniqueness, address resolution, and selector rules | Direct CLI calls do not prove independent CLI/service process topology |
| `test_project_lifecycle.py` | CLI/systemd semantic | Project rename/remove/list behavior, retained state, persisted unit identity, and managed stop/restart policy | Systemd doubles and direct `main()` calls prove policy and CLI translation, not host installation or independent service lifetime |
| `test_ipc_dispatch.py` fake dispatch tests | IPC/component | Request validation and read-only dispatch against a minimal fake engine | `dispatch_*` with `FakeEngine` cannot prove mutation serialization or real engine semantics |
| `test_ipc_transport.py` socket tests | IPC transport | Real Unix socket framing, malformed/disconnected/idle client isolation, endpoint permissions, cleanup, multiple endpoints | Most use a server without an owner loop; mutable authority claims require the owner-thread families below |
| `test_ipc_owner.py` owner-thread tests | IPC/owner handoff | `test_retry_submission_runs_on_service_owner_thread`, read-only availability during owner retry, shutdown admission race, retry/reconcile receipt semantics | In-process owner thread proves handoff and serialization, not independent process lifetime |
| `test_cli_parser.py`, parser cases in `test_cli_cross_layer.py` | Pure/component/bootstrap | Argument parsing, formatting, command routing, `init`, `render`, `check`, repository-root and readiness rules | In-process `main()` and `invoke()` do not prove CLI/service separation |
| `test_cli_ipc.py` IPC boundary tests | IPC/owner boundary | CLI refuses mutable fallback, uses service IPC, authority/socket fail-closed behavior, read-only projection selection | In-process socket servers are not production topology |
| `test_cli_ipc.py`, `test_cli_topology.py` `test_real_service_*` families | Production topology | Real service subprocess, real CLI subprocess, socket authority, worker process identity, recovery and concurrency behavior | These names are truthful; assertions still define the exact claim, and pytest disk inspection remains controller-side observation |
| `test_daemon_host.py` fake-host tests | Host component | Signal installation and return-code policy for `run_service` | Fake `ServiceEngine` is intentionally not service topology |
| `test_daemon_host.py` | Host component and lifecycle | Signal ownership, readiness, graceful/abort host policy, and host delegation | In-process host tests do not replace production service topology tests |
| `test_systemd_supervisor.py` | Host/install component | Unit rendering, install/remove/status/restart command policy, and legacy unit compatibility | Command runners are policy doubles; they do not prove systemd itself accepted a unit |
| `test_distribution_graph.py`, `test_deb_package.py`, `test_licensing.py` | Distribution/release component | Archive contents, package metadata, license notices, and distribution policy | Archive inspection does not prove runtime behavior or repository history beyond asserted files |

## Production Invariants

| Invariant | Semantic proof | IPC/owner proof | Subprocess proof | Status |
| --- | --- | --- | --- | --- |
| Service engine is the sole mutable runtime owner | Direct state/admission and `serve()` tests in the control, daemon, and CLI semantic modules | `test_retry_submission_runs_on_service_owner_thread`; reconcile owner-thread test | Real retry/reconcile CLI tests and recovery receipt tests | KEEP; intentional defense in depth |
| CLI mutable commands do not construct a mutable engine or write state | CLI monkeypatch tests around `retry`, `reconcile`, and no-service failure | `test_ipc_owner.py` owner handoff tests | `test_real_service_process_executes_retry_from_real_cli`, `test_real_service_owner_reconciles_without_cli_when_lineage_is_safe` | KEEP across layers |
| Read-only views are stable and do not mutate canonical state | `test_service_snapshot.py`, `test_snapshot.py`, service view tests | Published-read owner and IPC view/decoder tests | `test_real_service_many_observers_succeed_while_worker_runs`, healthy-owner startup tests | KEEP; read-only representation and topology are different claims |
| Matching/stale state is not mutation authority | Direct admission and validation tests in the control semantic modules | Same-ID/distinct-ID/stale request owner tests | `test_real_service_stale_status_cannot_authorize_second_retry` | KEEP cross-layer |
| Mutable request IDs are idempotent and collision-safe | Direct receipt/state tests | `test_retry_request_receipt_coalesces_duplicates_and_survives_restart`, reconcile equivalent | Real same-ID and receipt-restart tests | KEEP; failure modes differ by boundary |
| Concurrent mutation is serialized and cannot duplicate work | Direct admission/retry semantics | Owner-thread and concurrent IPC tests | Real concurrent retry tests and observer-during-retry tests | KEEP cross-layer |
| Acknowledged CLI lifetime does not own service lifetime | Owner admission semantics | Owner-thread admission tests | `test_real_service_admitted_retry_outlives_cli_process` | KEEP; normal client exit after ACK is the release invariant |
| Lost mutable response after durable admission is uncertain | Client replay semantics and receipt persistence | Fake-peer uncertain delivery and receipt tests | `test_real_service_crash_during_mutable_response_reports_uncertain_delivery` | KEEP; real crash timing is proven |
| Worker result/state transitions are durable and fail closed | Control semantic modules, `test_service_snapshot.py`, `test_execution_result.py` | Owner dispatch tests do not replace this | Real worker/retry and recovery process-loss tests | KEEP |
| Clients do not need SQLite fallback when authority exists | Runtime locator/CLI fail-closed tests | Socket/authority tests in `test_ipc_transport.py` and `test_ipc_cross_layer.py` | Real CLI/service socket tests | KEEP; controller disk inspection is not a fallback |
| Socket ownership and cleanup are safe | Locator and server component tests | Real Unix socket tests, endpoint replacement and shutdown families | `LiveService` readiness/stop/restart | KEEP; topology adds process lifetime |
| Graceful lifecycle commands close admission before exit | `test_lifecycle_drain_rejects_submitted_command_before_owner_admission`, checkpoint-barrier tests | Lifecycle IPC dispatch and service identity tests | `test_real_service_graceful_lifecycle_waits_for_active_worker` | KEEP; SIGINT remains abort-only |
| Explicit drop retires only a proven execution and preserves provenance | Drop admission, evidence-ref, and workspace-retirement tests | IPC/owner handoff and shared selector tests | `test_real_service_drop_retire_old_lineage_and_runs_fresh` | KEEP; same-ID and distinct-ID generations are fresh |

No important mutation-authority claim is supported solely by a mocked lower
layer. The production claims have corresponding `LiveService` evidence. The
in-process tests remain useful because they isolate semantic and handoff
failure modes and fail faster.

## Recovery Evidence

The recovery process boundary is real only in the `test_cli_ipc.py` and
`test_cli_topology.py` tests using `LiveService`.
`LiveService` launches an independent `python -m devlegate foreground` process, waits
through the actual authority socket with `ping`, invokes the normal CLI path in
separate subprocesses, captures output, and can SIGKILL/restart the service.
`recovery_driver.py` constructs the real `ServiceEngine` in that service process and
adds deterministic crash points around durable save/effect boundaries. It is a
test driver, not a substitute engine.

| Recovery claim | Evidence location | Layer(s) | Evidence kind |
| --- | --- | --- | --- |
| Idle restart is inert; merge pending observes before effect | `test_real_service_sigkill_restarts_without_mutation`, `test_real_service_merge_pending_restart_is_observe_first` | Subprocess | SIGKILL, same SQLite/Git/worktrees, durable state and HEAD assertions |
| Graceful stop/restart drains active workers and proves readiness | `test_checkpoint_failure_during_lifecycle_drain_has_no_completion_boundary` | Subprocess | `test_real_service_graceful_lifecycle_waits_for_active_worker`, `test_bare_cli_restart_waits_for_ready_replacement` |
| `worker-launch` remains fail closed | `test_real_service_worker_launch_restart_stays_fail_closed` | Subprocess | Crash after stage persistence; status plan ambiguity and no rerun |
| Matching live worker is not signaled or duplicated | `test_real_service_matching_live_worker_restart_does_not_duplicate` | Subprocess | Worker PID marker matches persisted identity; restart preserves one attempt |
| Absent worker uses explicit RESUME | `test_real_service_absent_worker_restart_ignores_aggregate_stall_marker` | Subprocess | Kill service and worker; new identity and second attempt are proven; aggregate-only stall classification cannot fabricate native evidence |
| Durable first-return result recovers without another worker | `test_real_service_durable_worker_return_recovers_without_resume` | Subprocess | SIGKILL after first-return commit (success, nonzero exit, invalid/absent claim), retirement settlement and post-worker marker; exact pending report, same execution, one checkpoint/report and independent supervisor/child launch counts across both owners; pre-return process loss retains its separate RESUME proof |
| Checkpoint/publication/lifecycle recovery is idempotent | `test_real_service_transaction_stage_restart_preserves_execution`, `test_real_service_product_movement_during_downtime_blocks_stale_publish` | Subprocess | Crash points, durable execution identity, Git refs, and stale publish blocking |
| Accepted integration R/H/C recovery is exact | `test_real_service_accepted_integration_restart_is_idempotent` and the foreign, exact-local, remote, interleaving, and divergent-history tests | Subprocess | `recovery_driver.py` crash points plus exact parent/remote SHA and fail-closed assertions |
| Mutable receipt is admission evidence, not a queue | `test_real_service_receipt_restart_is_not_a_persistent_command_queue`, `test_real_service_reconcile_receipt_restart_is_not_a_queue` | Subprocess | Crash after receipt save; restart preserves receipt without dispatch, new request required |

The direct semantic tests in the control modules establish deterministic
recovery semantics such as checkpoint rejection, lifecycle lineage, and exact R/H/C
rules. They do not replace the corresponding real restart tests. The recovery
matrix (`RECOVERY_MATRIX.md`) is the durable-state/recovery contract; this map adds
the execution layer carrying each row.

## Concurrency Evidence

The concurrency matrix is split deliberately:

| Concurrency claim | IPC/component evidence | Production-topology evidence |
| --- | --- | --- |
| Idle/incomplete/malformed clients do not block others | `test_incomplete_frame_does_not_block_unrelated_client`, `test_real_socket_framing_failures_leave_server_usable` in `test_ipc_transport.py` | Real socket is exercised, but no independent service process is required for this transport claim |
| Many observers and read-only state remain available | `test_published_reads_do_not_observe_repository_during_owner_iteration`, client round-trip tests | `test_real_service_many_observers_succeed_while_worker_runs`, `test_real_service_admitted_retry_outlives_cli_process` |
| Mutable submission crosses handler to owner thread | `test_retry_submission_runs_on_service_owner_thread`, reconcile owner-thread test | Real CLI retry/reconcile tests prove the same handoff through separate processes |
| Same request ID executes once; collision is rejected | `test_retry_request_receipt_coalesces_duplicates_and_survives_restart`, reconcile equivalent | `test_real_service_same_request_id_retries_concurrently_once` |
| Distinct concurrent requests cannot duplicate a worker | Owner/admission tests and concurrency engine tests | `test_real_service_distinct_concurrent_retries_do_not_duplicate_worker` |
| Stale observation is not authority | Direct admission tests and IPC owner revalidation | `test_real_service_stale_status_cannot_authorize_second_retry` |
| Shutdown rejects pending mutation and cleans handlers | `test_timeout_waiting_for_owner_lock_returns_committed_admission[validation]`, `test_shutdown_closes_multiple_active_connection_handlers` | Service host lifecycle is additionally exercised by `LiveService` restart/stop tests |

The concurrency matrix's in-process owner tests prove transport plus handoff and are not
weaker copies of the LiveService tests: they identify handler-thread versus
owner-thread behavior directly, while LiveService adds independent process and
CLI lifetime.

## Bootstrap Versus Runtime Service

Bootstrap commands intentionally work before a service exists. The following
families are bootstrap/component evidence, not service-topology evidence:

- `test_help_and_parser_expose_phase1_commands`
- `test_init_*`, `test_render_*`, and `test_check_*` in `test_cli_parser.py`
- control initialization and preflight tests in the control semantic modules

`invoke()` starts a short-lived CLI subprocess, which is useful for command
boundary and filesystem effects. Unless it starts a persistent service and uses a
separate client against a live owner, it does not prove service topology.
`test_service_start_forms_are_idempotent_for_healthy_owner` is a runtime
exception, using a persistent `LiveService`. `test_real_service_*` is the
convention for full production service topology and is currently truthful.

## Supported Paths And Direct Seams

The paths below distinguish production entry points from direct semantic test
seams. Direct construction is useful for narrow regression tests but does not
establish independent service topology.

| Symbol/path | Reachability | Classification | Evidence |
| --- | --- | --- | --- |
| `ServiceEngine` | `cli.main()` constructs it for persistent service modes through `_service_engine`; `run_service()` hosts it; IPC dispatch receives it | KEEP - canonical current path | `src/devlegate/cli.py`, `src/devlegate/daemon.py`, `src/devlegate/service.py` |
| `Devlegate` | `cli.main()` constructs it for `init`, `render`, `check`, and `control`; it supplies bootstrap/presentation behavior | KEEP - supported bootstrap/internal semantic surface | `src/devlegate/cli.py:359`, `src/devlegate/cli.py:493-500` |
| `devlegate`, `devlegate foreground`, `devlegate once` | Construct the canonical `_service_engine()` and call `run_service()` with the selected hosting mode | KEEP - canonical service commands | `src/devlegate/cli.py`, `src/devlegate/daemon.py` |
| `devlegate stop` | Uses the authenticated IPC stop request and does not construct an engine | KEEP - canonical service control command | `src/devlegate/cli.py`, `src/devlegate/ipc_server.py` |
| `devlegate status` | Tries IPC first and uses a read-only guarded `ServiceEngine` canonical `status_view()` fallback only when authority is absent | KEEP - read-only bootstrap/offline path | `src/devlegate/cli.py` |
| `devlegate retry` / `reconcile resolve`, `authorize-product`, `control` | Validate CLI input and submit IPC intentions; do not construct a mutable CLI engine | Canonical client path | `src/devlegate/cli.py`, `src/devlegate/ipc_server.py` |
| Owner loop | Advances routine reconciliation without operator requests | Canonical transaction path | `src/devlegate/runtime.py`, `src/devlegate/active_transfer.py`, `src/devlegate/transfer_transaction.py` |

### Construction Map

```text
python -m devlegate / console script
  -> cli.main()
     -> init/render/check/control -> Devlegate(read_only=True)
     -> status -> IPC, or guarded read-only ServiceEngine fallback
     -> retry/reconcile -> IPC client only
      -> devlegate -> background launcher -> devlegate foreground
      -> foreground/once -> ServiceEngine -> run_service() -> UnixIPCServer + ServiceEngine.serve()
      -> stop -> authenticated Unix IPC -> service shutdown intent
```

`recovery_driver.py` is test-only and constructs `ServiceEngine` so it can inject
deterministic crash points before calling the real `run_service()` host. It is
not a production construction path. Test fixtures construct engines directly
for semantic or IPC proof and are likewise not production paths.

### Mutation Authority

The production mutable path is:

```text
CLI retry/reconcile -> Unix IPC -> dispatch_mutation
  -> ServiceEngine.submit_* -> owner command admission
  -> ServiceEngine owner loop -> intent-specific proof and effects
  -> _save_state and other runtime mutations
```

`RuntimeStore` writes occur inside `ServiceEngine` methods. CLI clients must not
write runtime state directly, and IPC handlers submit mutable work to the owner
instead of executing it. Automatic transfer and recorded reconciliation decisions
use the same owner-held transfer transaction.

The following tests exercise bootstrap, semantic, or IPC seams:

- `test_service_host_once_owns_authority_and_socket_lifecycle` checks the canonical
  once-host authority and real socket contract; `test_once_emits_one_startup_identity_block`
  additionally exercises the real CLI entry point.
- `test_real_service_graceful_lifecycle_waits_for_active_worker` checks the
  foreground host construction and attached lifetime through the real CLI process.
- `test_service_engine_status_and_plan_return_immutable_views` checks the
  canonical engine view contract.
- `test_cli_status_renders_fake_engine_without_runtime` checks cheap
  rendering without claiming production topology.
- Runtime-owned private helpers and methods in the control and daemon semantic
  modules, plus `test_worker_protocol.py`, are direct semantic seams.

The semantic seams are not production topology proof. The once CLI companion
proves actual startup in a subprocess; independent persistent service/client
lifetime is proved by the `test_real_service_*` families.

The [P1-A deletion record](../docs/test-reduction-p1a.md) records the first audit
slice's exact case accounting, surviving boundaries and disposable negative controls.
The [P1-D deletion record](../docs/test-reduction-p1d.md) records the later bounded
slice, including retained boundary exceptions and its exact collection comparison.
The [P1-B deletion record](../docs/test-reduction-p1b.md) records exact candidate
accounting, current adapter/retirement exceptions, schema dominance and disposable
guard/effect controls, including actual delegated-kernel execution.

## Required Proof

### Capability-dependent proof

Hosted coverage uses `-rs`: skipped cases and reasons remain visible even when
tests fail, with pytest's existing exit status. Collection alone is not evidence
that a conditional skip occurred. Use focused `./dev test -q -rs NODE_OR_FILE`
runs to establish current dispositions; do not infer hosted reason counts from
static gates or rerun the whole suite solely for an inventory.

The following are the current conditional families. Names below are pytest
function names with the common `test_` prefix omitted. Kernel rows require Linux
cgroup v2 with writable delegation and recursive kill support; the skip reason is
`real delegated cgroup unavailable` (usually followed by the probe status).
They exercise the Linux provider explicitly, independently of the suite's durable
deterministic provider. A deterministic green run does not prove those boundaries.

| File / conditional family | Required observable guarantee |
| --- | --- |
| `test_no_start_retry.py`: `exhausted_hold_observes_real_control_and_current_workflow`, `retry_receipt_and_native_consumption_reopen_cuts`, `real_retry_ipc_receipt_before_dispatch_duplicates_and_distinct_requests`, `consumed_manual_grant_does_not_survive_closed_or_cancellation`, `accepted_no_start_grant_waits_for_lifecycle_drain`, `retry_native_transaction_validates_exact_grant_and_revision`, `native_admission_boundary_reopens_without_stranding_or_duplicate_spawn` | Real rejected spawns, two-rejection bound, exact native retry grants, real owner IPC, Git/WIP and SQLite rollback/reopen; no synthetic report/checkpoint |
| `test_launch_policy_evidence.py`: `definitive_rejection_owner_and_reopen_cuts`, `rejected_launch_continues_same_dirty_execution_to_real_worker` | Kernel spawn rejection/retirement settles before retry; retained dirty execution, notes and real worker result survive reopen. `first_launch_stage_drain_reopens_and_runs_inert_worker_once` is ordinary deterministic semantic proof, without a kernel gate |
| `test_ticket_reset.py`: `reset_launch_failure_retries_pending_fresh_admission`, `queued_reset_no_start_uses_owner_bound` | Real rejected spawn preserves the exact reset operation/admission and enforces the owner launch limit across SQLite reopen |
| `test_worker_attempt_store.py`: `real_contained_process_and_native_identity_result_acknowledgement_cuts` | Real process birth, cgroup retirement and native identity/result acknowledgement, independently of relational component tests |
| `test_worker_retirement.py`: Linux rows of `known_report_survives_retirement_hold_scheduler_and_owner_reopen`, `known_return_replaced_empty_boundary_holds_before_any_effect`, `reset_discards_known_fast_return_only_after_exact_retirement` | Exact kernel boundary identity, retirement holds and report/reset preservation across real Git/SQLite/reopen. Deterministic/directory rows retain ordinary semantic proof |
| `test_execution_containment.py`: `real_empty_nested_cgroups_require_destruction_not_only_population`, `real_empty_boundary_busy_retry_is_bounded_and_not_absence` | Actual nested cgroup destruction and bounded busy retry; empty population alone is not absence |
| `test_worker_supervisor.py`: `real_retirement_binds_launch_key_and_captured_process_birth`, `real_rejected_spawn_does_not_retire_populated_boundary`, `real_joiner_exec_failure_is_started_fast_return_not_rejected_spawn` | Kernel rejection versus started exec failure, exact birth/launch identity, populated-boundary refusal; exact empty rejected-spawn retirement and retry remain in launch-policy and reset owner tests |
| `test_force_retry.py`: `force_retry_holds_unstamped_empty_linux_boundary_until_actual_retirement` | Empty unstamped Linux boundary cannot authorize retry before actual retirement |

The [bounded native capability lane in CI](../docs/native-capability-proof.md)
collects the exact current kernel cohort, verifies isolated delegation and refuses
skipped proof. It leaves the complete coverage/lint gate unchanged; admission
availability alone does not prove native tests ran. Exact-checkpoint acceptance
requires successful main check, admission and native proof jobs in the single
`CI` workflow; unsupported admission fails CI even though native proof is skipped.

Run each kernel file serially inside its **own** disposable delegated scope, e.g.
`systemd-run --user --scope -p Delegate=yes ./dev test -q -rs tests/test_no_start_retry.py`
from the checkout. Repeat for the other kernel files above; do not share one scope
between concurrent pytest processes/workers: fixed probe names can collide.
The provider also supports `DEVLEGATE_CGROUP_ROOT` for an already provisioned,
writable delegated root. Confirm these rows **pass**, rather than merely getting
a successful exit with skips. Ordinary hosted runners may lack this capability;
the CI lane's uploaded native-proof result must establish actual execution,
not merely successful collection or admission.

| Other conditional node/family | Condition/reason and supported validation route |
| --- | --- |
| `test_cli_topology.py::test_real_systemd_lifecycle_escalation[stop/restart]` | Opt-in `DEVLEGATE_TEST_REAL_SYSTEMD=1 ./dev test -q -rs tests/test_cli_topology.py::test_real_systemd_lifecycle_escalation`; requires a user manager and writable delegation. Proves real transient-unit escalation, canonical outcomes and cgroup release; manager doubles do not substitute |
| `test_worker_protocol.py::test_opencode_consumes_inline_worker_config` | `opencode` on PATH, otherwise `opencode is not installed`; run that node to verify real `debug config` consumption without model requests |
| `test_diagnostics_plugin.py::test_live_opencode_loads_hook` | `DEVLEGATE_LIVE_OPENCODE=1 ./dev test -q -rs tests/test_diagnostics_plugin.py::test_live_opencode_loads_hook`, with OpenCode installed. Local HTTP/TCP cases prove actual plugin loading, diagnostic truncation, large patch omission, retry recovery and final 429/socket-reset observations. The socket-reset case exercises actual harness backoff (roughly 80 s). No external model is used. Hook component tests do not prove OpenCode loading |
| `test_control_bootstrap_compat.py::test_real_bootstrap_lifecycle[orphan]` | Git supporting native `worktree --orphan`, otherwise `installed Git lacks native worktree --orphan`; run the family with current Git for real bootstrap lifecycle. Other parameter rows remain applicable |
| `test_resource_binding_owner.py::test_owner_workspace_and_git_common_directory_on_independent_storage` | A writable distinct `/dev/shm` filesystem; reason states missing distinct storage or the allocation error. Run that node to prove custody across independent storage, not merely two paths on one device |
| POSIX guard in `test_control_recovery.py::test_startup_reconciles_absent_worker_as_process_loss` and process-group families in `test_worker_process.py` | Run those families on POSIX/Linux; process identity/groups require the real OS. The guarded worker families cover isolated descendants, natural exit, persistence failure, stubborn groups and uncontained setsid descendants; live-descendant retirement holds also have exact-boundary and reopened-owner proof in `test_worker_retirement.py` |

Unavailable opt-in/capability rows are explicit missing boundary proof, not
ordinary semantic success. Keep their routes and reasons aligned with the actual
test gates; do not suppress them or replace them with unconditional skips.

### Unique Boundaries

- All `test_real_service_*` tests covering SIGKILL, restart, real socket
  authority, worker PID identity, CLI/service separation, or persisted process
  loss. These claims cannot be established in-process.
- `test_ipc_transport.py` incomplete-client, handler-cleanup, endpoint ownership,
  and owner-thread tests. Their transport and handoff failure modes are
  distinct from subprocess failures.
- Recovery and concurrency matrix documents plus their exact assertions.

### Intentional Cross-Layer Duplication

- Direct engine admission/recovery plus IPC owner-thread plus LiveService retry
  and reconciliation families.
- Direct snapshot/view tests plus IPC codec/view round trips plus live-worker
  observer tests.
- Direct receipt/idempotency tests plus IPC receipt tests plus real concurrent
  and restart receipt tests.

Fake-engine rendering and `cli_daemon` routing tests protect distinct cheap
formatting, error-translation, and IPC-boundary behavior.

### Client Lifetime And Uncertain Delivery

`test_real_service_admitted_retry_outlives_cli_process` proves that a real CLI
receives the admission ACK and exits, then the same live service and the same
genuinely started long-running worker remain active. This proves normal acknowledged
client lifetime separation, not arbitrary client crash timing.

`test_real_service_crash_during_mutable_response_reports_uncertain_delivery`
uses the test-only `DEVLEGATE_TEST_CRASH_POINT=receipt_after_save` setting to
prove the owner saved an accepted retry receipt before SIGKILL. The real CLI's
same-ID replay reports uncertain delivery and directs the user to inspect status
before retrying.

An abnormal CLI SIGKILL after admission is not a separate release
invariant. The required invariant is that acknowledged client lifetime does
not own service lifetime, proven by the normal CLI exit test. Loss before a
mutable acknowledgement is the uncertain-delivery boundary, proven by the
real service crash test. A separate exact-instruction CLI kill does not establish
a distinct semantic contract.

## Test Review Rules

Before removing a test, identify its invariant, actual boundary, and failure
mode. A same-scenario test is not a replacement unless it crosses a materially
equivalent boundary and leaves the same evidence. In particular:

- Do not replace `LiveService` tests with in-process engine or IPC tests for
  process lifetime, SIGKILL, worker identity, or persisted restart claims.
- Do not count a direct `ServiceEngine` test as mutable CLI coverage.
- Do not count a `FakeEngine` IPC dispatch test as owner serialization proof.
- Do not treat real Git/SQLite effects as service topology.
- Keep lower-layer tests when they isolate a deterministic semantic or
  transport failure that a slower subprocess test would obscure.
