# P1-A test deletion record (0.5.8)

This is the bounded first-wave audit slice, measured on 2027-01-01. It is not a
new suite profile or an instruction to preserve a fixed case count. Production,
coverage configuration, skips, CI and public interfaces are unchanged.

## Collection and scope

`./dev test --collect-only -q` collected **3,931** cases at the admitted base and
**3,805** after this slice. Set comparison found exactly the **126** cases below
removed, **zero additions**, and no other removed IDs. All supplied candidates
were present; no absent or uncertain candidate was charged as a deletion. Every
remaining parameter ID is preserved. The historical audit's 4,052-case inventory
is 121 cases larger than this admitted base; that earlier difference is outside
this slice and is not included in its savings. No global reaudit was performed.

File names below are relative to `tests/`. Every name in a removal column is
prefixed with `test_`; `name[a,b]` lists separate exact suffixes `[a]` and `[b]`,
not a wildcard. An unbracketed name identifies one unparametrized case. Witness
names use the same convention. Same-file witnesses omit their file name.

### CLI stdout: `test_cli_broken_pipe.py` (16 → 7)

| Removed exact cases | Surviving proof and observable distinction |
| --- | --- |
| `closed_reader[module-args0-False]` | `status_closed_reader[module]` retains the real buffered final flush; `closed_reader[console-args0-False]` retains the console entry point. |
| `closed_reader[module-args0-True,module-args1-False,console-args0-True,console-args1-False,console-args1-True]` | `closed_reader[module-args1-True]` performs a real unbuffered write; the buffered status case and console case retain the other mechanisms without the format × launcher × buffering cross product. |
| `command_error_visible[console]` | `command_error_visible[module]` retains real stderr/nonzero exit; `test_cli_ipc.py::test_service_start_fails_closed_when_authority_has_no_healthy_ipc` retains authority refusal. |
| `status_closed_reader[console]` | Module status and console version retain independent launcher enforcement. |
| `unrelated_io_errors_propagate[error1]` | `[error0]` retains the harder unrelated `BrokenPipeError` from `_main`; the wrapper catches only its stdout-specific sentinel, not `OSError`. |

The two remaining closed-reader mechanisms assert **141 and empty stderr**.
`status_consuming_pipe[module,console]` retains successful pipe/file byte equality,
zero exits and empty stderr. The exact successful version bytes remain pinned by
`test_cli_parser.py::test_root_version_is_one_line_and_does_not_resolve_project`.
The final-flush negative control is caught by module **status**, not by the
console version case in this environment. This is why the real status case stays.

### Parser helpers: `test_cli_common.py` (4 → 0)

| Removed exact case | Surviving proof |
| --- | --- |
| `missing_command_is_concise` | `test_cli_cross_layer.py::test_missing_commands_are_concise`: real parser, code 2, required nested command, concise stderr and help program. |
| `nested_parser_uses_nested_help_program` | Same witness: real nested unrecognized argument and nested program; `test_invalid_subcommand_argument_is_concise` additionally pins nested help guidance. |
| `subparser_defaults_are_command_oriented` | `test_cli_parser.py::test_public_help_surfaces_are_successful_and_useful[argv6-snippets6]` now pins `Commands:` and `COMMAND` on actual control help (E12). |
| `unknown_command_is_concise` | `test_cli_cross_layer.py::test_unknown_top_level_command_is_concise[\u0440\u0443\u043d]`: real non-ASCII input, code 2, concise stderr and help guidance. |

All four entered `ConciseArgumentParser` with an invented parser. The retained
product parser enters the same methods. The now-orphaned `make_parser` and file
are deleted.

### CLI cross-layer: `test_cli_cross_layer.py` (39 → 29)

| Removed exact cases | Surviving proof and mechanism |
| --- | --- |
| `force_payload_skew_detection_is_narrow` | `test_project_lifecycle.py::test_forced_managed_restart_reports_skew_without_kill_fallback`: both exact error classes/messages traverse the real CLI; no manager restart fallback. |
| `once_uses_canonical_service_host` | `test_ipc_transport.py::test_service_host_once_owns_authority_and_socket_lifecycle` and `test_cli_topology.py::test_once_emits_one_startup_identity_block`: real socket, lock release and actual once subprocess replace a patched callback observation. |
| `operational_cli_constructs_service_engine_directly` | The same real once CLI test proves successful startup instead of restating constructor calls. |
| `removed_service_commands_are_unknown[run,daemon]` | Retained non-ASCII unknown-command case; names have no product parser routes. |
| `removed_service_flags_are_rejected[--foreground,--once]` | Generic parser rejection also survives in `test_invalid_subcommand_argument_is_concise`; no old interface route remains. |
| `removed_top_level_forms_are_rejected` | Unknown command and invalid argument witnesses cover parser refusal; this case iterated removed interfaces. |
| `service_engine_serve_reuses_one_owner_across_polling_iterations` | `test_cli_topology.py::test_real_service_same_request_id_retries_concurrently_once` retains single execution/owner effects; `test_ipc_client.py::test_mutable_ambiguous_delivery_replays_same_request_identity` retains exact replay identity. The deleted case counted identities in a mocked iteration. |
| `unknown_top_level_command_is_concise[ruun]` | `[\u0440\u0443\u043d]` follows the identical error branch and also exercises non-ASCII diagnostics. |

E8 moves stop to the held **accepted, before DONE** window of
`test_live_accepted_integration_window_precedes_dependent_scheduling`. Real remote
checkpoint, accepted ticket, no dependent eligibility, one worker attempt, DONE
publication, cleared delivery and subsequent dependent eligibility remain asserted.

### CLI IPC: `test_cli_ipc.py` (61 → 50)

