# P1-B bounded deletion record (0.5.8)

Measured on 2027-01-02. This records the supplied candidate slice, not a global
reaudit, suite profile, coverage exclusion or new architectural contract.

## Accounting and exceptions

Initial `./dev test --collect-only -q` collected **3,533** cases; final collection
collected **3,179**. Exact node-set comparison found **354 removals, zero additions**.
All removals are listed candidates. Every surviving node ID is unchanged,
including generated IDs in the structural-validation and claim tables.
All **358** supplied candidate cases were present: **354 removed, four retained**.
None was charged as already absent. The historical 4,052-case audit exceeds this
admitted base by 519 cases; earlier reductions and other evolution are not savings
attributed to this patch. See the separate P1-A and P1-D records for those slices.

The four retained candidates have current assertions beyond the cited witnesses:

| Exact retained candidate | Current reason |
| --- | --- |
| `tests/test_prompt_journal.py::test_prompt_journal_tracks_persistence_and_delivery[sent]` | Asserts the exact successful `worker prompt sent` log event and its execution/digest. `mark_failed` asserts the diagnostic-update failure event instead; adapter stdin equality proves delivery and artifact status, not this successful journal event. |
| `tests/test_rework_handoff.py::test_settled_rework_reopens_without_physical_handoff_files` | Now checks current SQL source/candidate attribution, launched custody, `is_unlaunched_transfer()` false, and the specific `require_unlaunched_install()` refusal after reopen. It no longer deletes historical files. The cited advanced-installation/owner-sync tests do not isolate this ordinary settled-launch refusal. |
| `tests/test_worker_protocol.py::test_worker_result_requires_report_and_keeps_exit_status_distinct[0]` | Also asserts the extracted adapter's configured-model attribution and `inference.kind == "unknown"` when no events identify inference. The cited egress and exit-seven publication witnesses do not assert these newer facts. |
| `tests/test_worker_protocol.py::test_worker_result_requires_report_and_keeps_exit_status_distinct[7]` | Same new inference-attribution assertions at nonzero process return. Preserve this case pending independent proof of those facts at this boundary. |

Schema initialization now has **108** declarations. The four newer process-exit
cuts `[105]`, `[106]`, `[107]`, `[108]` are unlisted and remain, as do `[stamp]` and
`[after-commit]`. Adapter extraction also added eight setup-fault cases for
`read_text-report.ts` and `read_text-change_client.ts`; all eight remain.
New package, inference, session, lifecycle and telemetry coverage is preserved.

## Exact removal inventory and surviving proof

File names below are relative to `tests/`. Abbreviated function names in removal
inventories and witness references omit the common `test_` prefix; fully written
selectors already include it. `name[a,b]` denotes separate exact suffixes `[a]`,
`[b]`, not a wildcard.
An unbracketed name denotes one unparametrized case. Numeric ranges are inclusive
sets of exact numeric suffixes. Witness names in the same file omit the path.
This notation expands to the actual 354 removed node IDs, not family-wide removal
authority. File totals include unlisted tests, which remain unchanged.

### Bootstrap, candidates and control

| File (before → after); removed nodes | Surviving proof, fault/state and boundary |
| --- | --- |
| `test_agent_protocol.py` (32 → 28): `init_conflict_abort_preflights_all_targets`; `managed_template_upgrade_refuses_customized_source[True]`; `render_rejects_symlinked_manifest_without_using_external_mapping[True]`; `upgrade_preserves_old_templates_until_explicit_update` | `init_abort_reports_all_foreign_targets_before_writing` asserts both foreign targets and unchanged bytes. Remaining `[False]` upgrade/symlink cases assert specific refusal and unchanged files before `check` is consulted. `init_does_not_overwrite_custom_templates` and `priority_contract_managed_upgrade_is_read_only_until_applied` preserve custom templates and compare source, receipt and rendered bytes before/after explicit upgrade. |
| `test_candidate_owner.py` (39 → 38): `owner_lost_candidate_delete_keeps_done_and_settles_without_repeat[immediate]` | `[cohort]` reopens the owner after a real remote deletion lost its reply; SQL retains DONE authorization without absence settlement, remote ref is absent, cleanup settles absence, and exactly one deletion occurred. Same candidate retirement branch; immediate caller adds no independent durable state. |
| `test_control_cross_layer.py` (38 → 35): `real_publication_refuses_hook_altered_effect[unrelated-False]`; `real_publication_relation_survives_unacknowledged_effect[lost-ack-True,sql-False]` | Retain all other hook rows, including `[report-False]`, `[spec-True]` and `[unrelated-True]`: real pre-commit alterations leave no remote publication/SQL acknowledgement and reopen refuses the exact local effect. `[spec-True]` also isolates the extra ticket path on report-only publication. Kept relation diagonal `[lost-ack-False,sql-True]` covers both faults, lifecycle/no-publication durable state, exact Git blob attribution, reopened settlement, review/report-only results, and the newer intervening ACCEPT decision in the lost-ACK success case. |
| `test_control_recovery.py` (130 → 120): `every_valid_worker_claim_enters_review_with_claim_fields[completed-remaining0-questions0]` | `completed_worker_is_checkpointed_published_and_submitted_to_review` preserves the successful checkpoint/report/review effects. Remaining incomplete/blocked rows preserve semantic fields through the same outcome-independent review path. |
| Same: `explicit_retry_rejects_legacy_worktree_when_remote_advanced`; `legacy_active_stage_refuses_retry_without_state_migration[None,pre-checkpoint]`; `stranded_retry_selection_requires_explicit_ticket` | `explicit_retry_rejects_foreign_remote_when_generation_expected_absence` refuses any foreign work ref, with no worker/state effect. `test_control_cross_layer.py::persisted_agent_running_still_refuses_ordinary_restart` retains both unsupported stages and full state comparison. `explicit_retry_recovers_agent_running_with_fresh_identity` and `interactive_retry_omits_stranded_agent_running_without_side_effects` preserve actual explicit recovery and interactive refusal; the removed selector test only submitted an explicit ID. |
| Same: `lifecycle_reconciles_compatible_control_descendant_without_worker[False-True,True-False]` | Remaining `[False-False,True-True]` retain failed/successful report placement and independent ticket amendment on a real canonical descendant; exact parent, current inspection attribution, admitted control and no worker are asserted. Amendment text and result routing do not share a condition. |
| Same: `post_checkpoint_unobservable_remote_resumes_after_observation_returns[True]`; `published_ticket_transition_supersedes_only_current_failure[backlog]`; `reconcile_resume_rejects_malformed_retained_report` | Keep unavailable-then-stable `[False]`. `checkpoint_recovery_preserves_source_before_reconciliation[None]` preserves the checkpoint and real moved-product reconciliation after reopen. `uncertain_control_observation_keeps_deferred_failure_visible` starts with the published backlog transition and its suppression, then tests uncertain observation. The structural-purity malformed-reconciliation row preserves the exact malformed-report refusal without expensive engine setup. |

