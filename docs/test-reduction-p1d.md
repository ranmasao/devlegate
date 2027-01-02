# P1-D deletion record (0.5.8)

Bounded audit slice, measured 2027-01-01. This records test proof and collection,
not an architecture change, suite profile, coverage exemption or fixed-count rule.

## Accounting

Full collection (`./dev test --collect-only -q`, without executing the unrestricted
suite) changed **3,805 → 3,533**: **272 deleted IDs, zero additions**. An independent
set comparison against explicitly enumerated assignment selectors found zero
unlisted removals and zero missing intended removals. All 275 supplied candidate
cases were present: 272 removed and the three exceptions below retained. No
already-absent case was charged as a deletion. Every other collected ID survives,
including original parameter IDs whose automatic indices would otherwise shift.

The historical 4,052-case audit is 247 cases larger than this admitted baseline.
The existing [P1-A record](test-reduction-p1a.md) accounts for 126 earlier deletions
(3,931 → 3,805); the preceding 121-case difference is outside this slice. These
prior reductions are not included in the 272 or the timing observations below.

### Retained exceptions

| Exact candidate retained | Current technical distinction |
| --- | --- |
| `tests/test_log_reader.py::test_ticket_follow_diagnoses_persistent_invalid_state[missing]` | Deletes an already resolved ticket in a later committed observation and requires immediate refusal after one poll. `test_ticket_follow_reports_initial_unknown_ticket` refuses before following starts; it does not prove that later disappearance is diagnosed. Ambiguous and nonregular later evidence remain separate cases too. |
| `tests/test_service_snapshot.py::test_unchanged_owner_publication_does_not_acquire_write_transaction` | Exercises the real engine/store connection path, observes the first `BEGIN IMMEDIATE`, then rejects repeat writes and asserts current attributed publication. The proposed `test_workflow_projection.py::test_owner_observation_avoids_unused_graph_and_unchanged_write` currently calls `workflow_index.observe` directly on an in-memory connection, not the owner wrapper. It cannot alone detect an extra owner/store write. Both boundaries survive. |
| `tests/test_worker_logging.py::test_worker_protocol_renders_events_and_stderr` | Requires ordinary console stdout **and raw console stderr** in the default visible-output mode. The proposed persisted-output witness explicitly uses `show_worker_output=False` and asserts empty console streams. Oversized stdout framing and raw activity do not independently assert ordinary raw stderr visibility. Keep this inexpensive console detector alongside quiet persisted logging. |

All three retained cases passed. These are conservative proof-boundary exceptions,
not skips, deferred deletions or newly manufactured cases.

### Affected file collection

Names below are `tests/test_<name>.py`.

| File | Before → after | File | Before → after |
| --- | ---: | --- | ---: |
| arch_format | 18 → 9 | blackboard | 21 → 17 |
| candidate_owner | 44 → 39 | change_explorer | 28 → 26 |
| clean_preview | 77 → 34 | cli_cross_layer | 29 → 27 |
| cli_ipc | 50 → 48 | cli_parser | 54 → 53 |
| control_git_workflow | 7 → 3 | control_recovery | 131 → 130 |
| control_scheduler | 38 → 37 | control_workspace | 99 → 94 |
| daemon_cross_layer | 42 → 38 | daemon_host | 16 → 14 |
| deb_package | 32 → 29 | dev_setup | 16 → 15 |
| distribution_graph | 33 → 26 | full_source | 14 → 13 |
| host_installation | 18 → 16 | hosted_status_output | 86 → 61 |
| inspection | 124 → 115 | ipc_cross_layer | 10 → 7 |
| ipc_dispatch | 27 → 25 | ipc_owner | 38 → 36 |
| ipc_transport | 22 → 21 | launcher | 7 → 4 |
| log_follow_observation | 27 → 17 | log_reader | 83 → 69 |
| native_install | 70 → 51 | native_install_preflight | 38 → 34 |
| output | 79 → 50 | project_lifecycle | 32 → 30 |
| service_diagnostics | 21 → 18 | service_snapshot | 49 → 46 |
| snapshot | 7 → 4 | source_preflight | 5 → 4 |
| standalone_builder | 35 → 27 | standalone_package | 36 → 28 |
| systemd_supervisor | 36 → 29 | ticket_source | 63 → 50 |
| workflow_recovery_contract | 1 → 0 | workspace_prune | 32 → 29 |

## Exact selector and witness ledger

In this ledger, file names omit `tests/test_` and `.py`; every function name omits
the common `test_` prefix. Thus `snapshot::snapshot_retries_when_runtime_state_changes`
means the single exact unparametrized node
`tests/test_snapshot.py::test_snapshot_retries_when_runtime_state_changes`.
`name[a,b]` means two separate exact suffixes `[a]`, `[b]`, not a wildcard.
Finite complement selections below describe the **admitted collected domain**,
not future parameter rows. All unmentioned cases remain collected.