| Removed exact cases | Surviving proof and fault/state |
| --- | --- |
| `daemon_protocol_error_is_not_bypassed` | `ipc_unavailable_with_authority_fails_closed[True]`: real refused Unix connect, held authority, no CLI engine fallback and specific endpoint-unavailable stderr. Both are non-application `IPCClientError` at this branch. |
| `exclusive_competitor_is_refused_without_retry` | `exclusive_owner_arriving_during_shared_retry_is_not_bypassed`: real flock, exactly one earlier shared-contention sleep, exclusive refusal and no further retry. |
| `interactive_retry_cancel_without_running[enter,zero]` | `shared_candidate_selector_selection_and_cancel` retains both cancel inputs and selection through the current CLI selector. |
| `interactive_retry_rejects_invalid_selection_without_running` | `shared_candidate_selector_rejects_invalid_selection`: nonnumeric and out-of-range input refuse. |
| `interactive_retry_selects_only_requested_candidate` | `shared_candidate_selector_selection_and_cancel` plus the retained actual interactive CLI IPC test. The removed cases called the unreachable product entry seam `ServiceEngine.retry(None)`; product CLI calls `_select_candidate` and submits a bound intention. |
| `ipc_unavailable_with_authority_fails_closed[False]` | `[True]` retains ECONNREFUSED; `retry_fails_closed_when_authority_exists_but_socket_is_unavailable` retains ENOENT on the mutation client. Both classify in the one client `except OSError` arm. |
| `reconcile_fails_closed_when_authority_exists_without_socket` | The retry ENOENT witness retains transport classification; `test_cli_parser.py::test_reconcile_preserves_queue_full_refusal` independently retains reconcile's `IPCClientError` translation, exact payload, request identity and guidance. |
| `reconcile_refuses_without_daemon_without_constructing_engine` | `reconcile_refuses_connectable_socket_without_authority`: same refusal and forbidden engine, plus a real foreign listener that must receive no connection. |
| `removed_recover_cli_fails_before_ipc_or_effects` | Cross-layer generic unknown-command refusal; `recover` has no parser route. `abandonment-recover` is a distinct supported method and is untouched. |
| `retry_refuses_without_daemon_without_constructing_engine` | `retry_refuses_connectable_socket_without_authority`: same engine refusal plus no connection to a real foreign listener. |

### CLI grammar: `test_cli_parser.py` (56 → 54)

| Removed exact case | Surviving proof |
| --- | --- |
| `help_spacing_handles_long_names_and_narrow_terminal` | `help_and_parser_expose_phase1_commands` asserts each real command's single line, spacing and description. The removed case invented a nonexistent command. |
| `reconcile_help_exposes_grammar_without_suppression` | `public_help_surfaces_are_successful_and_useful` retains reconcile help; `nested_command_help_uses_command_sections` retains its exact real command choices. No suppressed/removed subcommand route remains. |

### Control cross-layer: `test_control_cross_layer.py` (41 → 38)

| Removed exact case | Surviving proof |
| --- | --- |
| `locked_agent_running_cannot_be_recovered` | `test_ipc_transport.py::test_same_project_second_service_host_cannot_disturb_first_socket`: second real host refuses while the first lock/socket remains usable. Direct `retry()` was a semantic seam, not a second CLI mutation owner. |
| `unchanged_empty_generation_remains_a_noop` | `test_control_scheduler.py::test_control_init_bootstraps_empty_orphan_control_plane`: actual empty committed plan/iteration, no runnable ticket. |
| `unchanged_prepared_generation_is_quiet` | `test_control_recovery.py::test_failed_execution_is_suppressed_until_explicit_retry`: repeated iteration returns zero with exactly one launch, then explicit retry creates one successor and preserves both reports/admission lineage. |

### Scheduler, recovery and workspace

| File (before → after); removed exact cases | Surviving proof and observable guarantee |
| --- | --- |
| `test_control_recovery.py` (132 → 131); `retry_cannot_bypass_serial_barrier[accepted-integrate]` | `[review-none]` refuses through the same admission-reason clause, retains failure metadata and no new worker; accepted classification itself stays in serial planning. |
| `test_control_scheduler.py` (40 → 38); `dependency_state_change_on_control_changes_plan` | `test_workflow_consumers.py::test_scheduler_status_and_inspection_share_committed_transitions`: real committed review/accepted/done transitions, matching runnable graph/status/inspection, done dependency unlocks AFTER. |
| Same file; `wide_frontier_keeps_join_blockers_immediate_and_deterministic` | `diamond_frontier_keeps_all_ready_tickets_eligible`: B/C ready and sorted, D names exactly its two immediate blockers, DONE root satisfies dependencies. Width has no separate branch. |
| `test_control_workspace.py` (100 → 99); `retirement_denial_does_not_spawn_git[owner]` | `test_daemon_lifecycle.py::test_drop_disposition_wrong_thread_never_spawns_git`: actual second thread, specific owner refusal and zero Git effects. `[stop]` retains independent shutdown enforcement. |

E11 adds T-4 depending on review/accepted T-1 to the existing serial-planning
witness. It pins the underlying `runnable` tuple as well as dependency-specific
blockers: the global review barrier alone would mask a bug treating review as DONE.

### Daemon cross-layer: `test_daemon_cross_layer.py` (45 → 42)

| Removed exact cases | Surviving proof |
| --- | --- |
| `iteration_body_does_not_reenter_scheduler` | `test_cli_topology.py::test_service_start_forms_are_idempotent_for_healthy_owner` and the real owner tests retain healthy execution. The deleted assertion searched source spelling rather than effects. |
| `merge_pending_nonmatching_fetch_failure_is_not_retried[operator_abort-128]` | `[operator_abort--15]` retains the same false result of the comparison with `-SIGINT`, diagnostic refusal and one fetch. |
| `merge_pending_repeated_matching_git_interrupt_is_bounded` | `test_daemon_lifecycle.py::test_merge_pending_does_not_retry_shutdown_fetch`: one real iteration, one interrupted fetch, preserved merge-pending state/product HEAD, no failure diagnostic. `_git_runtime` contains no retry loop. |