### Daemon, Git, IPC and inspection

| File (before → after); removed nodes | Surviving proof, fault/state and boundary |
| --- | --- |
| `test_daemon_cross_layer.py` (38 → 37): `drop_final_durable_boundaries_replay_without_active_state[before-receipt]` | `drop_process_loss_after_effect_before_receipt` preserves cleared active state, completed effects, missing receipt and replay without lifecycle. `[after-clear]` remains in the affected family. |
| `test_daemon_lifecycle.py` (35 → 34): `restart_after_drop_disposition_finishes_drop_without_lifecycle[push-ambiguous]` | `[after-remote]` executes the identical real push-then-failure injection and verifies idle state, retained evidence, remote/local absence, candidate settlement and no report. Other cuts remain. |
| `test_daemon_recovery.py` (15 → 13): `natural_leader_exit_with_live_descendant_blocks_post_worker`; `sigkill_parent_and_retry_refuses_duplicate_worker` | `test_worker_retirement.py::leader_exit_retires_exact_boundary_before_publication[inherited-0-kill-failed-injected cgroup.kill failure]` retains a live descendant, exact worker identity, no report/ref publication and reopen hold. `known_report_survives_retirement_hold_scheduler_and_owner_reopen[None-deterministic]` retains durable result and eventual settlement. `test_cli_topology.py::real_service_same_request_id_retries_concurrently_once` preserves real IPC single attempt plus distinct-request expiry; the removed SIGKILL-named test never killed its parent at the asserted cut. |
| `test_git_state.py` (10 → 7): `agent_running_fails_closed_without_dispatch`; `unresolved_agent_phase_survives_repeated_runs`; `post_sync_crash_state_is_cleared_without_second_merge` | Current unsupported-stage cross-layer witness above preserves unchanged state/no dispatch. `test_cli_topology.py::real_service_merge_pending_restart_is_observe_first[merge_after_effect]` kills/restarts the real service at this effect and asserts idle phase and exact product HEAD. |
| `test_ipc_owner.py` (36 → 33): `failed_retry_candidate_is_admitted_and_recovered_end_to_end[False-False,False-True,True-True]` | `[True-False]` retains restart, owner discovery, actual socket candidate response, one accepted CLI request and one owner recovery. `test_ipc_coordination_evidence.py::listed_failed_retry_during_ordinary_iteration[False-True]` and `test_cli_ipc.py::retry_interactive_candidates_are_rendered_and_selected_locally` retain interactive selection at the real client/owner boundary. |
| `test_inspection.py` (115 → 114): `historical_prompt_checks_independent_admission[legacy]` | `prompt_journal_evidence_gaps` retains the missing-component-manifest legacy branch. Remaining historical cases retain independent admission, assignment and product provenance; legacy returns before those comparisons. |
| `test_service_snapshot.py` (46 → 45): `forced_stop_save_failure_does_not_signal_worker` | `test_ipc_owner.py::force_write_failure_never_grants_signal_permission` injects the same store replacement failure through the request, checks durable/memory state and proves no signal permission. |
| `test_state_validation_purity.py` (19 → 17): `structural_validation_no_mutation_or_common_io[state0-None,state1-None]` | Accepted delivery/cleanup and pending-with-null-marker rows preserve both validation entry points, no mutation and forbidden common I/O. Malformed reconciliation/report and specific errors remain. Original state IDs are explicitly preserved. |
| `test_recovery_boundaries.py` (9 → 5): `stranded_transaction_blocks_live_worker_without_normalization`; `stranded_transaction_normalizes_only_after_absence_proof`; `stranded_transaction_refuses_legacy_stage_without_mutation[None,pre-checkpoint]` | `stalled_interruption_requires_absence_and_preserves_reason` preserves both observations and the explicit interruption reason. `test_control_recovery.py::matching_live_worker_identity_refuses_retry_without_signaling` and `startup_reconciles_absent_worker_as_process_loss` preserve actual live refusal, RESUME and WIP. `test_cli_topology.py::real_service_absent_worker_restart_ignores_aggregate_stall_marker` independently asserts exact `interruption_kind == "process_loss"` after real service/worker loss, including a contrary aggregate stall marker. Unsupported stages are refused by the actual engine caller, as proved by the cross-layer stage table. |

### Native admission, retirement and reviewed transfer