### Packaging, source and launchers

| Removed nodes | Surviving proof and current mechanism |
| --- | --- |
| arch_format::arch_archive_is_reproducible_across_umask; native_payload_custom_license_root_is_used_for_every_license_member | `real_arch_assembly_retains_manifest_license_tree_and_rejects_extra` compares actual package bytes across both umasks, assembles and validates the custom license root, and asserts the default license root absent. `arch_directory_modes_and_mtree_are_umask_independent` retains both modes and real extracted MTREE validation. |
| arch_format::native_payload_rejects_noncanonical_layout_destinations: seven suffixes, the original `{usr//bin/devlegate, usr/bin/./devlegate}` × `{executable,documentation,licenses,provenance}` minus `usr/bin/./devlegate-executable` | The remaining exact suffix rejects the shared `value != PurePosixPath(value).as_posix()` guard; `PayloadLayout.__post_init__` applies the same validator in one field loop. No layout or safety branch was removed from production. |
| deb_package::deb_validator_accepts_standalone_with_host_dependencies; owned_deb_builder_is_byte_reproducible_without_package_manager; generators_consume_shared_runtime_authority[remove-debian] | `production_deb_builder_sets_maintainer_and_passes_validator`, `deb_and_arch_preserve_one_verified_payload_and_reject_tampering`, and remaining `generators_consume_shared_runtime_authority` rows retain actual package acceptance, extracted payload/metadata, tampering refusals and two-build byte equality for both builders. `[inventory-debian]` exercises the same dependency comparison as removal. |
| dev_setup::local_content_is_preserved_before_pin_transition[staged] | `[tracked,untracked,ignored]` preserve local bytes and the old pin with no environment setup after refusal. Tracked and staged both produce nonempty porcelain status before pin transition. Other staged-gitlink regressions remain independent. |
| distribution_graph::artifact_discovery_uses_actual_filename; nested_component_execution_emits_frozen_hierarchical_ids; semantic_plan_is_frozen_and_in_dependency_order | Real standalone, Debian and Arch adapter families retain actual frozen leaf IDs, target dependency order, completion counts and artifact paths. The deleted synthetic tree and step-count assertions add no production adapter boundary. |
| distribution_graph::package_preflight_failure_precedes_wheel_builder; tty_failure_clears_line_without_counting_failed_step | `arch_package_preflight_failure_precedes_all_packaging_components` refuses before target construction through the shared preflight. `package_tty_failure_reports_diagnostic_without_counting_failed_leaf` drives failure through the package entry point and preserves zero completed failed leaves and final diagnostics. |
| distribution_graph::package_help_has_target_options; target_parser_rejects_pip | Generic argparse help/unknown-word cases. `package_parser_errors_are_concise[argv1-dev: package: unknown command banana]` retains actual choice refusal and code 2; command-oriented public help remains. |
| full_source::arbitrary_submodule_is_validated_without_nanoyaml_assumption | `nested_submodules_are_recorded_and_materialized` builds and validates real arbitrary `vendor/a` and `vendor/a/nested/b`, checks exact commits in SOURCE-MANIFEST and extracted files. |
| source_preflight::missing_submodule_directory_fails | `uninitialized_gitlink_fails_with_path_and_expected_identity` enters the same missing-directory branch and additionally pins the path, expected commit and repair instruction. |
| launcher::current_python_launcher_keeps_source_invocation; proven_eager_scie_metadata_selects_outer_executable; standalone_launcher_is_just_an_executable | `spoofed_or_ambiguous_scie_metadata_keeps_python_launcher` asserts the exact Python argv; `interpreter_mode_scie_argv0_still_selects_outer_launcher` asserts the actual ELF launcher (product code does not read argv0); `internal_background_command_uses_injected_launcher` pins executable plus real background arguments. |
| standalone_builder::builder_python_version_floor[3-13-True]; cached_input_uses_verified_blob_without_download; verified_artifact_rejects_wrong_hash; standalone_assets_reject_corrupt_cache_and_redownload | Remaining version rows cover the tuple threshold and later major. `standalone_assets_use_cached_pbs_and_scie_jump` and `cached_pex_bootstrap_wheels_are_reused_without_download` forbid downloads and assert bytes. `cached_input_replaces_corrupt_blob_atomically` retains repair; `cached_input_rejects_mismatched_download` retains hash refusal and absence of cache/destination publication. All asset producers use this cache path. |
| standalone_builder::pex_bootstrap_policy_matches_pinned_pex; pinned_science_consumes_standalone_mirror_under_denial; scie_command_uses_local_standalone_asset_mirror; provenance_constants_are_json_serializable | `real_pex_science_consumes_warm_asset_mirror` consumes the real pinned PEX policy; stale policy refusal remains. All four `standalone_assets_match_pinned_science_reference_mirror` cases execute the same real Science helper with canonical mirror checks, including metadata/archive/size faults. `scie_builds_share_assets_but_not_pex_roots` asserts both loopback URLs and independent PEX roots. Serializing constants alone proves no extra contract. |
| standalone_package::canonical_identity_fails_closed[path0-wrong,path2-9.9.9,path3-wrong.whl,path4-wrong,path5-wrong,path6-wrong,path7-0.0.0]; safe_extract_rejects_special_members[1] | `[path1-20991231]` retains the canonical-input loop; `[path8-wrong]` retains whole toolchain equality. Bootstrap and each reproducibility condition retain separate rows. `safe_extract_rejects_symlinks` pins the same regular-file/directory allow-list refusal; FIFO and character-device cases remain. |
| ticket_source::retired_worktree_uses_exact_receipted_checkpoint | `published_candidate_export_without_disposable_workspace` uses a real owner checkpoint and confirmation, removes checkout and local ref, resolves/captures exact remote checkpoint bytes and checks retained native custody. |
| ticket_source::real_owner_publication_and_normal_retirement[completed,incomplete] | `[blocked]` retains real admission, committed report/generation, package capture, acceptance, restart and retirement. Source selection never reads the semantic claim conclusion. |
| ticket_source::filter_policy_state_compares_all_invariants_except_stderr[stderr,refs,index,status_returncode,status_stdout,owner_state,worker_attempt]; project_filter_policy_still_fails_closed[clean]; real_git_fixture_ignores_host_filters[clean-global]; unrelated_generation_directory_cannot_create_a_subject | The first seven only test the local assertion helper, which stays used by the real policy test. `[process]` retains specific active-filter refusal and unchanged refs/index/SQLite/native attempt. Other fixture-isolation rows stay. Relational source custody has no reader of the invented `bindings/` directory. |

