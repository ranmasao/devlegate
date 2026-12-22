Implemented deliverables

Retained the schema-20 native attempt/stall substitution and removed no retained safety coverage. Corrected parser/configuration fixtures to exercise their transport boundary; converted delivery-evidence corruption tests to native SQLite constraints and downstream refusal/preservation; diagnosed the analysis worker using its real stderr (the deterministic provider was injecting DEVLEGATE_TEST_IDENTITY_ACK into its scrubbed environment). Corrected the durable monitor's fast-exit PID handshake and composed CLI fixtures through the existing test service bootstrap rather than depending on host cgroup availability.

The production correction distinguishes existing empty cgroups from destroyed boundaries. Exact owned boundaries are opened without following symlinks, checked for empty membership and identity, and removed bottom-up with bounded nested-group traversal and EBUSY retry. Unknown, populated, replaced and contradictory boundaries HOLD. Current lost-owner/watchdog/forced-retry recovery completes actual retirement rather than treating populated=0 as destruction. Settled historical handoff reads do not reacquire an old boot/root as current mutation authority; contradictory live observations still refuse.

A known return during retirement failure appends typed returncode and boundary device/inode facts to the exact attempt and commits the existing pending report in the same owner-CAS transaction. It grants no settlement, signal or retry authority. Repeated scheduling and SQLite reopen preserve that result. Recovery independently proves captured-leader absence and exact boundary retirement before entering existing checkpoint/publication recovery. Lost retirement acknowledgement is also covered, including a changed containment root after settlement. Checkpoint-result readers validate the exact retired worker/start in the existing coherent worker/formation snapshot, including missing native evidence. No new journal, semantic JSON column, process database writer, daemon or migration was introduced.

Documentation and measurements are in docs/worker-attempt-native-work.md, including the retained post-G5 family inventory and TASK-258 residual-slice proposal. Ordinary native SQL/Git costs remain unchanged from the earlier native sample; ordinary/retry each add one owned-boundary scan and four stat calls. Recovery adds two scans, four SQL connections/schema validations and 33 SQL callbacks. Worker journal reads/writes, glob discovery and worker discovery entries remain zero. JSON file serialization and fsync counts remain unchanged. The exceptional known-return HOLD adds an atomic report/return transaction, not an ordinary successful-retirement transaction.

CI failure inventory

Retrieved the failed logs for hosted runs 51029945975 and 51041215725. The latter completed with 34 failed cases, all a subset of the original 35; there were no additional failed node IDs. This is failure-inventory evidence, not a hosted validation claim for these edits.

Completed focused validation commands and actual results

1. All 35 originally failed cases are included in this completed command (65 passed in 291.80s; the two protocol files include additional related parser/configuration cases):

./dev test -q tests/test_worker_protocol.py tests/test_worker_egress.py tests/test_exact_product_delivery.py::test_disposable_checkout_is_not_delivery_authority tests/test_evidence_worker.py::test_supervised_evidence_only_worker_pages_binary_and_reports tests/test_ipc_owner.py::test_stop_preserves_worker_wal_when_leader_exits_without_containment_proof tests/test_ipc_owner.py::test_matching_live_worker_rejects_retry_without_queueing tests/test_control_workspace.py::test_once_prepares_exact_product_execution_workspace_without_cross_plane_changes tests/test_control_workspace.py::test_unchanged_generation_does_not_recreate_missing_execution_worktree tests/test_control_workspace.py::test_dirty_execution_worktree_is_preserved tests/test_control_workspace.py::test_missing_current_checkout_is_not_recreated_or_globally_pruned tests/test_control_workspace.py::test_existing_branch_and_worktree_are_rediscovered_after_finalization_boundary tests/test_control_cross_layer.py::test_unchanged_prepared_generation_is_quiet tests/test_control_cross_layer.py::test_missing_checkout_resume_preserves_unrelated_registration tests/test_control_recovery.py::test_once_worker_completes_one_lifecycle_attempt tests/test_control_recovery.py::test_published_lifecycle_settles_when_fact_acquisition_fails tests/test_cli_ipc.py::test_real_service_observers_succeed_during_owner_retry tests/test_cli_ipc.py::test_real_service_process_executes_retry_from_real_cli tests/test_cli_cross_layer.py::test_run_once_persists_idle_and_control_head tests/test_git_state.py::test_descendant_control_revision_repairs_invalid_workflow 'tests/test_cli_topology.py::test_real_service_owner_reconciles_without_cli_when_lineage_is_safe[published-None]' 'tests/test_cli_topology.py::test_real_service_owner_reconciles_without_cli_when_lineage_is_safe[reset-ineligible-None]' 'tests/test_cli_topology.py::test_real_service_owner_reconciles_without_cli_when_lineage_is_safe[published-transfer_install_intent]' 'tests/test_cli_topology.py::test_real_service_owner_reconciles_without_cli_when_lineage_is_safe[reset-chain-transfer_custody]' 'tests/test_cli_topology.py::test_real_service_owner_reconciles_without_cli_when_lineage_is_safe[published-transfer_custody]' 'tests/test_cli_topology.py::test_real_service_owner_reconciles_without_cli_when_lineage_is_safe[published-transfer_candidate]'

2. Native constraints, rollback/restart and real containment/process boundaries:

./dev test -q tests/test_worker_attempt_store.py tests/test_worker_retirement.py tests/test_execution_containment.py tests/test_worker_supervisor.py tests/test_worker_process.py

Result: 106 passed in 200.55s. Real delegated Linux cgroups were available; the Linux-specific cases executed, rather than being substituted with deterministic retirement evidence. Tests cover empty nested cgroups, bounded transient/stuck EBUSY, stale/foreign/populated/unknown boundaries, real escaped/live-leader contradictions, native admission/identity/result acknowledgement cuts and append-only/conflict constraints.