| File (before → after); removed nodes | Surviving proof, fault/state and boundary |
| --- | --- |
| `test_no_start_retry.py` (67 → 47): `exhausted_hold_observes_real_control_and_current_workflow[cancelled]`; `retry_receipt_and_native_consumption_reopen_cuts[receipt,before-insert]` | Keep exhausted/workspace and `consumed_manual_grant_does_not_survive_closed_or_cancellation[cancelled]`. Receipt `[after-insert]` rolls back to an unconsumed grant/no row and proves exact dispatch/replay after reopen; `[before-ack,after-commit]` retain the independently uncertain acknowledgement and durable ADMITTED refusal. |
| Same: `native_admission_boundary_reopens_without_stranding_or_duplicate_spawn[after-commit-first,after-commit-automatic,after-commit-manual,before-commit-manual,before-insert-first,before-insert-automatic,before-insert-manual,gate-drain-first,gate-drain-manual,insert-drain-first,insert-drain-automatic,stage-drain-first,stage-drain-automatic,stage-drain-manual,stage-error-first,stage-error-automatic,stage-error-manual]` | Exact remaining nodes are `[before-commit-first,before-commit-automatic,gate-drain-automatic,insert-drain-manual]`. Rollback preserves the old row and pending state under an independent connection; drain closes the admitted row; manual closure cannot reuse a consumed grant. Notes, execution/custody identity, WIP and absence of checkpoint/report SQL effects remain asserted. `test_launch_policy_evidence.py::first_launch_stage_drain_reopens_and_runs_inert_worker_once` retains first-stage drain. Startup unknown-launch and real-service `[restart]` retain ADMITTED unknown-outcome refusal, including physical process loss. |
| `test_launch_policy_evidence.py` (12 → 10): `definitive_rejection_owner_and_reopen_cuts[before-settle,uncut]` | `[after-settle]` preserves real kernel rejection, settled failure, reopened bounded retry, distinct launch keys, WIP/notes and no fabricated report/tree/formation. Unknown ADMITTED outcome is independently retained in startup/receipt-after-commit tests. The **two rejected launches** limit, repeated owner reopen and explicit retry eligibility remain in the family. |
| `test_ticket_reset.py` (76 → 75): `queued_reset_no_start_uses_owner_bound[before-settle]` | `queued_uncertain_launch_holds_same_operation_after_restart` and `queued_reset_launch_admission_is_atomic[committed]` preserve unsettled launch and exact queued operation/admission. Remaining rejected-spawn rows preserve operation identity, WIP, no fabricated reports and the two-rejection bound. |
| `test_obsolete_clean_reset.py` (5 → 4): `obsolete_state_refused_without_effects[completed]` | `[pending]` retains the same non-null obsolete-intent refusal, with unchanged SQLite, workspace bytes, local refs and remote refs. The guard does not inspect status; the separate receipt case remains. |
| `test_worker_attempt_store.py` (41 → 40): `real_spawn_failure_is_retired_before_distinct_same_execution_retry` | Launch-policy `[after-settle]`, `closed_admission_and_failed_launch_retry_have_distinct_immutable_keys`, and `test_resource_binding_owner.py::real_fast_exit_before_identity_capture_keeps_started_attempt` independently prove real rejection retirement, exact immutable attempt succession, and fast-return classification. The current real native identity/result acknowledgement-cut test remains. |
| `test_worker_retirement.py` (31 → 19): `handoff_history_survives_owner_restart_without_new_launch_authority[boot-True,root-False]`; `known_report_survives_retirement_hold_scheduler_and_owner_reopen[before-linux,after-linux]` | Keep `[root-True,boot-False]`: settled history is not launch authority; an unsettled changed-evidence dict refuses. Keep `[None-linux]` and all deterministic return-commit cuts. Commit cuts precede provider work; Linux `[None]` additionally preserves live-member contradiction, actual retirement and report publication. |
| Same: `known_return_replaced_empty_boundary_holds_before_any_effect[directory-True-recovery,directory-False-reset,linux-True-force-retry,linux-True-reset,linux-False-recovery,linux-False-force-retry,linux-False-reset]`; `leader_exit_retires_exact_boundary_before_publication[inherited-0-None-None]` | Five remaining replacement-boundary nodes preserve all consumers, captured/uncaptured returns and directory/kernel identity checks, with no signal/foreign rmdir, unchanged SQL attempt/report/WIP. Keep `[closed-0-None-None]` and `[inherited-7-None-None]`: actual forced descendant retirement, independent sentinel survival, report/exit/claim facts and exact remote candidate publication. Failure rows remain. |
| `test_execution_containment.py` (19 → 15): `durable_provider_observes_boundary_after_provider_restart`; `durable_provider_pid_handshake_is_complete`; `isolated_joiner_has_no_source_launcher_dependency`; `live_boundary_never_signals_a_replaced_execution_directory` | `durable_provider_keeps_reparented_descendant_live_after_leader_exit` uses a second provider against a real live descendant. `durable_provider_state_transitions_are_atomic` observes matching-live/absent through an independent provider during repeated real spawn. `isolated_joiner_blocks_startup_hook_before_membership` executes the launcher rather than checking command text. Current `replaced_containment_cannot_be_used_for_stall_or_retirement` asserts force and **wait_empty**, not destroy; exact empty-boundary destruction has its independent real nested-cgroup witness. |
| `test_force_retry.py` (20 → 18): `force_retry_rejects_non_absent_worker_without_mutation[matching-live]`; `force_retry_save_failure_leaves_old_execution_retryable` | `[indeterminate]` traverses the same non-absence predicate with state/resource preservation. `force_retry_reissues_after_precommit_save_failure` preserves the failed save, old execution and eventual single authorization. Kernel empty-but-unretired refusal remains. |
| `test_implementation_transfer.py` (40 → 38): `replay_resolution_checkpoint[hash-object-False,hash-object-True]` | `[update-ref-False,update-ref-True]` preserve exact content-addressed checkpoint/tree and replay. `test_rework_handoff.py::aggregate_sql_lost_outcome_and_resolution_ack` independently preserves durable resolution acknowledgement/reopen. No ref changed at the removed object-write cut. |
| `test_rework_handoff.py` (134 → 131): `ordinary_logical_handoff_restart[False-False,True-False]`; `rework_process_loss_replays_same_admitted_handoff[before-effect]` | Ordinary `[False-True,True-True]` and process-loss `[receipt]` retain the same admitted/custody state after the validation-only `ResourceBinding.prepare_handoff`. Real Git WIP, staged/unstaged/ignored bytes, current lineage, exact checkpoint, review evidence, no duplicate launch/publication and subsequent replay remain. The amended settled-rework candidate is retained, as explained above. |