### Filter, SQLite, owner and service boundaries

| Removed nodes | Surviving proof and fault/durable state |
| --- | --- |
| clean_preview::effective_filter_gate: 43 original suffixes, from `{local,global,system,include}` × `{False,True}` × `{clean,process}` × `{None,submodule,nested}`, excluding exactly `local-False-clean-submodule`, `local-True-clean-None`, `global-True-process-None`, `system-True-clean-None`, `include-True-process-nested` | Five unchanged oracles retain every scope, accepted inactive policy, blocked active policy, real `.clean` and `.process`, submodule acceptance and nested enforcement. `read_only_status_runner` uses one effective `git config --includes --null --list` and one driver tuple, applied per repository before status. Each test checks no filter sentinel, unchanged filesystem and SQLite observation. Separate attribute-source, colliding-name and unknown config/attributes/drift families remain. |
| blackboard::budget_commit_cuts_and_physical_reopen[closed]; note_transaction_cuts_and_physical_reopen[closed]; packaged_guidance_is_conditional[WorkDirective.RESUME,WorkDirective.REWORK] | `[before]` retains no uncommitted reservation/note on an independent connection, reopen and safe resubmission; after/lost/committed distinctions stay. Closed connection adds only a failed ignored rollback for budget and the same no-commit path for notes. `[WorkDirective.FRESH]` retains both flag values; directive does not interact with the packaged guidance flag. |
| candidate_owner::owner_restart_observes_candidate_without_repeating_creation[skip-recovery-intent,skip-recovery-remote,skip-recovery-confirmed,redundant-push-intent,redundant-push-confirmed] | `[None-intent,None-remote,None-confirmed]` preserve independent reopened owner, actual remote creation versus observation, one checkpoint/report and exact request/change counts. `[redundant-push-remote]` retains an intentionally real no-op push as an oracle negative control. Skipping recovery still fails ordinary second-owner review/report assertions. |
| change_explorer::large_text_with_small_change_can_be_diffed; worktree_diff_does_not_read_unrelated_large_file | `many_line_low_delta_diff_has_original_coordinates` applies the returned hunk to a real 10,000-line file and checks resulting bytes. `large_unrelated_worktree_file_does_not_block_inventory` checks small diff beside a 17 MiB tracked file, then inventories its actual large edit and refuses an oversized diff. |
| control_recovery::check_does_not_treat_orphan_worker_as_runtime_owner | `control_cross_layer::check_reports_stranded_runtime_state_not_ready` retains specific reconciliation-required and not-ready check output. Worker liveness is not check ownership authority; the removed extra live sleeping process added no enforcement branch. |
| control_workspace::cleanup_historical_success_logs_pass_and_confirmed_resources; retired_workspace_event_survives_state_validation_and_restart | `workspace_cleanup_reports_partial_apply_resources` retains logs and last-pass state with a real effect, instead of both collaborators stubbed. `historical_cadence_excludes_non_done_and_reconsiders_done` reopens the current aggregate inventory; the removed event used an obsolete per-ticket shape under the inventory key. |
| control_workspace::read_only_commands_do_not_materialize_or_rebind_execution[command0,command2]; read_only_status_does_not_materialize_execution_workspace | `[command1]` retains JSON status and `[command3]` the independent check route: actual CLI subprocess, retained durable state and absent removed checkout. Text/YAML rendering follows the shared observation. Current fresh-workspace status only observes; it does not enter mutable preparation. |
| service_snapshot::failed_status_refresh_retains_last_published_view; restarted_active_execution_has_no_current_service_evidence[agent_pending-lifecycle,agent_running-post-worker] | The first injected `status_view` fault is unreachable: `_refresh_published_status` only publishes progress/evidence. `status_and_service_publication_can_be_observed_between_generations` retains the real held publication with separate samples. Restart `[agent_running-worker-launch]` rejects process ownership before inspecting stage; all three positive current-service phase/stage cases remain. |
| snapshot::snapshot_retries_when_runtime_state_changes; snapshot_retries_when_ticket_contents_change; snapshot_retries_when_ticket_moves_and_changes | `snapshot_fails_after_continuous_instability` detects omitted state-token comparison. `cli_cross_layer::status_retries_when_control_workflow_changes_during_snapshot` commits at the same hook and asserts new rendered content; code/control HEAD and directory-kind races remain separate. The deleted content/move tests only asserted that their hook ran and status returned success. |