### Daemon host: `test_daemon_host.py` (22 → 16)

| Removed exact cases | Surviving proof |
| --- | --- |
| `daemon_signal_wakes_poll_wait_without_second_iteration[15]` | `[2]` runs identical code: the signum parameter was unused. Actual SIGINT/SIGTERM signal-handler distinctions remain in lifecycle tests. |
| `daemon_stop_already_requested_does_not_admit_iteration` | `test_daemon_lifecycle.py::test_existing_agent_pending_is_preserved_on_stop`: zero launches, unchanged durable binding and retained workspace. |
| `internal_reexec_preserves_explicit_host_mode` | `test_cli_topology.py::test_real_service_graceful_lifecycle_waits_for_active_worker[restart]`: real internal replacement must become ready with the correct hosting mode. |
| `matching_shutdown_signal_is_control_flow[operator_abort--2]` | Real merge-pending interrupted-fetch witness above retains host result 130, no diagnostics and no retry. |
| `non_internal_host_cannot_self_reexec[direct]` | `[external]`: same inequality with INTERNAL and specific reexec refusal. |
| `unmatched_git_failure_remains_diagnostic[operator_abort--15]` | Cross-layer nonmatching fetch `[operator_abort--15]` retains the same classification through a real iteration. `[None--2]` remains here. |

### Daemon lifecycle: `test_daemon_lifecycle.py` (47 → 35)

| Removed exact cases | Surviving proof |
| --- | --- |
| `daemon_host_operator_abort_precedes_graceful_lifecycle[signals1]` | `daemon_host_signal_handler_splits_abort_from_graceful_lifecycle` retains both signal meanings; `[signals0]` retains TERM then INT precedence. The deleted opposite-order case's lifecycle callback was a no-op. |
| `force_lifecycle_promotes_existing_shutdown_intent` | `test_cli_topology.py::test_real_cli_force_stop_preserves_interrupted_execution` and `test_real_cli_force_stop_escalates_existing_graceful_lifecycle[direct,internal]`: real stopped worker, canonical ID, durable operator-abort/manual hold and successful retirement. |
| `forced_operator_abort_is_successful_service_shutdown[force-0]` | The real force-stop witness asserts service exit zero. |
| `forced_operator_abort_is_successful_service_shutdown[operator_abort-130]` | `once_operator_abort_stops_after_one_iteration[False]` asserts 130 after actual host signal handling. |
| `once_operator_abort_stops_after_one_iteration[True]` | `[False]` reaches the same abort handler; `once` only changes the normal loop tail. |
| `polling_exits_cleanly_after_shutdown_interrupted_git` | `merge_pending_does_not_retry_shutdown_fetch` reaches the real host exception path and checks one fetch, state and diagnostics rather than manufacturing `ShutdownInterrupted` in a patched iteration. |
| `later_stage_failure_with_stop_remains_ambiguous` | `test_control_recovery.py::test_publication_failure_remains_ambiguous_not_retryable`: publishing state, no failed-execution grant, repeated failure and unsafe retry refusal. The shared publication exception handler does not inspect stop. |
| `precheckpoint_integrity_failure_with_stop_keeps_retry_semantics` | `test_control_recovery.py::test_post_worker_integrity_failure_is_persisted_without_checkpoint`: exact failure/retryability, preserved useful bytes, no report/review/checkpoint. The integrity handler does not inspect stop. |
| `started_accepted_integration_drains_before_stop` | E8's existing cross-layer accepted-window witness sets stop before DONE and checks completion, cleared delivery and no dependent worker. The deleted test set stop only after integration returned. |
| `stop_at_committed_execution_stage_drains_to_idle[publishing,lifecycle]` | `[post-checkpoint]` sets monotonic stop before both later cuts and retains review publication, idle state and no running worker. |
| `stop_during_observation_prevents_fresh_mutation` | `stop_before_merge_commit_does_not_fast_forward`: same post-control-sync stop cut, real changed remote product, unchanged local HEAD, idle state and no adopted remote generation. |

### Inspection: `test_inspection.py` (132 → 124)

| Removed exact cases | Surviving proof |
| --- | --- |
| `cli_rejects_prompt_for_other_objects[ticket,workspace,service]` | `ipc_strict_validation` pins `include_prompt` refusal on a non-execution. The CLI has no prompt option on those parsers; generic invalid-argument refusal stays at the CLI boundary. |
| `independent_execution_ipc_refusal[malformed-report]` | `committed_report_refuses_invalid_initial_publication[malformed]` refuses the same committed parse; `[unavailable-git]` retains IPC error translation and unchanged durable state. |
| `independent_execution_ipc_refusal[missing-authorization]` | `historical_prompt_checks_independent_admission[no-authorization]` plus `independent_execution_revision_reopen_and_retired_workspace`: same prompt observation refuses text without native authorization; historical report remains independently attributable. |
| `independent_execution_ipc_refusal[unauthorized]` | `test_ipc_cross_layer.py::test_wrong_peer_credential_is_rejected_without_stopping_server`: real socket credential refusal before any frame read, no owner admission/receipt. Route selection cannot bypass it. |
| `independent_ticket_admission_cancel_shutdown[execution-False]` | `[execution-True]` retains the same route plus prompt: causal admission exhaustion, disconnect cancellation, slot release and server shutdown while another reader is held. |
| `independent_ticket_admission_cancel_shutdown[workspace-False]` | `[ticket-False]` retains the shared `_independent_read` gate; inventory and preview rows retain their distinct entry point enforcement. |

### Client: `test_ipc_client.py` (24 → 19)