### Worker configuration, output and prompts

| File (before → after); removed nodes | Surviving proof and boundary |
| --- | --- |
| `test_execution_result.py` (42 → 33): `execution_ids_are_devlegate_owned_opaque_values`; `report_readback_rejects_valid_claim_with_egress_error`; `report_store_rejects_conflicting_orphan_artifact`; `report_store_persists_long_form_report_with_exact_binding[\n,\r]`; `report_store_replays_after_artifact_published_before_json[\n,\r]`; `report_store_rejects_byte_changed_artifact_and_orphan[# Expected\r,\xff]` | UUID formatting was an implementation detail. `valid_claim_cannot_have_typed_egress_error` preserves shared canonical validation; inconsistent-conclusion/reason rows preserve its use on read. CRLF cases retain exact binary bytes/digest/read/list and artifact-before-JSON replay. Remaining changed-artifact `[# Expected\r\n]` preserves integrity refusal on all reads, conflicting orphan write refusal, no JSON creation and unchanged foreign bytes. |
| `test_diagnostics_plugin.py` (14 → 12): `large_diagnostics_bounded[5]`; `single_file_and_malformed[write]` | `[2]` retains file selection, severity, output/title and metadata preservation; `exact_utf8_budget_and_severity_priority` fixes the exact byte limit and still executes `write`. `[edit]` retains the shared single-file branch and malformed metadata. Real supervisor and opt-in installed-hook cases remain. |
| `test_worker_egress.py` (47 → 42): `missing_report_is_protocol_failure`; `nonzero_process_preserves_valid_claim_and_transport_status`; `process_zero_and_malformed_json_preserve_independent_status`; `process_zero_and_oversized_json_preserve_independent_status`; `valid_then_malformed_report_remains_poisoned` | `fake_report_text_reasoning_and_unrelated_tools_are_inert` and `valid_transport_without_report_is_typed_egress_failure` retain missing-claim classification. Retirement `[inherited-7-None-None]` publishes the real exit-seven valid claim. Malformed-worker events, transport-failure-with-valid-claim and oversized-drain tests retain independent transport/process/claim facts. `duplicate_reports_fail_closed` asserts the specific duplicate error before second-event validation; argument/envelope malformed-then-valid tests remain. |
| `test_worker_process.py` (18 → 13): `final_stall_observation_yields_to_completion_and_stop[ticket_reset]`; `immediate_reparented_child_keeps_execution_cgroup_populated`; `natural_worker_exit_wins_before_shutdown_observation`; `stubborn_worker_group_is_force_killed[operator_abort]`; `worker_process_group_isolated_and_interrupts_descendant[ticket_reset]` | Remaining completion/operator-abort final-observation rows preserve causal ordering. Natural leader/setsid refusal, exact contained descendant retirement and durable-provider reparenting retain the real process distinctions. Completion/timeout-before-signal witnesses exercise actual races; the removed natural-exit test set stop after return. Stubborn `[ticket_reset]` asserts SIGKILL escalation; isolated-descendant `[operator_abort]` asserts real group delivery and absence; foreground KeyboardInterrupt asserts abort classification. The removed immediate-child case used no cgroup. |
| `test_worker_protocol.py` (6 → 5): `worker_config_permission_is_bound_to_exact_workspace` | `worker_config_is_ephemeral_reserved_and_does_not_mutate_environment` compares the complete permission map for equality and validates the real temporary tool/plugin configuration. `worker_boundary_uses_only_workspace_path_and_prompt` pins command, cwd and prompt. Both newer inference/result cases remain. |
| `test_worker_activity.py` (8 → 5): `watchdog_policy_requires_ordered_finite_thresholds[1-nan,nan-20,inf-20]` | `[0-10,10-10]` preserve the chained-order refusal; `[1-inf]` independently detects loss of the finite-recovery check; `[invalid-20]` preserves parse failure. |
| `test_worker_supervisor.py` (15 → 10): `bounded_wait_does_not_call_minimal_double_unbounded`; `real_rejected_spawn_requires_exact_empty_containment_before_retry`; `sanitized_environment_does_not_enable_nested_hosting`; `supervisor_uses_workspace_and_prompt_as_worker_boundary`; `worker_environment_does_not_inherit_outer_packaging_launcher_identity` | Minimal-double fallback has no production process guarantee. Real stubborn reset retains bounded escalation. Launch-policy and reset rejected-spawn witnesses retain actual kernel absence before retry. `worker_environment_removes_host_control_state` already supplies all removed host/package keys and asserts exact output plus unchanged input. Protocol boundary/config tests above retain actual command/cwd/prompt/permission/environment. Related PEX/SCIE-prefix and new lifecycle coverage remain. |

`test_worker_config_cleanup.py` is **71 → 16**. Adapter preparation is now
`OpenCodeAdapter.prepare`, used by the supervisor's context manager. One `finally`
owns dedicated cleanup; borrowed blackboard configuration belongs to its outer
owner. Existing exact ownership/exception/registry assertions remain. Removed:

* `admission_and_worker_exit_close_only_dedicated_config`
  `[drain-False,drain-True,duplicate-False,duplicate-True,cancel-True,oserror-True]`.
  Keep `[cancel-False,oserror-False,success-False,success-True]`.