### CLI, daemon and IPC

| Removed nodes | Surviving proof |
| --- | --- |
| cli_cross_layer::dual_heads_are_distinct_and_workflow_is_control_only; status_table_and_machine_formats_share_service_state | `status_reports_nested_code_and_control_observations` asserts actual CLI payload branches and selected ticket; the first removed test only inspected fixture files. `cli_ipc::status_uses_daemon_ipc_without_fallback` and all `hosted_machine_payload_is_unchanged` rows preserve real IPC selection and exact JSON/YAML payloads. |
| cli_ipc::foreground_hosts_real_ipc_status_until_stopped; real_service_observers_succeed_during_owner_retry | `cli_topology::service_start_forms_are_idempotent_for_healthy_owner`, `real_service_sigkill_restarts_without_mutation`, `once_emits_one_startup_identity_block`, `real_service_many_observers_succeed_while_worker_runs` and `cli_ipc::real_service_admitted_retry_outlives_cli_process` retain real independent CLI/service/worker processes, published idle plan, startup identity, worker readiness and single launch. |
| cli_parser::terminal_state_helpers_remain_importable; control_scheduler::historical_review_protocol_marker_is_inert_and_upgrade_command_is_absent | Internal import compatibility has no product contract. The historical marker/command have no production reader/route; existing public parser and control-startup proofs remain. |
| control_git_workflow::sync_effect_boundary_tolerates_an_extra_observation; sync_effect_boundary_rejects_unexpected_mutation[unexpected0,unexpected1,unexpected2] | Only exercise a helper defined in that test file. The helper remains used to verify actual `sync_control` effects in `sync_control_trace_fetches_then_fast_forwards_once` and `sync_control_does_not_merge_an_already_current_checkout`. |
| daemon_cross_layer::daemon_has_no_unix_daemonization_path; foreground_service_command_constructs_one_service_engine; daemon_host::foreground_cli_remains_attached_until_host_returns | Source spelling and patched constructor/host observations are superseded by `cli_topology::real_service_graceful_lifecycle_waits_for_active_worker[stop,restart,signal,sigint]`: actual attached service process, worker lifetime, drain and replacement. |
| daemon_cross_layer::foreground_repeated_blocker_is_reported_until_changed; unrelated_devlegate_error_still_escapes_service; daemon_host::hosting_modes_are_explicit_and_startup_fd_is_only_transport | `daemon_recovery::recovery_blocker_logs_changes_and_resets_after_validation` pins changed-only logs **and** reset with exact sequence. `daemon_host::unhandled_host_failure_is_reported_by_offline_status` retains fatal propagation and durable diagnosis. `non_internal_host_cannot_self_reexec[external]` retains actual hosting-mode refusal; deleted constructor case only read arguments back. |
| ipc_cross_layer::many_read_only_clients_overlap_without_mutating_runtime; status_before_guarded_publication_exposes_progress_without_refresh; short_state_directory_context_cleans_external_resource | Real-service observer concurrency, `service_snapshot::status_observation_serialization_and_read_only_boundary`, `ipc_owner::published_reads_do_not_observe_repository_during_owner_iteration[True]`, real ping/status transport and `cli_ipc::status_before_diagnostics_preserves_live_identity` retain no refresh/Git, unchanged state, service identity and initializing diagnostics. Short-directory case tested test-support try/finally only. |
| ipc_dispatch::dispatch_uses_service_views_without_persistence_access; workspace_ls_routes_to_inventory | `ipc_transport::ping_and_status_work_and_plan_is_rejected_over_unix_socket` retains actual service identity, successful status and plan refusal. `ipc_owner::workspace_inventory_completes_while_mutation_owner_is_held` runs workspace-ls over the real socket on actual workspace resources. |
| ipc_owner::published_reads_do_not_observe_repository_during_owner_iteration[False]; read_only_ipc_remains_available_while_owner_retry_is_active | `[True]` retains blocked owner, successful status/retry-candidate publication and no-Git/no-repository traps. `failed_retry_candidate_is_admitted_and_recovered_end_to_end[True-False]` retains specific not-ready refusal before publication and after owner reopen. Real-service observers retain process concurrency; the deleted retry used a patched retry callback. |
| ipc_transport::oversized_read_response_is_attributed_refusal[cleanup-workspaces-payload1-submit_cleanup_workspaces] | `[workspace-ls-payload0-submit_workspace_ls]` retains the same inventory/preview condition, attributed refusal and later ping on the **same connection**. `[inspect-payload2-submit_inspect]` remains an independent inspection response boundary. |
| workflow_recovery_contract::workflow_recovery_protocol_covers_actual_owner_calls | AST/signature mirror, no effects. `control_recovery::completed_worker_is_checkpointed_published_and_submitted_to_review` executes actual recovery/owner calls and observes durable checkpoint/report/review. The now-empty test file is deleted. |