| Removed exact cases | Surviving proof |
| --- | --- |
| `invalid_mutation_frame_never_opens_transport[unencodable]` | `[oversized]` retains specific pre-connect classification and zero transport. Product CLI payloads are JSON values; arbitrary Python objects are not product request producers. |
| `later_refusal_or_loss_cannot_erase_ambiguous_delivery[request_id_collision]` | `[draining]` retains uncertainty/code/request ID/guidance across later refusal; the ambiguity branch does not read refusal code. |
| `mutable_transport_failure_is_uncertain_and_not_replayed` | `[None]` above retains two lost replies, both identities/payloads, retransmission marker and uncertain guidance. Deleted case spent seven seconds on an unaccepted backlog connection. |
| `request_returns_structured_success` | `mutable_ambiguous_delivery_replays_same_request_identity` retains exact successful decode; real CLI status retains real server success. |
| `request_surfaces_application_error` | Real CLI authoritative error; `owner_unknown_is_not_automatically_resubmitted` independently pins `application=True`; `test_ipc_waiting.py::test_claimed_reset_keeps_detached_aliases_bounded_until_settlement` pins real-client error codes against a real owner. The eight-intent component test alone is not public-client decoding proof. |

E2 extends the existing replay witness with literal UTF-8 bytes observed before
parsing, decoded non-ASCII payload equality on both deliveries, and non-ASCII
success data. The removed round-trip helper had ASCII-escaped its non-ASCII value.

### Coordination: `test_ipc_coordination_evidence.py` (7 → 5)

`listed_failed_retry_during_ordinary_iteration[False-False,True-True]` is removed.
`[False-True]` retains actual interactive CLI selection, bound request, one receipt
and one new worker attempt after claim; `[True-False]` retains explicit CLI expiry,
zero receipts/dispatches and the unchanged single launch. CLI form only selects
the binding, before the common `OperatorCommand` gate. The real-service
`test_cli_ipc.py::test_real_service_admitted_retry_outlives_cli_process` retains
independent CLI lifetime and real worker/process proof.

### IPC cross-layer: `test_ipc_cross_layer.py` (12 → 10)

| Removed exact case | Surviving proof / obsolete contract |
| --- | --- |
| `lifecycle_callback_type_error_is_not_retried` | The removed signature-fallback mechanism no longer exists: `dispatch_mutation` makes one unconditional lifecycle call. This is not a unique current product detector. |
| `ping_reports_loaded_service_module_version` | `test_ipc_transport.py::test_ping_and_status_work_and_plan_is_rejected_over_unix_socket` compares real socket ping version with `ipc_server.__version__`. |

### Dispatch: `test_ipc_dispatch.py` (31 → 27)

| Removed exact cases | Surviving proof |
| --- | --- |
| `clean_status_is_removed`, `clean_sweep_is_not_a_public_mutation` | `unknown_method_returns_structured_error`: actual socket unknown-method code/message. Neither old name has a route. |
| `force_restart_dispatch_requests_service_lifecycle` | `test_ipc_waiting.py::test_real_ipc_pending_force_precedes_opposing_uncommitted_graceful[restart]` proves forced restart over a real engine/socket. The retained `[stop]` and `test_real_ipc_first_serialized_forced_contender_commits_canonical_identity[False]` additionally pin canonical identity and opposing-intent refusal. The supplied `[stop]` reference alone would not prove the restart method. |
| `lifecycle_dispatch_refuses_recipient_mismatch_before_callback[instance-True-restart]` | `test_ipc_owner.py::test_lifecycle_owner_replacement_after_ping_refuses_owner_mutation` retains real instance-only mismatch with force; all seven other dispatch rows, including PID-only mismatch, remain. Method/force are not read by recipient validation. |

### Owner: `test_ipc_owner.py` (51 → 38)

| Removed exact cases | Surviving proof |
| --- | --- |
| `claimed_timeout_before_owner_admission_is_unknown` | `timeout_waiting_for_owner_lock_returns_committed_admission[validation]` observes claim then timeout, `AdmissionOutcomeUnknown`, draining and no receipt; real-client detached RESET aliases stay bounded until settlement in `test_ipc_waiting.py`. |
| `force_admitted_during_scheduler_git_but_cannot_finish_before_git` | `force_during_git_publication_preserves_unknown_effect_for_exact_replay`: real remote hook holds Git, graceful then force admit while authority remains, owner cannot finish, unknown candidate evidence persists, exact replay observes without another worker/push. |
| `lifecycle_recipient_mismatch_refuses_owner_mutation[False-stop,False-restart,True-stop,True-restart]` | `lifecycle_owner_replacement_after_ping_refuses_owner_mutation`: actual server identity changes after ping; instance-only mismatch refuses before callback, lifecycle/force/manual hold remain absent. Remaining dispatch rows retain PID and other method/force coverage. |
| `polling_retires_owned_stop_watcher[stop,lifecycle]` | `[exception]` retains actual watcher liveness then exceptional retirement through the common context-manager `finally`; daemon-host wake test retains normal stop/lifecycle exits. |
| `removed_recover_mutation_has_no_owner_route` | Generic unknown-method socket proof; no product route constructs that owner command. |
| `shutdown_rejects_operator_command_waiting_for_owner_admission` | `timeout_waiting_for_owner_lock_returns_committed_admission[validation]`: same second closed-admission gate, draining and no receipt, plus real forced lifecycle IPC while validation is held. |
| `shutdown_unblocks_partial_client` | `test_ipc_transport.py::test_shutdown_closes_multiple_active_connection_handlers`: three real partial clients, active handlers observed before stop, zero remaining connections and all handlers dead. |
| `unclaimed_timeout_cancels_queue` | `test_ipc_waiting.py::test_expiry_and_claim_share_one_gate[False-False]`: no claim/receipt and no recreated deadline; coordination expiry case retains actual CLI/no new launch. |
| `unknown_owner_command_fails_closed` | Product dispatch validates before executing owner commands; the synthetic unknown command cannot be constructed by IPC. The real socket unknown-method proof remains. |