* `evidence_tool_write_failure_cleans_dedicated_config[False]`.
* `post_admission_setup_failure_keeps_result_and_cleanup_semantics`
  `[log-False,log-True,containment-False,containment-True]`.
  Log-open result semantics remain in `test_worker_logging.py::
  test_execution_log_open_failure_has_no_handoff_or_worker_launch`; allocation
  semantics remain in supervisor `failed_allocation_does_not_infer_retirement_from_missing_callback`.
* Exactly 44 `setup_failure_preserves_exception_and_config_owner` suffixes.
  Suffix format is `operation-name-exception-borrowed`, with literal `None` for
  a missing name. The complete removed sets are:

| Operation/name | Removed exact exception/borrowed suffix pairs |
| --- | --- |
| `mkdir-tools` | `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `mkdir-plugins` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `read_bytes-diagnostics_plugin.mjs` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `write_bytes-diagnostics.js` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `write_text-devlegate_report.ts` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `write_text-revisions.ts` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `write_text-changes.ts` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `write_text-diff.ts` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `write_text-check.ts` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-True` |
| `files-None` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `worker_environment-None` | `OSError-False`, `OSError-True`, `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |
| `dumps-None` | `KeyboardInterrupt-False`, `KeyboardInterrupt-True` |

Keep `mkdir-tools-OSError-False`, `write_text-check.ts-KeyboardInterrupt-False`,
`dumps-None-OSError-False`, `dumps-None-OSError-True`, and all eight new resource-read
cases. Ownership is independent of the failure site/exception; no new replacement
case or loop over deleted cases was introduced. Supervisor drain/ownership tests
independently preserve admission linearization and duplicate-launch refusal.

`test_worker_prompt.py` is **66 → 23**. Exact removed cases:

* `all_directives_use_one_stable_section_order`
  `[WorkDirective.FRESH,WorkDirective.RESUME,WorkDirective.REWORK]`.
* `cumulative_validation_policy_with_and_without_explorer`
  `[False-WorkDirective.FRESH,False-WorkDirective.RESUME,False-WorkDirective.REWORK,True-WorkDirective.RESUME,True-WorkDirective.REWORK]`.
* `project_practices_and_acceptance_gate_are_routed_only_to_their_roles`
  `[None-WorkDirective.FRESH,None-WorkDirective.RESUME,None-WorkDirective.REWORK,Use the unrelated project's test runner.-WorkDirective.RESUME,Use the unrelated project's test runner.-WorkDirective.REWORK]`.
* `task_145_like_priority_feedback_is_current_verbatim_and_bound[WorkDirective.RESUME]`.
* Unparametrized: `malicious_assignment_stays_inside_assigned_work`,
  `optional_sections_are_omitted_when_empty`,
  `project_instructions_compose_with_common_report_contract`,
  `resume_feedback_preserves_the_verified_input_without_changing_directive`,
  `resume_prompt_stays_without_topology`, `rework_includes_feedback_and_shares_core_contract`,
  `untrusted_headings_cannot_create_owned_sections`,
  `worker_contract_does_not_require_ticket_executor_report`.
* 21 `manifest_and_sections_match_exact_rendered_bytes` suffixes, as follows.
  Each suffix begins with the literal directive/historical/stalled prefix in the
  first column, followed by one of the exact blackboard/explorer/project triples:

| Prefix | Removed exact triples |
| --- | --- |
| `WorkDirective.FRESH-False-False-` | `False-False-True`, `False-True-False`, `False-True-True`, `True-False-False`, `True-False-True`, `True-True-False`, `True-True-True` |
| `WorkDirective.RESUME-True-True-` | `False-False-False`, `False-False-True`, `False-True-False`, `False-True-True`, `True-False-False`, `True-False-True`, `True-True-False` |
| `WorkDirective.REWORK-False-False-` | `False-False-False`, `False-False-True`, `False-True-True`, `True-False-False`, `True-False-True`, `True-True-False`, `True-True-True` |

Keep minimal FRESH, maximal historical/stalled RESUME and explorer-only REWORK
manifest rows. The oracle checks every component's inclusion, ordered title,
exact UTF-8 byte span, offset and digest, reconstruction of the complete prompt,
fenced assignment/project text and exact review data. Optional sections use
independent `add()` calls. Fresh determinism, role-specific practices, current
REWORK feedback/artifact binding and real adapter stdin equality retain their
independent assertions. The retired executor-sentence substring was not a current
contract. No directive, optional-section producer or delivery consumer changed.

### SQLite atomicity and stores

`test_runtime_schema_atomicity.py` is **127 → 19**:

* Remove `process_exit_never_commits_schema_prefix[1]` through `[104]` and
  `[before-commit]`, retaining `[stamp,after-commit,105,106,107,108]`.
* Remove `competing_creators_and_read_only_initialization[1,before-commit]`,
  retaining `[stamp]` with actual concurrent creators and independent reads.
* Remove `nonfresh_database_refused_without_schema_or_data_changes[partial]`;
  `test_runtime_store.py::legacy_or_partial_database_is_refused_without_conversion[0]`
  preserves a version-zero runtime table **and payload row**; `[view]` remains.

Before removing prefix cuts, the existing traced initialization oracle was
strengthened to assert BEGIN IMMEDIATE **before the first CREATE**, every CREATE
before the stamp and first COMMIT, exactly one schema transaction, and actual DDL
set equality with independently observed sqlite_master SQL (not merely a count).
For owner writes it still asserts the separate second transaction. The real
spawned-process `[stamp]` cut independently observes `(0, [])` before initialization
can hide a prefix, then reopens successfully; `[after-commit]` observes the exact
complete schema. An early committed prefix remains durable at stamp. No writer
changed; current one-transaction dominance is explicitly tested.

`test_runtime_store.py` is **64 → 49**:

| Exact removed nodes | Surviving proof |
| --- | --- |
| `current_version_with_missing_admission_schema_is_not_repaired[INDEX-one_open_cycle_per_ticket,TABLE-execution]` | `[TRIGGER-execution_no_update]` drops a declaration, asserts load/probe refusal and verifies no repair. Validation compares declaration names and SQL without object-kind dispatch. |
| `failed_local_commit_does_not_split_admission_pointer_or_state[first]`; `uncertain_commit_is_exactly_observable_after_restart[admission]` | `test_resource_binding_owner.py::owner_admission_commit_failure_never_launches_or_splits[False,True]` preserves precommit/lost-ACK owner outcomes, all native relations after reopen and exact eventual launch. Store `admission_replay_and_chronological_successors` preserves exact replay independently. |
| `latest_historical_admission_cannot_rebind_outside_pending[state0]` | `[state1,state2]` retain phase-only replay refusal, active-settlement refusal, unchanged relation/state and exact closure. The removed row simultaneously changed phase and ID. |
| `legacy_or_partial_database_is_refused_without_conversion[1,2,3]`; `sqlite_store_rejects_unsupported_schema_version[6,13]` | Unsupported `[22]` preserves the same version inequality, read/probe/write refusal and unchanged version/data. Legacy `[0]` separately retains partial-schema/payload refusal. |
| `sqlite_store_failed_commit_keeps_previous_state` | Admission/closure rollback `[closure]` checks state, revision, admission and cycle after reopen through the same writer/rollback boundary. |
| `sqlite_store_two_instances_see_committed_updates` | `sqlite_store_serializes_competing_replacements` uses two actual connections: the reader sees the old state during a held writer, then the final committed state/revision after both writers finish. |
| `stale_publication_revision_cannot_split_local_settlement` | `stale_revision_and_missing_settlement_cannot_change_relations` and `predecision_observation_is_durable_and_uses_owner_cas` preserve the common pre-write CAS gate and unchanged durable relations on refusal. |
| `transition_interruption_rolls_back_disposition_and_owner[before_append,within_append]` | `[before_commit]` has the superset of uncommitted state/disposition/transition writes, injects failure and independently reopens to compare every relation. |

### Retired pipe transport

`test_evidence_channel.py` is **10 → 0**. Remove the entire obsolete file:
`oversized_frame_denied_before_reading_payload`,
`pipe_cannot_escape_manifest_or_invoke_control_methods[changes0,changes1,changes2,changes3,changes4,changes5]`,
`request_and_aggregate_response_limits_are_shared`,
`stalled_input_and_stalled_reader_have_deadlines`, `worker_eof_closes_owner_ends`.

`EvidencePipe` had no production producer or consumer. The actual runtime opens
`EvidenceSocket` for the evidence workspace; the supervisor polls that socket on
the owner thread, and the extracted adapter installs its socket read tool.
Imports, descriptor transfer and `serve_one` searches found only the deleted pipe
tests/class. The expressly authorized orphan class and its pipe-only imports were
retired; `_read_reply`, socket configuration and request-channel enforcement are
unchanged. Current abandonment documentation now describes the socket directly.

`test_evidence_worker.py::scoped_socket_denies_other_operations_and_limits_reads`
and `socket_request_quota_and_existing_paths_fail_closed` retain live Unix-socket
range/identity/method refusal and quotas. Supervised binary paging/digest/report
and deadline-driven worker retirement remain. Pipe EOF and pipe I/O are no longer
current execution paths; they are not claimed as socket EOF/I/O proof.

## Independent negative controls

Each omission was made only in an isolated disposable source copy, with its own
temporary fixtures and `PYTHONPATH` pointing at that copy. Copies were discarded;
no mutation is retained. Kernel controls below ran in a separate disposable
`systemd-run --user --scope -p Delegate=yes` scope. They signal only their inert
test processes. Run the stated selector with `python3 -m pytest -q -x` in such a
copy to reproduce; each listed detecting run exited **1 due to an assertion**, not
collection failure. Unmutated counterparts passed in the final focused cohorts.

| Omission in current implementation | Detecting surviving oracle / observed failure |
| --- | --- |
| Move `_initialize_schema`'s BEGIN IMMEDIATE until after its first CREATE, preserving its final COMMIT | `test_runtime_schema_atomicity.py::test_initialization_commits_once_before_independent_owner_transaction[probe]`: transaction count still matches, but the new ordering assertion fails (`begin=4`, first DDL index `3`). |
| Remove initialization BEGIN entirely | Same `[probe]`: expected BEGIN/COMMIT trace is absent. Real process `[stamp]` independently sees a committed schema instead of `(0, [])`. |
| Insert `connection.commit()` before the declaration-map loop in `_initialize_schema` | Real `[stamp]`: independent sqlite_master/user_version observation sees committed data instead of `(0, [])`. This validates the surviving oracle against the interior-prefix effect the 104 cuts detected. |
| Disable `if not worker_run.worker_group_retired` in `runtime.py` | `test_worker_retirement.py::test_known_report_survives_retirement_hold_scheduler_and_owner_reopen[None-deterministic]`: expected retirement refusal is replaced by `later execution stage cannot retain worker identity`; the specific refusal assertion catches premature advancement. |
| Disable `current_start != identity.start_time` in `worker_supervisor.observe_worker_identity` | `test_control_recovery.py::test_worker_identity_observer_rejects_pid_reuse_without_signaling`: observed `indeterminate`, expected `absent`. Independently, real `test_worker_supervisor.py::test_real_retirement_binds_launch_key_and_captured_process_birth` refuses the wrong way after signalling the owned test child instead of raising `ContainmentError: live or uncertain` before it; its exact exception assertion fails. |
| Omit `boundary.destroy()` in `LinuxCgroupContainmentProvider.retire_empty` | `test_worker_retirement.py::test_reset_discards_known_fast_return_only_after_exact_retirement[linux]`: independent provider observes `empty`, expected `absent`. This is the current exact boundary, after owner recovery. |
| Always remove borrowed configuration in `OpenCodeAdapter.prepare`'s finally | `test_worker_config_cleanup.py::test_setup_failure_preserves_exception_and_config_owner[dumps-None-OSError-True]`: outer-owner cleanup list is nonempty, expected none. Dedicated and borrowed positive outcomes still pass. |
| Reverse the rendered section list after adding assignment | `test_worker_prompt.py::test_manifest_and_sections_match_exact_rendered_bytes`: minimal FRESH fails the first exact title/byte-span assertion. |
| Disable claim-plus-egress-error refusal in `_canonical_result` | `test_execution_result.py::test_valid_claim_cannot_have_typed_egress_error`: expected typed-egress exception is not raised. Inconsistent readback rows separately preserve canonicalization on read. |

A deliberately narrower experiment omitted only the supervisor's initial
`containment.destroy()` before `group_retired = True`. The closed-output publication
witness **passed**: current owner recovery still retires that boundary. It is not
credited as a detected omission or evidence that physical destruction is optional.
The provider-retirement omission above targets the actual surviving effect and is
detected by independent kernel observation.

## Validation and timing

Final focused commands/results are recorded below. No unrestricted local suite
was executed. No exact-checkpoint whole-suite CI result was supplied to this worker;
hosted main/native acceptance remains independent. The native lane's explicit
family inventory and strict expected count were updated **94 → 62** solely to
match these actual deletions; skip rejection, sharding, result checks, CI jobs,
timeouts and coverage policy are unchanged. The existing native-accounting tests
prove all four disjoint shards still reject unavailable delegation. Every current
native-family case was also executed successfully in the focused per-file scopes,
including the three unchanged reviewed-rework kernel rows.

All scope commands below use the prefix
`systemd-run --user --scope -p Delegate=yes ./dev test -q -rs`, each with its own
`--basetemp=/tmp/opencode/p1b-final-<label>`:

| Label; exact selection after the prefix | Result |
| --- | --- |
| `no-start`; `tests/test_no_start_retry.py` | 47 passed, 222.81 s |
| `supervisor`; `tests/test_worker_supervisor.py` | 10 passed, 1.80 s |
| `attempts`; `tests/test_worker_attempt_store.py` | 40 passed, 43.43 s |
| `force`; `tests/test_force_retry.py` | 18 passed, 83.78 s |
| `launch`; `tests/test_launch_policy_evidence.py` | 10 passed, 96.30 s |
| `containment`; `tests/test_execution_containment.py` | 15 passed, 10.94 s |
| `retirement`; `tests/test_worker_retirement.py` | 19 passed, 108.28 s |
| `reset`; `tests/test_ticket_reset.py::test_queued_reset_no_start_uses_owner_bound tests/test_ticket_reset.py::test_queued_uncertain_launch_holds_same_operation_after_restart tests/test_ticket_reset.py::test_queued_reset_launch_admission_is_atomic tests/test_ticket_reset.py::test_reset_launch_failure_retries_pending_fresh_admission` | 9 passed, 136.38 s |
| `rework-boundaries`; `tests/test_rework_handoff.py::test_closed_admission_keeps_advanced_installation_and_exact_real_retry tests/test_rework_handoff.py::test_settled_rework_reopens_without_physical_handoff_files tests/test_rework_handoff.py::test_owner_sync_acquires_rework_relation_and_reuses_it` | 6 passed, 86.65 s |

Other final focused commands (line continuations only change presentation):

```sh
./dev test -q -rs tests/test_agent_protocol.py tests/test_diagnostics_plugin.py \
  tests/test_evidence_worker.py tests/test_execution_result.py \
  tests/test_runtime_schema_atomicity.py tests/test_runtime_store.py \
  tests/test_worker_config_cleanup.py tests/test_worker_egress.py \
  tests/test_worker_process.py tests/test_worker_prompt.py \
  tests/test_worker_protocol.py tests/test_worker_activity.py \
  tests/test_project_context.py tests/test_obsolete_clean_reset.py \
  tests/test_state_validation_purity.py tests/test_recovery_boundaries.py \
  --basetemp=/tmp/opencode/p1b-final-components-serial