### Presentation, lifecycle and logs

| Removed nodes | Surviving proof |
| --- | --- |
| hosted_status_output::hosted_busy_semantics_and_layout[120,160,None]; hosted_comparative_collections[idle-80,idle-120,idle-160,idle-None,occupied-120,occupied-160]; hosted_exception_keeps_comparative_table[120,160,None]; hosted_routine_concision[False-120,False-160,False-None,True-120,True-160,True-None]; hosted_states_remain_honest_and_bounded[120,160,None]; hosted_synthetic_execution_rows[80,120,160,None] | `[80]` retains semantics, narrow layout, keyed indivisible details, idle/stopping/restarting/stale/unknown states and concision for both occupied values. Comparative `[occupied-80,occupied-None]` retains complete frames/values, both repository identities, active execution and all queues. Product emits one execution row, not the synthetic three. Other operator-sample transcripts retain all four widths. All machine/malformed/unattributed/source/conflict families remain. |
| output::grid_reflows_logical_rows_and_tracks_terminal_width; many_column_grid_keeps_frame_and_values; multi_column_grid_has_stable_row_separators; one_row_table_has_no_middle_separator; table_escapes_control_whitespace_in_cells; unicode_controls_and_opaque_overflow; pipe_keeps_full_values_and_embedded_lines | `active_execution_is_compact_and_wraps_long_title`, `joint_wrap_and_priority`, `multi_row_table_separates_rows`, `unicode_width_policy_and_minimum_overflow`, `cli_key_value_sections_share_logical_row_layout[Next runnable:-2-False]` and the real hosted comparative frames retain wrapping, separators, exact escaping/Unicode policy, opaque overflow and full redirected values. |
| output::machine_eligible_excludes_bound_ticket; non_empty_eligible_remains_visible; status_renderer_requires_explicit_service_state; status_text_exposes_active_execution_selector; operator_execution_projection_is_conservative[idle-None-idle,agent_pending-lifecycle-preparing,agent_running-worker-running-recovery-required] | `standalone_machine_status_is_independent_of_table_layout[json,yaml]` asserts exact eligible data with a bound ticket and forbids human rendering. `status_scheduler_decision_in_context` retains actual eligible/idle/preparing/recovery text and single ticket identity. Compact active-execution witness contains the selector and extra layout assertions. Signature introspection adds no runtime guarantee. |
| output::status_scheduler_decision_in_context: the eight original `-120` suffixes and seven original `-None` suffixes except the `runnable` row | Exact prefix tuples remain unchanged: `idle/none/no runnable tickets/no runnable tickets`; `runnable/run-worker/deterministic runnable ticket selection/bound resume: no`; `blocked/blocked/review is required before scheduling/review is required`; `bound/run-worker/resume persisted bound execution/preparing`; `failed/none/no runnable tickets/Failed executions`; `recovery/blocked/interrupted execution has ambiguous outcome; explicit operator handling is required/recovery-required`; `missing/blocked/control worktree is missing/control worktree is missing`; `retained/run-worker/resume persisted bound execution/recovery-required`. Join each tuple with `-` and append `-120` or `-None` for exact IDs. All eight `-80` and runnable `-None` stay. Width does not select decision semantics. |
| inspection::cli_output_conventions[--yaml]; cli_read_only_ipc[json-execution,yaml-ticket,yaml-workspace,json-workspace]; committed_report_bytes_survive_checkout_filters[\n,\r]; execution_cli_human_and_machine_views; ticket_render_evidence_and_long_text[120] | `[json-ticket,yaml-execution]` pins complete parsed payload equality, exact object/ID request and forbidden human renderers. Real owner/socket execution-prompt family exercises JSON/YAML/human plus oversized refusal. CRLF report case pins exact committed bytes despite a real checkout filter, then commits altered newline bytes and rejects integrity mismatch. `[80]` retains complete Unicode ticket/evidence ordering and bounds. |
| log_follow_observation::established_follower_observation_outage[True-sqlite,False-git]; resolved_empty_ticket_recovers_before_first_admission[True-git,False-git,False-sqlite]; unsampled_admissions_preserve_order_and_delayed_logs[False-None,False-git,False-sqlite,True-None,True-sqlite] | Established `[True-git,False-sqlite]` retains each classifier, recovery versus finite give-up, exact delivered bytes, warning count and observation cadence. Empty `[True-sqlite]` retains recovery before first admission. Unsampled `[True-git]` retains reset, predecessor ordering, delayed log creation, exact opens/bytes and no guessed log. Both errors classify before the shared retry/order logic. |
| log_reader::execution_follow_drains_after_terminal_report; execution_follow_exits_for_already_terminal_execution; execution_follow_ignores_unrelated_invalid_report; execution_follow_rejects_malformed_requested_report; execution_follow_waits_for_delayed_log_creation; execution_prefix_requires_unique_report; follow_remains_bound_to_resolved_execution | Respectively: `execution_follow_ignores_leader_exit_before_terminal_report`; full `execution_snapshot_follow_raw_parity`; `bound_execution_follow_does_not_enumerate_other_tickets`; malformed prefix parser plus dangling requested follow refusal; `execution_follow_zero_tail_includes_delayed_log`; unrelated-malformed prefix success plus `unproven_log_filename_does_not_resolve`; `execution_follow_ends_reportless_without_switching` and `execution_follow_does_not_switch_to_later_ticket_execution`. These retain exact byte or specific refusal assertions, not only return codes. |
| log_reader::ticket_follow_does_not_replay_report_before_state_transition; ticket_follow_waits_in_accepted_until_done; ticket_follow_drains_on_terminal_transition[False-abandoned,True-abandoned,False-done]; ticket_follow_rejects_changed_cached_evidence[remove]; ticket_follow_survives_report_checkout_materialization[True] | `ticket_follow_late_report_between_replacement_and_log_creation`, `ticket_follow_retry_reset_and_rework_after_reportless_execution`, drain `[True-done]`, cached `[alter]` and checkout materialization `[False]` retain exact whole output, report-before-transition, accepted waiting, terminal drain, missing cached (path,oid) pair and actual rematerialized report bytes. Malformed/inaccessible evidence remain separate. Initial unknown and post-start disappearance both remain. |
| native_install::cached_systemd_identity_mismatch_is_effect_free[wrong pid]; exceptions_require_affirmative_acknowledgement[no]; failed_rebuild_preserves_previous_artifact_and_restores_services[exception-arch,nonzero-arch,changed-arch,publication-arch]; failure_recovers_only_known_stopped_persistent_owners[True-build,True-stop,True-changed,True-old,True-partial,True-interrupted,True-install-interrupted,True-restart]; native_cross_schema_opt_in_refuses_before_other_owner_stop[False]; preflight_refusals_are_effect_free[ticket,uncertain owner]; repeated_rebuild_repairs_artifact_and_runtime_without_duplicate_packages[False-deb,True-arch] | Real stop receipt `[systemd]` proves supervisor disagreement on a real process; wrong-user stays. Empty/EOF consent and changed-exception `[no]` retain affirmative-consent refusal. Debian failure rows retain old artifact, known stopped persistent owners, interrupted/uncertain package preservation and no unauthorized restoration. Arch repair `[False-arch]` and active Debian `[True-deb]` retain both installer kinds and active restoration; these decisions occur in disjoint branches. Cross-schema `[True]` refuses before any owner stop with unchanged old DB. Ticket parser refusal remains; the deleted uncertain-owner row patched fixture-only `inventory`, whereas current admission uses `fleet_preflight`. Real current installed-reader review/blocked response stays in preflight tests. |
| native_install_preflight::complete_plan_aggregates_without_initialization_or_service_effects[options2-100]; health_race_never_creates_lock_or_runtime_directory[presence-lock,presence-locator]; offline_choices_are_exact_and_cannot_bypass_admission[@old] | **Amended rationale:** plan and apply now deliberately render different summaries. Keep actual apply `[options0-100]`, narrow human plan `[options1-45]` and exact JSON plan `[options3-100]`; remove only duplicate human plan width. Inactive-presence and ping retain lock/locator reproof before absence or healthy return, no created resources. `@old` names no registered project here; remaining unknown/inapplicable choices retain refusal. |
| project_lifecycle::top_level_lifecycle_systemd_failure_is_concise_cli_error[stop]; top_level_lifecycle_uses_persisted_compact_unit_name; host_installation::systemd_start_adopts_missing_host_record_after_success | Stale-manager stop `[pid]` retains concise CLI refusal/no signal; `[restart]` stays. Persisted legacy name is not derivable and pins the same stored-name route. Reload retry witness retains two refusals without host/authority adoption, then successful start and host adoption. |
| host_installation::top_level_install_and_uninstall_are_not_commands | No such parser routes exist; generic unknown-command refusal already survives. |
| systemd_supervisor::failed_daemon_reload_leaves_retryable_desired_unit[True]; install_is_atomic_and_uses_user_manager; missing_legacy_unit_is_reprovisioned_at_same_name; owned_stale_launcher_is_reconciled_in_place; remove_refuses_unmanaged_unit; start_stop_restart_never_use_ipc_lifecycle_requests; stop_submission_is_nonblocking_and_bounded | Reload `[False]` checks desired file and retry without rewriting; `reconciliation_uses_same_unit_through_lifecycle` rewrites stale launchers and uses the same unit; `two_project_units_and_operations_are_independent` pins both actual command sequences, including nonblocking stop; `stop_submission_times_out_without_bypassing_manager` pins timeout 5 and refusal. Legacy CLI reprovisioning, cross-project provenance refusal and CLI unmanaged-unit/retained-alias refusal remain independent. These are manager-runner policy proofs, not a claim of kernel systemd execution. |
| service_diagnostics::service_diagnostic_refuses_unknown_stage_before_write; service_diagnostic_round_trip_replaces_atomically[startup,restart]; workspace_prune::inventory_output[--json-prune,--yaml-ls,None-prune] | Invalid stage remains in field validator tests; `[runtime]` retains actual file replacement, round trip and no temp files. Inventory `[--json-ls,--yaml-prune,None-ls]` retains both IPC routes, both parsed machine formats and human bounds/provenance warnings through the common renderer. |