3. Owner resource consumers:

./dev test -q tests/test_resource_binding_owner.py -x

Result: 31 passed in 169.20s.

4. RESET/watchdog/continuation boundary cohort:

./dev test -q tests/test_force_retry.py tests/test_worker_logging.py tests/test_ticket_reset.py::test_live_reset_cancels_before_checkpoint_and_restarts_fresh tests/test_ticket_reset.py::test_reset_launch_failure_retries_pending_fresh_admission tests/test_ticket_reset.py::test_queued_uncertain_launch_holds_same_operation_after_restart tests/test_ticket_reset.py::test_worker_retirement_refusal_is_independent_of_reset_history tests/test_ticket_reset.py::test_restart_during_cancellation_retires_live_managed_group tests/test_ticket_reset.py::test_reset_holds_live_captured_leader_outside_absent_boundary tests/test_cli_topology.py::test_real_service_live_watchdog_retires_before_resuming tests/test_cli_topology.py::test_real_service_absent_worker_restart_ignores_aggregate_stall_marker tests/test_rework_handoff.py::test_closed_admission_keeps_advanced_installation_and_exact_real_retry tests/test_control_recovery.py::test_checkpoint_refuses_unproven_worker_retirement_without_effects

Initial result: 51 passed, 3 failed in 348.47s. The three failures exposed a RESET fixture returning OpenCodeRunResult instead of the owner-facing WorkerRunResult. Corrected that fixture to model genuinely lost return and retirement acknowledgements without manufacturing a semantic result; refusal and subsequent independent recovery assertions remain. Completed repair command:

./dev test -q tests/test_ticket_reset.py::test_worker_retirement_refusal_is_independent_of_reset_history

Result: 3 passed in 20.19s. They also passed in the later 60-case retirement/forced-retry cohort (that iteration found one forced-retry exception-routing failure, subsequently repaired below).

5. Final validation of the later retirement/forced-retry corrections, including the new actual-empty Linux forced-retry case, lost settlement acknowledgement with a changed root, native corruption refusal before effects and actual IPC retry/STOP:

./dev test -q tests/test_force_retry.py tests/test_worker_retirement.py tests/test_ipc_owner.py::test_matching_live_worker_rejects_retry_without_queueing tests/test_ipc_owner.py::test_stop_preserves_worker_wal_when_leader_exits_without_containment_proof tests/test_cli_ipc.py::test_real_service_observers_succeed_during_owner_retry tests/test_cli_ipc.py::test_real_service_process_executes_retry_from_real_cli

Result: 41 passed in 223.30s. The earlier forced-retry failure was corrected by validating the resource binding before recovery effects and routing containment/resource errors through the existing DevlegateError refusal boundary. Redundant positive absence mocks were removed from the forced-retry fixtures.

6. Final read-only evidence and historical/source consumers:

./dev test -q tests/test_evidence_worker.py tests/test_ticket_source.py::test_retired_worktree_uses_exact_receipted_checkpoint tests/test_ticket_source.py::test_immutable_history_fallback_after_integration_and_retirement tests/test_ticket_source.py::test_real_owner_publication_and_normal_retirement tests/test_inspection.py::test_execution_without_worker_files_still_has_immutable_checkpoint tests/test_inspection.py::test_independent_execution_revision_reopen_and_retired_workspace tests/test_inspection.py::test_live_worker_inspection

Result: 15 passed in 106.77s.

7. Final ./dev lint across src, tests and tools: All checks passed. Final Change Explorer check(BASE, WORKTREE): status clean, complete=true, has_more=false, no diagnostics. This is the complete cumulative admitted-base comparison, not a narrower HEAD-only check.

Effect measurement reproduction

python3 tools/measure_worker_attempt_protocol.py --source . --fixtures /tmp/opencode/task265-rework-worker-effects-final --output /tmp/opencode/task265-rework-worker-effects-final.json

Completed successfully using real Linux containment. Ordinary/closed/same-execution retry/recovery intervals were 5.924/1.870/4.854/4.775 seconds. SQL connections were 273/83/302/343; callbacks 2469/768/2675/3018; row effects 52/21/37/40; schema validations 266/80/294/333; Git subprocesses 292/115/295/346. Actual worker invocations were one for ordinary, one across closed admission plus retry, and two distinct executions for the intentionally unknown-result owner-loss continuation. Startup, external exit and background effects are separately recorded in the document. These elapsed samples ran alongside focused tests and are not latency guarantees. The retained baseline measurements are explicitly labelled historical; their source was not re-materialized or remeasured in this execution.

Limitations and iteration evidence

The exact contents of the four earlier service EBUSY boundaries cannot be determined from the injected historical logs. Actual Linux tests reproduce empty nested groups preventing a single rmdir despite populated=0, and prove safe removal plus known-result preservation; this does not assert that nested groups caused every historical failure. Changed-boot semantics use injected current evidence, not a real host reboot. No unrestricted local suite was run.

Some iteration-only cohorts exceeded 120s or 300s and were not treated as passing validation; their relevant domains subsequently completed in the commands above. An early measurement invocation using /tmp/opencode/task265-rework-worker-effects failed because its old external-exit assertion equated empty membership with destruction; the assertion and measurement boundary were corrected before the successful final invocation. Its exact own test boundary was subsequently independently proved empty with the captured leader absent and retired through recover_launch(..., pid=None, terminate=False), without signals or database mutations. One collection-only probe named nonexistent test_ticket_reset.py::test_reset_never_synthesizes_worker_retirement; it collected no tests and was replaced by the actual RESET node IDs above. All observed worker-check failures were repaired; no incomplete or timed-out run is claimed as proof.