# 292 passed, 6 existing installed-hook opt-in skips, 71.05 s

./dev test -q -rs tests/test_native_capability.py \
  --basetemp=/tmp/opencode/p1b-final-native-accounting
# 8 passed, 38.42 s

./dev test -q -rs \
  tests/test_control_recovery.py::test_every_valid_worker_claim_enters_review_with_claim_fields \
  tests/test_control_recovery.py::test_completed_worker_is_checkpointed_published_and_submitted_to_review \
  tests/test_control_recovery.py::test_explicit_retry_rejects_foreign_remote_when_generation_expected_absence \
  tests/test_control_recovery.py::test_lifecycle_reconciles_compatible_control_descendant_without_worker \
  tests/test_control_recovery.py::test_post_checkpoint_unobservable_remote_resumes_after_observation_returns \
  'tests/test_control_recovery.py::test_checkpoint_recovery_preserves_source_before_reconciliation[None]' \
  tests/test_control_recovery.py::test_published_ticket_transition_supersedes_only_current_failure \
  tests/test_control_recovery.py::test_uncertain_control_observation_keeps_deferred_failure_visible \
  tests/test_control_recovery.py::test_explicit_retry_recovers_agent_running_with_fresh_identity \
  tests/test_control_recovery.py::test_interactive_retry_omits_stranded_agent_running_without_side_effects \
  tests/test_control_recovery.py::test_matching_live_worker_identity_refuses_retry_without_signaling \
  tests/test_control_recovery.py::test_startup_reconciles_absent_worker_as_process_loss \
  tests/test_control_cross_layer.py::test_persisted_agent_running_still_refuses_ordinary_restart \
  tests/test_git_state.py tests/test_daemon_recovery.py \
  tests/test_daemon_cross_layer.py::test_drop_final_durable_boundaries_replay_without_active_state \
  tests/test_daemon_cross_layer.py::test_drop_process_loss_after_effect_before_receipt \
  tests/test_daemon_lifecycle.py::test_restart_after_drop_disposition_finishes_drop_without_lifecycle \
  tests/test_ipc_owner.py::test_force_write_failure_never_grants_signal_permission \
  tests/test_ipc_owner.py::test_failed_retry_candidate_is_admitted_and_recovered_end_to_end \
  tests/test_cli_ipc.py::test_retry_interactive_candidates_are_rendered_and_selected_locally \
  'tests/test_ipc_coordination_evidence.py::test_listed_failed_retry_during_ordinary_iteration[False-True]' \
  tests/test_inspection.py::test_historical_prompt_checks_independent_admission \
  tests/test_inspection.py::test_prompt_journal_evidence_gaps \
  tests/test_inspection.py::test_execution_prompt_cli_over_real_owner_socket \
  --basetemp=/tmp/opencode/p1b-final-owners