## Disposable negative controls

Each experiment copied source/tests/tools/packaging and project metadata to a fresh
`TemporaryDirectory`, used that copy's `src` on `PYTHONPATH`, and ran the named
retained node with `python3 -m pytest -q -rs NODE`. Existing fixtures owned all
Git/SQLite/socket/process resources. Only the copy was modified; it was removed
on exit. No mutation was applied to the working production source or live service.
All **25** controls below produced a pytest test failure (not collection failure).
Unmodified witnesses passed in the focused commands. These are targeted mechanism
checks, not a random formatting-module mutation score.

| Fault in disposable copy | Retained witness / observed failure |
| --- | --- |
| Omit `.clean` from driver tuple | Filter `local-True-clean-None`: dirty falsely reported clean. |
| Omit `.process` from driver tuple | Filter `global-True-process-None`: dirty falsely reported clean. |
| Use `--no-includes` | Filter `include-True-process-nested`: active nested filter missed. |
| Refuse any configured driver regardless of effective attributes | Filter `local-False-clean-submodule`: inactive driver incorrectly becomes unknown. |
| Erase Review titles in hosted grid | Comparative `occupied-80`: zero rather than ten complete-title tokens. |
| Drop exact exceptional detail lines | Exception `[80]`: exact `[D1] Row 2, Title` token missing. |
| Omit middle table separator | Exact two-row table frame differs. |
| Disable wrapping in table draw | Active execution title produces 348-cell line at width 88. |
| Truncate displayed values to 20 characters | Redirected Next-runnable witness loses exact title words. |
| Disable canonical layout spelling comparison | Remaining noncanonical executable case no longer raises. |
| Disable runtime state-token comparison | Continuous-instability snapshot succeeds instead of refusing. |
| Disable diagnostic stage membership | Invalid `[stage-unknown]` no longer raises. |
| Omit health lock identity reproof after presence | Inactive-presence lock case no longer refuses disappearance. |
| Omit affirmative exception consent | Empty answer proceeds instead of refusing before effects. |
| Omit install-pending/unknown-package recovery gate | Partial-install witness loses retained build-output-preserved evidence; independent restoration checks still refuse unsafe package. |
| Accept only installed-reader exit zero | Real current CLI review/blocked status incorrectly rejected. |
| Disable Git transient-outage classification | Established `[True-git]` exits on injected Git loss instead of recovering. |
| Disable SQLite transient-outage classification | Established `[False-sqlite]` loses the specific bounded-completion refusal. |
| Omit predecessor ordering edge | Unsampled `[True-git]` cannot establish chronology instead of delivering exact ordered output. |
| Omit canonical standalone input check | `[path1-20991231]` no longer raises. |
| Omit archive member allow-list | Symlink witness gets `tarfile.AbsoluteLinkError` instead of the specific product `PackageError`; no extraction outside the disposable tree occurs. |
| Route status IPC to guarded `status_view` | Published-read `[True]` receives application error from its no-repository trap instead of success while owner is held. |
| Omit current-process execution ownership comparison | Restarted worker-launch case incorrectly emits current-service evidence. |
| Omit manager PID agreement | Real stop-receipt `[systemd]` no longer rejects the actual service/manager disagreement. Its manager is an inert runner, not host systemctl. |
| Omit ticket cursor continuation drain | Terminal `[True-done]` loses exactly `drained\n`. |