### Protocol: `test_ipc_protocol.py` (21 → 17)

| Removed exact case | Surviving proof |
| --- | --- |
| `clean_eof_and_truncated_frames` | `multiple_frames_and_chunked_reads` asserts clean EOF; `test_ipc_transport.py::test_real_socket_framing_failures_leave_server_usable` separately sends truncated header and body, checks exact refusal codes and later successful ping. |
| `request_and_response_codecs_round_trip` | `success_and_error_response_payloads` pins wire shapes; actual socket ping/status and real client replay round-trip both codecs. |
| `request_round_trip_and_non_ascii_payload` | E2 replay witness retains actual UTF-8 wire bytes and decoded equality; removed helper only put ASCII escapes on the wire. |
| `response_encoders_validate_shapes` | Successful/error wire shapes and `inconsistent_responses_are_rejected` retain valid producer and strict reader contracts. Product dispatch returns dicts with already-validated IDs; invalid encoder-input objects are not a reachable product producer. |

### Transport: `test_ipc_transport.py` (32 → 22)

| Removed exact cases | Surviving proof |
| --- | --- |
| `client_disconnect_does_not_stop_server` | `real_socket_framing_failures_leave_server_usable` closes each real peer and successfully serves later requests. |
| `daemon_owns_socket_under_state_dir_and_removes_it` | `service_host_once_owns_authority_and_socket_lifecycle`: real hosted socket ping, endpoint removal and reacquired authority. |
| `default_like_linux_state_path_fits_socket_limit` | `socket_uses_compact_key_and_preserves_full_runtime_identity` fixes the 32-character socket key and distinct full durable identity; the removed assertion compared constants. Real overlong-path refusal/fallback tests remain. |
| `idle_connection_does_not_block_unrelated_client` | `incomplete_frame_does_not_block_unrelated_client`: real partial peer blocks in the same per-connection frame reader while another client succeeds. |
| `malformed_request_does_not_crash_server` | Framing failures retain actual malformed JSON; `oversized_read_response_is_attributed_refusal` additionally proves nonfatal refusal then ping on the **same connection**. |
| `removed_methods_are_unknown[reconcile-auto,reconcile-update-base,reconcile-resume,recover]` | Generic unknown-method socket code/message; all four unsupported names lack routes. |
| `stale_socket_is_replaced_after_runtime_authority_is_acquired` | `test_cli_topology.py::test_real_service_sigkill_restarts_without_mutation`: actual SIGKILL leaves stale socket, replacement must answer IPC with unchanged durable state/product effects. |

### Waiting gate: `test_ipc_waiting.py` (14 → 12)

`expiry_and_claim_share_one_gate[True-False,True-True]` is removed.
`[False-False,False-True]` retains expiry-before-claim versus claim-before-expiry,
specific outcomes, no receipt and no renewal. Production's only writer of
`command.cancelled` is expiry itself; the removed axis externally set that flag
to manufacture an unreachable cancellation source. The direct shared-gate proof
and end-to-end CLI expiry proof are both retained.

### Other semantic domains

| File (before → after); removed exact cases | Surviving proof |
| --- | --- |
| `test_log_reader.py` (84 → 83); `journal_command_rejects_negative_lines` | `execution_log_rejects_negative_lines` enters the same `_lines` validator and pins the same specific refusal. |
| `test_platform_boundary.py` (8 → 6); `hosted_commands_reject_unsupported_platform[once]` | `[foreground]` retains the shared attached-command platform gate; mutable engine refusal is independent. |
| Same file; `read_only_service_engine_is_not_rejected_by_hosted_platform_check` | `service_host_rejects_unsupported_platform_before_authority` successfully constructs the same read-only engine on mocked Darwin before host refusal. |
| `test_project_lifecycle.py` (34 → 32); `managed_lifecycle_refuses_wrong_ipc_recipient_before_mutation[True-stop,True-restart]` | `[False-stop,False-restart]` retain ping-only wrong-manager-recipient refusal, no lifecycle mutation/manager job; force is read after this guard. |
| `test_reconciliation.py` (23 → 22); `product_evidence_rejects_unowned_or_stopped_git[False]` | Real second-thread owner refusal/zero Git in daemon lifecycle; `[True]` retains independent stop refusal. |
| `test_resource_binding_owner.py` (27 → 26); `second_owner_cannot_create_generation_evidence` | Real second-host lock/socket refusal. Deleted case refused inside test-only `run_test_iteration`'s lock helper before any product admission. |
| `test_rework_handoff.py` (135 → 134); `unbound_amendment_rechecks_dependencies_before_fresh_admission[todo]` | `[backlog]` retains current-tree dependency refusal, no report/launch, then exact amended prompt and admitted control after removing the dependency. Previous workflow placement is not current admission authority. |
| `test_ticket_source.py` (65 → 63); `cli_ticket_refusal_is_visible_on_stderr[False]` | `[True]` retains exact stderr, empty stdout and status 1; refusal never reads isatty. |
| Same file; `no_selector_deb_cli_preserves_success_output[True]` | `[False]` retains success/output; no-selector success never reads isatty. |
| `test_tickets.py` (21 → 19); `backlog_is_never_runnable_and_selection_is_id_sorted` | Backlog handoff witness has a backlog dependency and refuses fresh work; diamond pins runnable order/selection. |
| Same file; `review_is_not_done_and_done_dependency_is_satisfied` | E11 pins T-4 absent from underlying runnable while T-1 is review/accepted; diamond DONE root permits B/C. |

## Negative controls and proof limits