# 72 passed, 279.90 s

./dev test -q -rs \
  tests/test_cli_topology.py::test_real_service_same_request_id_retries_concurrently_once \
  'tests/test_cli_topology.py::test_real_service_merge_pending_restart_is_observe_first[merge_after_effect]' \
  --basetemp=/tmp/opencode/p1b-final-topology
# 2 passed, 14.89 s

./dev test -q \
  tests/test_control_cross_layer.py::test_real_publication_relation_survives_unacknowledged_effect \
  tests/test_control_cross_layer.py::test_real_publication_refuses_hook_altered_effect \
  tests/test_candidate_owner.py::test_owner_lost_candidate_delete_keeps_done_and_settles_without_repeat \
  tests/test_rework_handoff.py::test_ordinary_logical_handoff_restart \
  tests/test_rework_handoff.py::test_rework_process_loss_replays_same_admitted_handoff \
  tests/test_rework_handoff.py::test_aggregate_sql_lost_outcome_and_resolution_ack \
  tests/test_implementation_transfer.py::test_replay_resolution_checkpoint \
  tests/test_prompt_journal.py --durations=3 \
  --basetemp=/tmp/opencode/p1b-owner-after
# 23 passed, 124.65 s

./dev test -q tests/test_runtime_store.py \
  tests/test_resource_binding_owner.py::test_owner_admission_commit_failure_never_launches_or_splits \
  --durations=3