Existing independent fault controls also remain: candidate recovery's real redundant
push, malformed/unknown conversion observations, report-byte corruption after a
checkout filter, package payload tampering, cached mismatched downloads, and real
Science metadata/archive/size faults under upstream denial. An initial ownership
mutation setup refused a nonunique textual match before running a test; it was
narrowed to the actual method and rerun successfully. It is not counted as proof.

## Focused validation and timing

Commands below use the ordinary serial runner, no coverage instrumentation. `D`
means the common prefix `./dev test -q -rs --durations=10`; temporary command
drivers only supplied the listed selectors and measured subprocess elapsed time.
No added tests, skips, xfails, deselections, exclusions, retries or test-timeout
changes were used. No unrestricted local suite was executed.
Rows below are execution-time cohorts, not additional final collection totals:
later deletions further narrowed host-installation, log-reader and published-read
owner selections. Their final affected witnesses were rerun in subsequent rows;
the authoritative final collection counts are the accounting table above.

| Selection after edits (paths under `tests/`) | Actual result |
| --- | --- |
| Complete `test_clean_preview.py`, `test_hosted_status_output.py`, `test_output.py`, `test_arch_format.py`; Blackboard budget/note physical-reopen and guidance families | 161 passed, 235.53 s |
| Candidate owner restart family; complete change explorer/control Git workflow; nested CLI status; CLI status IPC/no fallback | 35 passed, 22.63 s |
| Complete native-install and preflight; three affected log-observation families; complete launcher, service diagnostics, snapshot; CLI workflow snapshot race | 116 passed, 72.09 s |
| Complete standalone-package, host-installation, daemon-host; source fixture isolation/project filter/real owner retirement; distribution parser/help; completed control recovery; daemon blocker reset; all real graceful lifecycle cases | 75 passed, 93.46 s |
| Complete log-reader after initial deletion | 70 passed, 11.73 s |
| Final cached-report family; affected inspection machine/conventions/committed-byte/ticket-width families and complete real execution-prompt socket family; inventory output; setup local-content preservation; Python version floor | 21 passed, 28.33 s |
| Restart/current ownership/publication/retained real-owner no-write service families; partial cleanup/cadence/read-only commands; stranded check; independent workflow no-write; public CLI help | 23 passed, 27.12 s |
| Complete IPC cross-layer, dispatch, transport; published owner reads, real held-owner workspace inventory; before-diagnostics CLI; admitted retry/client lifetime; real service observer/start/crash/once witnesses; read-only publication serialization | 65 passed, 84.38 s |
| Complete systemd-supervisor and Debian-package; persisted legacy name, restart failure, stale-manager stop, unmanaged project removal, legacy reprovision; final published reads and retry recovery `[True-False]` | 66 passed, 12.83 s |
| Final complete standalone-builder and distribution-graph; real nested full-source; complete source-preflight; host reload/adoption; real candidate export; retained console and quiet logging plus oversized-event and raw-activity witnesses | 64 passed, 83.42 s |