Experiments copied `src`, `tests`, `tools`, `pyproject.toml`, `dev`, `README.md`,
`LICENSE` and `NOTICE` into a fresh `tempfile.TemporaryDirectory`. Only the
disposable source was mutated. Each subprocess used that copy's `src` on
`PYTHONPATH`, normal isolated registry/containment fixtures and disposable real
Git/SQLite/Unix socket resources. Copies were deterministically removed after
each experiment; the workspace's production source was never mutated.

Run the named witness with `python3 -m pytest -q -rs --durations=0 NODE` in such
a copy. Apply only the indicated edit, not several independent guard omissions
together. The unmutated witnesses all passed in the focused cohort. The following
22 independently faulted mechanisms were detected; this is mechanism proof, not
a claim of exhaustive mutation coverage.

| Disposable edit | Witness (under `tests/`) | Actual faulted observation |
| --- | --- | --- |
| `runtime.py`, `_submit_operator_command`: make `mutation_retransmission.get() and existing is None` false | `test_ipc_waiting.py::test_real_transport_retransmission_after_reopen_is_not_new_admission` | Failure: replacement incorrectly has a queued old-unclaimed request. Real lost-response/replacement socket path is exercised. |
| `runtime.py`, lifecycle ingress: disable both `mutation_retransmission.get()` checks in `request_lifecycle`/`_claim_lifecycle_intent` | `test_ipc_waiting.py::test_ambiguous_retransmission_cannot_enqueue_in_replacement` | Failure: lifecycle no longer raises `AdmissionOutcomeUnknown`; ordinary request refusal still executes normally. |
| `runtime.py`, `_operator_admission_closed`: return false | `test_ipc_owner.py::test_timeout_waiting_for_owner_lock_returns_committed_admission[validation]` | Failure: expected draining owner-error is absent after force admission; the waiter still timed out after actual claim. |
| `runtime.py`, `_require_retry_binding`: disable `observed != command.expected_retry` refusal | `test_ipc_coordination_evidence.py::test_stale_selected_retry_refuses_newer_failure_over_real_ipc` | Failure: no `retry binding changed` refusal after a different real failed execution; no synthetic subject is substituted. |
| `ipc_server.py`, `_validate_lifecycle_recipient`: change mismatch **OR to AND** | `test_ipc_owner.py::test_lifecycle_owner_replacement_after_ping_refuses_owner_mutation`; `test_ipc_dispatch.py::test_lifecycle_dispatch_refuses_recipient_mismatch_before_callback[pid-False-stop]` | **Both fail**: actual instance-only mismatch is ACKed; PID-only dispatch mismatch no longer refuses. |
| `ipc_protocol.py`, `_encode_json`: set `ensure_ascii=True` | `test_ipc_client.py::test_mutable_ambiguous_delivery_replays_same_request_identity` | Failure originates at literal UTF-8 wire assertion in peer; caller cannot receive success. |
| `tickets.py`: allow review dependencies as DONE | `test_control_scheduler.py::test_review_and_accepted_states_enforce_serial_planning` | Failure: T-4 appears in `runnable`, even though the serial plan still says none. |
| `tickets.py`: reverse runnable sorting | `test_control_scheduler.py::test_diamond_frontier_keeps_all_ready_tickets_eligible` | Failure: selects C-1 instead of B-1. |
| `tickets.py`: admit backlog as todo in runnable predicate | `test_rework_handoff.py::test_unbound_amendment_rechecks_dependencies_before_fresh_admission[backlog]` | Failure: owner tries to resolve a nonexistent canonical todo path for backlog D-1. This is a downstream real Git refusal, not a claimed worker launch. |
| `cli.py`, `main`: omit normal-return final `sys.stdout.flush()` | `test_cli_broken_pipe.py::test_status_closed_reader[module]` | Failure: exit 120 with interpreter-flush stderr instead of 141/empty stderr. Console version **passed this mutant**; it is not the final-flush oracle. |
| `cli.py`, `_CLIStdout.write`: return raw stream write before sentinel conversion | `test_cli_broken_pipe.py::test_closed_reader[module-args1-True]` | Failure: exit 1 and BrokenPipeError traceback. |
| `cli.py`, `main`: catch `BrokenPipeError` instead of stdout sentinel | `test_cli_broken_pipe.py::test_unrelated_io_errors_propagate[error0]` | Failure: unrelated stderr BrokenPipeError swallowed. |
| `cli_common.py`, `add_subparsers`: default title Arguments instead of Commands | `test_cli_parser.py::test_public_help_surfaces_are_successful_and_useful[argv6-snippets6]` | Failure: actual nested control help lacks required heading. |
| `runtime.py`, `_raise_on_shutdown_interruption`: omit matching-signal clause | `test_daemon_lifecycle.py::test_merge_pending_does_not_retry_shutdown_fetch` | Failure: emits `workflow blocked` for intentional SIGINT. |
| Same method: classify every nonzero return as matching signal | `test_daemon_cross_layer.py::test_merge_pending_nonmatching_fetch_failure_is_not_retried` | Failure: SIGTERM wrongly raises ShutdownInterrupted rather than diagnostic WorkflowBlockedError. |
| `runtime.py`, `_complete_accepted`: early return expected HEAD if stop requested | `test_cli_cross_layer.py::test_live_accepted_integration_window_precedes_dependent_scheduling` | Failure: DONE ticket absent; real delivery settlement also refuses its incomplete durable facts. |
| `ipc_client.py`: set application flag false | `test_ipc_client.py::test_owner_unknown_is_not_automatically_resubmitted` | Failure: exact application flag assertion. |
| `ipc_client.py`: discard server error code | `test_ipc_waiting.py::test_claimed_reset_keeps_detached_aliases_bounded_until_settlement` | Failure: real client sees None instead of request_id_collision. |
| `runtime.py`, `_assert_repository_owner`: disable other-thread inequality | `test_daemon_lifecycle.py::test_drop_disposition_wrong_thread_never_spawns_git` | Failure: owner-thread refusal absent, forbidden Git seam reached (and its inert result triggers a thread warning). |
| `ipc_protocol.py`, `_read_exact`: misclassify truncated frames as invalid_request | `test_ipc_transport.py::test_real_socket_framing_failures_leave_server_usable` | Failure: exact malformed_protocol assertion for real truncated header. Both header and body are sent. |
| `runtime.py`, `_expire_operator_commands`: ignore elapsed deadline | `test_ipc_waiting.py::test_expiry_and_claim_share_one_gate[False-False]` | Failure: unclaimed command not cancelled. |
| `runtime.py`, failed-execution evaluation: disable `invalid_reason is None and admission_reason is not None` clause | `test_control_recovery.py::test_retry_cannot_bypass_serial_barrier[review-none]` | Failure: failed execution becomes retryable under review barrier. |