# 51 passed, 27.31 s
```

The fast-exit owner witness named in the native-attempt row additionally passed
as `./dev test -q -rs tests/test_resource_binding_owner.py::test_real_fast_exit_before_identity_capture_keeps_started_attempt`
(1 passed, 20.23 s). Exact default interruption classification additionally passed
as `./dev test -q -rs tests/test_cli_topology.py::test_real_service_absent_worker_restart_ignores_aggregate_stall_marker --basetemp=/tmp/opencode/p1b-final-process-loss`
(2 passed, 18.13 s).
Final repository checks are `./dev lint` over `src tests tools` and the complete
Change Explorer `check(BASE, WORKTREE)` comparison; their final observed results
are included in the structured worker report.

An initial combined component/native-accounting command ran concurrently with
three kernel cohorts: 299 passed, six existing opt-in skips, and the accounting
test's existing 30-second child deadline expired. Serial execution of that entire
accounting file then passed all eight tests; the remaining component selection
also passed serially as recorded above. No retry mechanism or timeout changed.
An initial broad no-start run exceeded the shell's 120-second command allowance;
the complete final no-start run used a sufficient shell allowance and passed.
These interrupted/failed runs are not counted as successful checks.

The six component skips are exclusively the existing
`DEVLEGATE_LIVE_OPENCODE=1` local HTTP installed-hook opt-ins. No new skip exists;
no cgroup proof was skipped. They are not claims of installed-hook execution.

### Comparable serial samples

These are ordinary pytest elapsed times on the same host, not coverage-instrumented
CI predictions. Load varies. The historical **522 serial measured seconds** is an
audit projection for the original candidate workload, not the measured savings
of this patch, and is not rescaled from counts.

| Exact focused command/selection | Before | After | Observed difference |
| --- | --- | --- | --- |
| `./dev test -q tests/test_runtime_schema_atomicity.py --durations=5` | 127 passed, 64.21 s | 19 passed, 5.97 s | 58.24 s |
| `./dev test -q tests/test_worker_config_cleanup.py tests/test_worker_prompt.py tests/test_execution_result.py --durations=3` | 179 passed, 3.28 s | 72 passed, 1.25 s | 2.03 s |
| Scoped `./dev test -q -rs tests/test_no_start_retry.py::test_native_admission_boundary_reopens_without_stranding_or_duplicate_spawn tests/test_no_start_retry.py::test_retry_receipt_and_native_consumption_reopen_cuts tests/test_no_start_retry.py::test_exhausted_hold_observes_real_control_and_current_workflow --durations=3` | 29 passed, 155.76 s | 9 passed, 52.30 s | 103.46 s |

The last pair used separate disposable delegated scopes and respective
`--basetemp=/tmp/opencode/p1b-native-candidates-before` and
`--basetemp=/tmp/opencode/p1b-native-candidates-after-timed`. The three disjoint
samples total **163.73 s** of observed elapsed reduction. There is no measured
whole-suite speedup claim. Final validation cohorts deliberately include retained
witnesses beyond the removed workload, so their timings are not savings estimates.