The last row actually ran pinned PEX and Science/resource witnesses: no capability
skips. Previous native/IPC/process rows also had no skips. This is not a claim
that opt-in host systemd/kernel capability lanes ran; no such boundary was removed.

Comparable same-selector serial observations:

| Selection | Before | After | Measured local difference |
| --- | ---: | ---: | ---: |
| `test_clean_preview.py::test_effective_filter_gate` | 48 passed, 312.55 s | 5 passed, 27.48 s | 43 cases; 285.07 s |
| Complete `test_hosted_status_output.py` | 86 passed, 77.20 s | 61 passed, 67.40 s | 25 cases; 9.80 s |

Combined observed difference for these **68** cases is **294.87 s**, not an
extrapolation to all 272 cases or CI wall time. Host load varied substantially.
The audit's **772 serial measured seconds** was a historical projection on a
loaded coverage-instrumented machine for 275 candidates, not a reproduced saving.
One initial filter run hit the shell tool's 120 s budget after partial progress;
its partial result is excluded. The complete baseline used a longer shell budget;
pytest timeouts/policies were not changed.

After the hosted rendering helper and candidate negative-control scaffolding were
simplified, their final families passed again: **61 passed in 67.40 s** and
**4 passed in 22.22 s** respectively. The filter comparison above is also final.
Import cleanup was checked again with `./dev test -q -rs
tests/test_ipc_cross_layer.py`: **7 passed in 7.34 s**. Final `./dev lint` across
`src tests tools` reported `All checks passed!`; complete `check(BASE, WORKTREE)`
reported clean, no findings or continuation page. Temporary validation drivers
were removed. Existing hosted CI and exact-checkpoint acceptance remain external;
this local record does not invent an unrestricted CI result or coverage percentage.