Retired names, source-spelling assertions, invented help commands, unreachable
external cancellation writes and invalid producer-only encoder objects carry no
additional current product guarantee. Other removed parameter rows use the same
condition with the same truth value or a shared pre-dispatch gate; retained
independent boundaries above still exercise that condition. No meaningful product
coverage loss was identified. No statement/branch coverage percentage was measured
locally, and no new coverage exclusions were introduced.

## Focused validation and timing

Serial focused selection: the complete files `test_cli_broken_pipe.py`,
`test_ipc_client.py`, `test_ipc_coordination_evidence.py`, `test_ipc_dispatch.py`,
`test_ipc_protocol.py`, `test_ipc_transport.py`, `test_ipc_waiting.py`,
`test_platform_boundary.py`, plus the exact families in the command below.
All are under `tests/`. This includes the affected surviving parameter families
and their real Git/SQLite/IPC/process companions; it is not the unrestricted suite.

```sh
python3 -m pytest -q -rs --durations=0 \
  tests/test_cli_broken_pipe.py tests/test_ipc_client.py \
  tests/test_ipc_coordination_evidence.py tests/test_ipc_dispatch.py \
  tests/test_ipc_protocol.py tests/test_ipc_transport.py tests/test_ipc_waiting.py \
  tests/test_platform_boundary.py \
  tests/test_cli_parser.py::test_help_and_parser_expose_phase1_commands \
  tests/test_cli_parser.py::test_public_help_surfaces_are_successful_and_useful \
  tests/test_cli_parser.py::test_reconcile_preserves_queue_full_refusal \
  tests/test_cli_parser.py::test_root_version_is_one_line_and_does_not_resolve_project \
  tests/test_cli_cross_layer.py::test_unknown_top_level_command_is_concise \
  tests/test_cli_cross_layer.py::test_invalid_subcommand_argument_is_concise \
  tests/test_cli_cross_layer.py::test_missing_commands_are_concise \
  tests/test_cli_cross_layer.py::test_live_accepted_integration_window_precedes_dependent_scheduling \
  tests/test_cli_ipc.py::test_service_start_fails_closed_when_authority_has_no_healthy_ipc \
  tests/test_cli_ipc.py::test_status_uses_daemon_ipc_without_fallback \
  tests/test_cli_ipc.py::test_shared_candidate_selector_selection_and_cancel \
  tests/test_cli_ipc.py::test_shared_candidate_selector_rejects_invalid_selection \
  tests/test_cli_ipc.py::test_ipc_unavailable_with_authority_fails_closed \
  tests/test_cli_ipc.py::test_retry_fails_closed_when_authority_exists_but_socket_is_unavailable \
  tests/test_cli_ipc.py::test_reconcile_refuses_connectable_socket_without_authority \
  tests/test_cli_ipc.py::test_retry_refuses_connectable_socket_without_authority \
  tests/test_cli_ipc.py::test_exclusive_owner_arriving_during_shared_retry_is_not_bypassed \
  tests/test_cli_ipc.py::test_daemon_application_error_is_authoritative \
  tests/test_cli_ipc.py::test_real_service_admitted_retry_outlives_cli_process \
  tests/test_cli_topology.py::test_once_emits_one_startup_identity_block \
  tests/test_cli_topology.py::test_real_service_same_request_id_retries_concurrently_once \
  tests/test_cli_topology.py::test_service_start_forms_are_idempotent_for_healthy_owner \
  tests/test_cli_topology.py::test_real_service_graceful_lifecycle_waits_for_active_worker \
  tests/test_cli_topology.py::test_real_cli_force_stop_preserves_interrupted_execution \
  tests/test_cli_topology.py::test_real_cli_force_stop_escalates_existing_graceful_lifecycle \
  tests/test_cli_topology.py::test_real_service_sigkill_restarts_without_mutation \
  tests/test_control_scheduler.py::test_control_init_bootstraps_empty_orphan_control_plane \
  tests/test_control_scheduler.py::test_diamond_frontier_keeps_all_ready_tickets_eligible \
  tests/test_control_scheduler.py::test_review_and_accepted_states_enforce_serial_planning \
  tests/test_control_recovery.py::test_failed_execution_is_suppressed_until_explicit_retry \
  tests/test_control_recovery.py::test_retry_cannot_bypass_serial_barrier \
  tests/test_control_recovery.py::test_publication_failure_remains_ambiguous_not_retryable \
  tests/test_control_recovery.py::test_post_worker_integrity_failure_is_persisted_without_checkpoint \
  tests/test_control_workspace.py::test_retirement_denial_does_not_spawn_git \
  tests/test_daemon_cross_layer.py::test_merge_pending_nonmatching_fetch_failure_is_not_retried \
  tests/test_daemon_host.py::test_daemon_signal_wakes_poll_wait_without_second_iteration \
  tests/test_daemon_host.py::test_non_internal_host_cannot_self_reexec \
  tests/test_daemon_host.py::test_unmatched_git_failure_remains_diagnostic \
  tests/test_daemon_lifecycle.py::test_drop_disposition_wrong_thread_never_spawns_git \
  tests/test_daemon_lifecycle.py::test_merge_pending_does_not_retry_shutdown_fetch \
  tests/test_daemon_lifecycle.py::test_existing_agent_pending_is_preserved_on_stop \
  tests/test_daemon_lifecycle.py::test_daemon_host_signal_handler_splits_abort_from_graceful_lifecycle \
  tests/test_daemon_lifecycle.py::test_daemon_host_operator_abort_precedes_graceful_lifecycle \
  tests/test_daemon_lifecycle.py::test_once_operator_abort_stops_after_one_iteration \
  tests/test_daemon_lifecycle.py::test_stop_at_committed_execution_stage_drains_to_idle \
  tests/test_daemon_lifecycle.py::test_stop_before_merge_commit_does_not_fast_forward \
  tests/test_daemon_lifecycle.py::test_lifecycle_drain_rejects_submitted_command_before_owner_admission \
  tests/test_inspection.py::test_ipc_strict_validation \
  tests/test_inspection.py::test_committed_report_refuses_invalid_initial_publication \
  tests/test_inspection.py::test_historical_prompt_checks_independent_admission \
  tests/test_inspection.py::test_independent_execution_revision_reopen_and_retired_workspace \
  tests/test_inspection.py::test_independent_execution_ipc_refusal \
  tests/test_inspection.py::test_independent_ticket_admission_cancel_shutdown \
  tests/test_ipc_cross_layer.py::test_wrong_peer_credential_is_rejected_without_stopping_server \
  tests/test_ipc_cross_layer.py::test_foreign_socket_directory_owner_fails_closed \
  tests/test_ipc_cross_layer.py::test_foreign_socket_owner_fails_closed \
  tests/test_ipc_owner.py::test_lifecycle_owner_replacement_after_ping_refuses_owner_mutation \
  tests/test_ipc_owner.py::test_timeout_waiting_for_owner_lock_returns_committed_admission \
  tests/test_ipc_owner.py::test_force_during_git_publication_preserves_unknown_effect_for_exact_replay \
  tests/test_ipc_owner.py::test_polling_retires_owned_stop_watcher \
  tests/test_ipc_owner.py::test_retry_submission_runs_on_service_owner_thread \
  tests/test_log_reader.py::test_execution_log_rejects_negative_lines \
  tests/test_project_lifecycle.py::test_managed_lifecycle_refuses_wrong_ipc_recipient_before_mutation \
  tests/test_project_lifecycle.py::test_forced_managed_restart_reports_skew_without_kill_fallback \
  tests/test_reconciliation.py::test_product_evidence_rejects_unowned_or_stopped_git \
  tests/test_rework_handoff.py::test_unbound_amendment_rechecks_dependencies_before_fresh_admission \
  tests/test_ticket_source.py::test_cli_ticket_refusal_is_visible_on_stderr \
  tests/test_ticket_source.py::test_no_selector_deb_cli_preserves_success_output \
  tests/test_workflow_consumers.py::test_scheduler_status_and_inspection_share_committed_transitions
```

The actual driver used these same selectors grouped by file; selector order has
no semantic selection effect. Baseline timing used a disposable current-source
copy with affected tests restored from the accessible admitted base, and added
the exact removed selectors not already included by those selected families.
It ran each of the 126 deleted cases once, alongside the same surviving cohort.

| Serial local observation | Cases | Pytest elapsed |
| --- | ---: | ---: |
| Admitted-base focused selection | 354 passed, no skips | 497.90 s |
| Reduced focused selection | 228 passed, no skips | 352.50 s |
| Measured difference | 126 fewer cases | **145.40 s** |

Driver-inclusive elapsed was 498.835 / 353.026 s. Python was 3.14.10; ordinary
pytest, no coverage instrumentation, same machine and serial execution for both
timings. Existing fixtures provide deterministic containment; real systemd/kernel
capability lanes were not part of this selection. The historical **282 s** was
an audit projection on a loaded coverage-instrumented machine, not a locally
reproduced saving or CI wall-time prediction. The unmutated initial narrow run
also passed 57 cases in 20.05 s. Later test-scaffolding simplifications require
only their affected retained families to be rerun, not the whole cohort.

After those scaffolding simplifications, the final affected/witness check was:

```sh
./dev test -q -rs \
  tests/test_control_workspace.py::test_retirement_denial_does_not_spawn_git \
  tests/test_project_lifecycle.py::test_managed_lifecycle_refuses_wrong_ipc_recipient_before_mutation \
  tests/test_rework_handoff.py::test_unbound_amendment_rechecks_dependencies_before_fresh_admission \
  tests/test_ipc_owner.py::test_polling_retires_owned_stop_watcher \
  tests/test_cli_parser.py::test_nested_command_help_uses_command_sections \
  tests/test_cli_ipc.py::test_retry_interactive_candidates_are_rendered_and_selected_locally \
  tests/test_cli_ipc.py::test_retry_interactive_cancel_submits_no_mutation
./dev lint
```

Result: **8 passed in 10.07 s**, no skips; Ruff across `src tests tools` reported
`All checks passed!`. The complete cumulative Change Explorer comparison
`check(BASE, WORKTREE)` was clean, with no findings or continuation page.
Experiment drivers were removed after recording their methods/results here.

Removing the two now-unused local `running_server` fixture imports was followed
by `./dev test -q -rs tests/test_ipc_cross_layer.py
tests/test_ipc_owner.py::test_polling_retires_owned_stop_watcher`: **11 passed in
12.46 s**, no skips. Final `./dev lint` and complete `check(BASE, WORKTREE)` were
clean again.

No unrestricted local suite was run. Existing hosted CI evidence and final
exact-checkpoint acceptance remain external to this local reduction record;
this worker has not established a new whole-suite CI result.
