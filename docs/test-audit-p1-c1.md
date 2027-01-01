# P1-C1 deletion audit (historical verification record)

This is the bounded 0.5.8 first-wave test-only audit, not a new suite policy or
an architecture inventory. All 107 candidate cases existed at the admitted
baseline. Collection changed from **4,037 to 3,931**: **106 removed, zero added**.
The 15-case difference from the historical 4,052-case audit predates this patch;
it is not credited to this slice. No listed candidate was already absent.
Parameter IDs of every survivor are preserved, including generated `output3`
and `entries0`/`entries4`/`entries5` IDs.

## Kept exception and oracle corrections

`tests/test_control_workspace.py::test_missing_current_checkout_is_not_recreated_or_globally_pruned`
is kept. Its final assertion independently checks the exact surviving execution
ref after checkout loss. The proposed replacement,
`test_missing_checkout_resume_preserves_unrelated_registration`, asserts unchanged
registrations and no recreation but does not check that ref. Removing the former
would lose an observable Git guarantee. The unchanged-generation no-recreation
case does not assert a ref and can be removed using that same survivor.

Three existing oracles were corrected without adding collected cases:

* `test_control_lineage_effects_follow_proven_evidence` now requires the precise
  unreadable-evidence or conflicting-pin refusal, retaining specificity from the
  deleted copies as well as its write allowlist and proof-before-reset assertions.
* `test_read_only_proof_does_not_run_configured_clean_filters` additionally unsets
  the clean key and observes a process-only driver. Each observation checks the
  precise unproven reason, no driver marker, and an unchanged filesystem snapshot.
  The clean-key observation alone cannot detect omission of `.process` discovery.
* `test_reset_recursive_submodule_safety[True-nested]` counts actual worker entries,
  so the fresh-material assertions cannot pass because the worker never ran.

The two `test_workspace_cleanup_restart_converges_after_each_retirement_boundary`
cases, their second-ticket cleanup assertions, and the occupied-ref restart oracle
remain intact. Distinct dependency/native conversion cuts and real owner exit
are retained. The deleted direct-Git locale smoke had no product consumer; its
obsolete capability entry was removed from `TEST_BOUNDARIES.md`.

## Proof accounting

Names below omit the `test_` prefix. File aliases: CW = `test_control_workspace.py`,
DA = `test_dependency_application.py`, WA = `test_workspace_application.py`,
RB = `test_resource_binding.py`, RBO = `test_resource_binding_owner.py`,
RH = `test_rework_handoff.py`, WP = `test_workspace_prune.py`.
All files are under `tests/`. Full removed IDs and executable surviving selections
follow this table. This accounting uses `TEST_PLACEMENT.md` domains and
`TEST_BOUNDARIES.md` component/engine/production-exit boundaries; a Git subprocess
used by a fixture is not treated as an independent service topology.

| Candidate family / cases removed | Surviving proof and observable guarantee |
| --- | --- |
| CLI missing-dependency and malformed-ticket copies (2); workflow-consumer malformed/missing/cycle parameters (3); projection missing/cycle/metadata parameters (3) | `workflow_consumers.changed_commit_cannot_reuse_valid_graph[duplicate-duplicate ticket ID]` proves warm valid facts cannot authorize an invalid changed commit, blocked plan, stale prior revision refusal and absent current store. `workflow_projection.invalid_graph_never_schedules` retains duplicate, non-UTF-8 and conflicting-abandonment rows. `tickets.filename_duplicate_missing_dependency_and_cycle_fail` and `required_and_shaped_metadata_is_strict` retain the specific validator diagnostics. Consumers raise the shared diagnostics/store-invalid branch, not diagnostic-specific scheduling algorithms. |
| CLI product-workflow copy (1) | `control_cross_layer.product_workflow_copy_fails_closed`: same real CLI status request and product directory, same reason, also nonzero exit. |
| CLI wrong-control-branch copy (1) | `control_scheduler.control_init_rejects_wrong_or_unregistered_existing_path`: same CLI init, real wrong branch, exit 1 and exact wrong-branch diagnostic; unregistered-path half retained. |
| Mock-only bootstrap ordering (1) | `control_bootstrap_compat.real_bootstrap_lifecycle`: real root commit, staged workflow-only tree, exact published remote head, reattachment and unchanged product snapshot. The mocked collaborator order adds no independent durable guarantee. Current rows are `native`, `simulated`, `installed`, not the historical `orphan` spelling. |
| Interrupted control-sync component copy (1); runtime read-command trace parameters (2) | `daemon_cross_layer.merge_pending_control_merge_is_not_retried_then_fresh_syncs` proves interrupted one-merge behavior, unchanged real Git HEAD, then fresh sync. `control_git_workflow.sync_control_trace_fetches_then_fast_forwards_once` and `sync_control_does_not_merge_an_already_current_checkout` retain fetch/fast-forward effect rules. Existing effect-boundary negative controls reject reset/update-ref/push. Exact counts of read-only commands are measurement coupling, not another effect boundary. |
| Initial-unreadable lineage copy (1), existing-pin replay copies (2) | `control_recovery.control_lineage_effects_follow_proven_evidence`: unreadable and conflicting facts refuse with exact reasons and zero update-ref/reset; matching existing pin permits only reset; create permits create then reset with independent evidence reads. Replay copies had no distinct replay transition. Create-race and post-create unreadability tests remain. |
| Localized init adapter copy (1); redundant diagnostic-language parameters (10) | `git.ref_exists_uses_show_ref_status_not_localized_diagnostics`, opaque exact-ref/object/path absence and race rows, fatal nonsemantic-status row, and English unknown-revision refusal retain the status/structured-output branches. Diagnostic text only contributes error detail; it does not select absence. |
| Git remote malformed-output parameters (4) | Retained wrong-ref literal, `output3` multi-record, space-separated literal, empty-record literal and nonhex-OID literal cover identity, record count, field framing, empty input and object grammar respectively. `output3` alone is not claimed to prove all parser branches. Peeled ref is another wrong identity; `ref:` is another invalid OID; blank extra record and extra field repeat retained framing refusals. |
| Direct Git locale smoke (2) | No product guarantee: calls only `git init/status` and checks Git's own output. No replacement case. |
| CW ref-only trace `[0]` (1) | `[32]` retains the same exact observation trace over many targets and rejects any per-target call. |
| CW clean DONE no-report copy, remote-history dry run, simple resource retirement (3) | `done_published_changed_worktree_retires_without_historical_report` retires a real admitted changed checkpoint published to the product without a report; checks worktree/ref absence. WP `apply_retains_audit_and_replays_durable_result_after_restart` retains durable result replay. `control_cross_layer.accepted_ticket_is_fast_forward_integrated_and_completed` retains integrated cleanup and product publication. |
| CW post-finalization rediscovery (1) | RB `fresh_restart_and_read_only_proof`: exact workspace on reopen, identical proof and unchanged filesystem snapshot across repeated proof and preparation. |
| CW wrong execution branch (1) | RB `real_topology_substitution_is_not_a_valid_binding[branch]`: real branch substitution refuses exact bound topology and preserves resource observations. |
| CW mocked CAS failure, foreign occupancy before/after deletion (3) | `git.branch_delete_race_and_guarded_expected_old` proves real moved-ref CAS. CW `retirement_restores_occupied_ref_when_shutdown_follows_delete` proves restored exact ref despite concurrent attachment/stop, then specific occupied-ref refusal on a second call. Restart repair remains separately covered. |
| CW parent work-root symlink (1) | `execution_leaf_symlink_fails_closed_without_following_target`: `_safe_path` checks every component in one loop before planning; precise symlink refusal and preserved target. Cleanup's separate symlink-root inventory test is retained. |
| CW unchanged-generation recreation (1) | `control_cross_layer.missing_checkout_resume_preserves_unrelated_registration`: handled generation does not recreate a lost checkout or prune any registration, including an unrelated worktree. Exact-ref copy remains as the exception above. |
| CW unregistered checkout identity copy (1) | `done_unregistered_checkout_retains_all_resources`: even with a DONE observation, apply refuses unproven identity and preserves bytes, local and upstream refs. |
| CW unintegrated dry run (1); WP non-DONE review/todo/backlog/abandoned parameters (4) | WP `non_done_is_never_a_prune_candidate[accepted]` asserts the precise not-durably-DONE refusal and retained real worktree. CW `historical_cadence_excludes_non_done_and_reconsiders_done` independently proves cohort scheduling/reconsideration. Eligibility is one `ticket.state != "done"` comparison; no state-specific cleanup permission. |
| CW pending accepted integration copy (1) | `workspace_cleanup_revalidates_ownership_before_worktree_removal[accepted_integration]`: admit the dependency after earlier proofs, require exact reason and retain worktree/ref. `cleanup_dependency.integration_gate_preserves_original_decisions` separately proves the pure dependency predicate. |
| CW cohort registration-change copy (1) | WP `interrupted_apply_resumes_only_its_durable_cohort[False/True]`: real SQLite reopen after worktree/local-ref cuts cannot add newly appearing T-99; exact admitted T-1 cohort and its successful settlement retained. |
| Daemon unborn-init copy (1) | `control_bootstrap_compat.fallback_interruption_preserves_or_resumes[empty]`: real interrupted unborn control worktree resumes root commit; unchanged product snapshot. |
| Daemon transport-failure init copy (1) | `control_scheduler.control_init_does_not_treat_remote_observation_failure_as_absence`: CLI observation failure, no state directory or local control ref. Same control-init observation contract. |
| Daemon dropped-submodule restart `[None]` (1) | `[missing]` reaches the same retirement continuation and also reestablishes the missing independent dependency root. Moved/symbolic root refusals retained. |
| Hosted preparation blocked/alive copies (2) | `daemon_recovery.hosted_preparation_refusal_recovers_same_execution_without_restart`: causal blocked publication, no worker, exact unchanged execution binding, later same-execution worker entry and recovery. Current log witness is `recovery_blocker_logs_changes_and_resets_after_validation`, run separately; the historical abbreviated name is not a collected node. |
| DA renamed partial-unpack parameters (3) | `[add]` and `real_partial_nested_unpack_holds_without_reapplication`: real failed unpack, partial raw material and unchanged index, precise replay hold without a second effect. `NativeAddition` inherits the same native state classifier independent of administrative name/object. |
| DA renamed occupancy parameters (11) | Retain add ignored/symlink/foreign-admin/foreign-checkout plus rename ignored. Constructor guards run before reuse; ignored occupant is preserved with exact bytes/index/old dependency. Rename foreign-admin previously degenerated to ordinary foreign content at the destination. |
| DA nested closure uninterrupted/administrative-rename parameters (6) | `[add-True]` and `[rename-True]` resume real nested read-tree cuts, prove exact final inner material, retire real worktree/admin, expire reflogs/GC and package exact target from independent retained roots. `dependency_roots_survive_real_worktree_retirement_and_package_history` retains changed-dependency roots. Other rename-specific attachment cuts remain. |
| DA remote-only uninterrupted available and unavailable-fetch parameters (2) | `[True-available]` reaches every uninterrupted final assertion after recursive replay, exact immutable origin fetches and subsequent advancement. `[False-denied]` proves nonzero fetch refusal before checkout/admin/index effects. Both unavailable and denied use the same return-status branch; no diagnostic matcher. |
| Clean execution submodule retirement shallow parameter (1) | `execution_workspace_submodules.clean_submodule_execution_worktree_can_be_retired[vendor/dependency]`: same component walk at greater depth, real Git ordinary-remove refusal and verified single-force retirement, registration removed. Dirty/moved-submodule refusals remain. |
| Repeated invalid-workflow run copy (1) | `git_state.code_sync_completes_before_invalid_control_workflow` now already includes a second invocation, in addition to updated product HEAD, invalid-ticket diagnostic and cleared merge-pending state. |
| Inspection submodule human-render copy (1) | `clean_preview.recursive_submodule_observation_is_read_only` drives current workspace observation with pristine, dirty and filter outcomes and snapshots; inspection's existing human/machine renderer test retains `Dirty: no`. Renderer has no submodule-specific branch. |
| Legacy checkpoint with injected stop copy (1) | `reconciliation.legacy_checkpoint_publication_without_generation_refuses`: exact pending-report guard refuses before remote observation or any push. The removed stop callback was unreachable. |
| Authorization-store first-admission commit-failure parameter (1) | RBO `owner_admission_commit_failure_never_launches_or_splits[False]`: real failed `_replace` commit, reopenable absent execution/cycle/authorization, absent launch/worktree and uncertain writer state. Reservation/link/effect component parameters remain. |
| RB archive preservation copy (1) | RBO `admission_preserves_archived_branch_worktree_and_evidence`: full admission preserves exact archived bytes/mtime, branch, local evidence and remote evidence ref. |
| RB preclaim registration parameter (1) | `[ref]` has the same `prior_local` fact. The removed worktree was registered elsewhere, so lookup of the planned path did not set `prior_registration`; directory/upstream cases remain independent. |
| RBO report-generation parameters (4) | `[checkpointing-None]` proves the shared pre-stage report/independent-admission inequality; `[lifecycle-ffff…]` proves the independent lifecycle admission gate. Both re-open physical owner state and preserve control HEAD. Post-checkpoint does not reach a different guard before this inequality. |
| RH admitted-origin combinations (3) | `[nested-replay-decoy-origin-canonical]`: real recursive replay, one later worker, exact admitted canonical URLs despite a decoy origin, operator index/HEAD/material untouched. The single admitted-remote expression is shared across origin shapes and replay. |
| RH uninterrupted changed attributes (1) | `attribute_installation_real_owner_exit_reopens_exact_native_cut[unpack]` retains actual owner exit and subsequent exact installation/material/custody proof. WA `changed_attributes_expand_immutable_native_conversion_scope` covers native scope/conversion cuts. |
| RH bound-ticket unrelated/delete parameters (2) | `[edit]` and `[move]` preserve amendment and temporary-withdrawal guards; move/delete both encounter the same absent canonical path. `rework_process_loss_replays_same_admitted_handoff[receipt]` retains accepted unrelated control drift during real process-loss replay. |
| RESET named clean parameter (1), shallow/clean recursive parameters (3) | `ticket_reset.reset_named_submodule_retirement[True-named]` preserves named admin, dirty modules/config, unrelated material and fresh scheduling. `reset_recursive_submodule_safety[True-nested]` proves recursive dirty/untracked discard and exactly one fresh worker with pristine nested material. Production reset always authorizes discard; deeper dirty traversal contains the removed cases. |
| Canonical ticket directory copy (1) | `workflow_projection.nonregular_canonical_claim_is_diagnosed`: actual directory and symlink, invalid committed graph, zero runnable tickets, same `load_ticket_store` exception. |
| WA literal restore uninterrupted parameter (1) | `[True]` uses the same native literal-pathspec restore after replay, exact converted metacharacter filenames and unrelated raw/assume-unchanged survivors. |
| WA empty-tree-effect same-commit parameter (1) | `[False]` supplies distinct commits with identical trees, checks unchanged index bytes/inode. Both states return after on an empty native path set. |
| WA hand-made partial and ordinary-untracked parameters (2) | `real_native_io_failure_keeps_partial_files_and_old_index` produces the partial cut through real Git failure, then requires precise partial-effect refusal and unchanged material/index. `[ignored]` uses the same existence guard as untracked with the stronger ignored-occupant input. Hidden/raw cases remain. |

## Negative controls

All faults ran in an isolated exported source/test copy with the real retained
test and disposable Git/SQLite fixtures. Faults were enabled individually; no
installed instance or self-hosted resource was used. The four required controls
each failed their intended assertion, then all four passed together with faults
disabled. Ten additional controls likewise failed individually and passed
individually without faults. No mutation is retained in product files.

| Omitted guard/effect or unsafe classification | Surviving witness | Observed fault outcome |
| --- | --- | --- |
| **Exact expected-head retirement equality** in `ResourceBinding.require_ref` | CW `workspace_cleanup_restart_rejects_changed_ref_after_interruption` | Exact custody-effect refusal changed to publication refusal; specific reason assertion failed. Independent publication safety still blocked this mutant, not credited as retirement-equality proof. |
| **Accepted-but-not-DONE eligibility check** in `_observe_cleanup_candidate` | WP `non_done_is_never_a_prune_candidate[accepted]` | Not-durably-DONE reason lost to unpublished-checkpoint refusal; exact refusal assertion failed. Later publication guard remains independent. |
| **`.process` discovery**, leaving `.clean` discovery | RB `read_only_proof_does_not_run_configured_clean_filters` | Clean observation passed; process-only observation became conflict rather than the required preflight unproven result. |
| **Intermediate dependency cut returned as `after`** | DA `changed_dependency_observes_and_resumes_native_cuts[outer-index]` | Old nested HEAD survived instead of exact target; assertion failed after resume. |
| CAS expected-old argument | `git.branch_delete_race_and_guarded_expected_old` | Real moved branch was deleted with exit 0 rather than refused. |
| Post-delete occupancy observation/restoration | CW `retirement_restores_occupied_ref_when_shutdown_follows_delete` | Shutdown escaped instead of occupied-ref restoration/refusal. |
| Accept first remote record while ignoring the rest | `git.remote_ref_rejects_invalid_or_wrong_identity[output3]` | Did not raise `GitObservationError`. |
| Accept whitespace fields instead of tab framing | Same family, retained space-separated literal | Did not raise `GitObservationError`. |
| Skip remote OID validation | Same family, retained nonhex-OID literal | Did not raise `GitObservationError`. |
| Conflicting lineage pin equality | `control_recovery.control_lineage_effects_follow_proven_evidence[cccc…-False-reject-conflict]` | Did not raise `ValueError`; reset incorrectly became reachable. |
| `_safe_path` component symlink check | CW `execution_leaf_symlink_fails_closed_without_following_target` | Did not raise `ExecutionWorkspaceError`. |
| Treat unknown/partial raw material as `before` | WA `real_native_io_failure_keeps_partial_files_and_old_index` | A second unpack was attempted; precise partial-effect refusal was lost to Git's later untracked-file refusal. |
| Literal restore option | WA `attribute_restore_uses_literal_pathspecs[True]` | Native application could not prove exact C material. |
| Commit native admission before the faultable atomic commit boundary | RBO `owner_admission_commit_failure_never_launches_or_splits[False]` | Execution admission remained readable when rollback must leave it absent. |

The fault recipes are local omissions: delete the named equality/option/check,
return `after` instead of `dependency`, or commit immediately before `_commit`
inside `_replace`. The remote-record control truncates to the first record;
the partial control returns `before` at `NativeApplication.state`'s final hold.
Run the named selectors with `python3 -m pytest -q`; restore the disposable source
and repeat to verify good outcomes. These controls are evidence about the named
guards, not a claim that every possible mutation of their mechanisms was tested.

## Collection and focused execution

Collection was performed with `./dev test --collect-only -q` and independently
compared between an exported admitted baseline and the final editable source.
Set subtraction is exactly the 106 IDs below; the reverse subtraction is empty.
No skip, xfail, collection hook, deselection or policy change was introduced.

The serial focused closure (all affected surviving families plus witnesses below)
passed **170 cases in 282.25 s**, no skips. The same closure before deletion passed
**276 cases in 503.34 s**, no skips. Separate current log proof passed **1 case in
1.82 s**. All commands used `python3 -m pytest -q -rs --durations=12` with explicit
collected node arguments; JUnit output supplied per-case recorded durations.
The measured focused delta is **221.09 s**, while the removed cases' baseline
JUnit setup/call/teardown contribution sums to **225.138 s**. Shared fixture work
and host load mean these quantities need not agree. The historical projected
562 s used coverage instrumentation on a different loaded run; it is not a
measured saving here. These runs used no coverage flags, a disposable baseline
export versus the worktree, and fresh pytest processes on the same host/interpreter.

Existing unrestricted baseline CI evidence is
[CI run 53159730081](https://github.com/ranmasao/devlegate/actions/runs/53159730081)
at public source commit `995983a07b04ef56dcac042ee7f14410cb1f2201`:
`check` (tests with coverage and Ruff), delegation admission and native containment
proof all succeeded. This is baseline evidence, not acceptance of these edits.
The unrestricted suite was not rerun locally.

### Rework: adjacent retained daemon recovery test

Hosted validation found three trailing statements from the deleted preparation
error test still attached to
`test_actual_unrelated_execution_branch_keeps_hosted_service_available`. Those
statements referenced the deleted scenario's `capsys` and `calls`. They were
removed; the survivor's real Git branch-creation CAS refusal, preserved branch,
hosted availability and thread-termination assertions are unchanged.

The complete cumulative deletion patch was inspected, including deletion edges,
decorators, fixture arguments and neighboring assertions. An AST comparison of
every surviving top-level definition in changed Python test files against the
admitted baseline additionally confirmed that surviving daemon recovery functions
are structurally unchanged. Other changed survivors contain only the documented
parameter narrowing, obsolete setup removal and three oracle corrections above;
no further mechanically orphaned code was found.

Fresh actual collection of an exported admitted baseline and the editable source
again yielded **4,037 -> 3,931** cases. Set subtraction matched all **106** removed
IDs below exactly, with **zero additions**. The sole exact-ref exception, prior
negative-control evidence and native cohort remain applicable.

The affected module was run in full with
`./dev test -q -rs --durations=12 tests/test_daemon_recovery.py`: **15 passed in
79.11 s**, no skips. This explicitly includes unrelated-branch refusal,
same-execution preparation recovery and blocker-log changes/reset. It supplements
the original focused selection, which missed the adjacent unrelated-branch test;
the earlier 170-case timing is not evidence that the whole affected module passed.

The documented 170-case focused closure was also rerun after the correction:
**170 passed in 266.83 s**, no skips, using the exact argv-safe invocation below
with `--durations=12`. This is a validation rerun, not a new before/after savings
measurement. `./dev lint` passed across `src`, `tests` and `tools`. Change Explorer's
cumulative check was unavailable; the fallback is
`git diff --check 995983a07b04ef56dcac042ee7f14410cb1f2201` plus
`git ls-files --others --exclude-standard`, covering the full retained patch and
final edits against the admitted baseline, with no eligible untracked files.

### Reproduce the surviving focused closure

The fenced selection block contains family selectors; all remaining parameters
are included. The separate log witness is intentionally shown in its own command
to preserve the measured 170-case timing cohort.

```sh
./dev test -q -rs tests/test_daemon_recovery.py::test_recovery_blocker_logs_changes_and_resets_after_validation
./dev lint
```

For an exact argv-safe focused invocation (parameters can contain spaces), use:

```python
from pathlib import Path
import subprocess
import sys

record = Path("docs/test-audit-p1-c1.md").read_text()
selectors = record.split("\n<!-- focused-selection -->\n", 1)[1].split("```", 2)[1]
selectors = selectors.removeprefix("text\n").strip().splitlines()
subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "--durations=12",
                *selectors], check=True)
```

<!-- focused-selection -->
```text
tests/test_clean_preview.py::test_recursive_submodule_observation_is_read_only
tests/test_cleanup_dependency.py::test_integration_gate_preserves_original_decisions
tests/test_control_bootstrap_compat.py::test_fallback_interruption_preserves_or_resumes
tests/test_control_bootstrap_compat.py::test_real_bootstrap_lifecycle
tests/test_control_cross_layer.py::test_accepted_ticket_is_fast_forward_integrated_and_completed
tests/test_control_cross_layer.py::test_missing_checkout_resume_preserves_unrelated_registration
tests/test_control_cross_layer.py::test_product_workflow_copy_fails_closed
tests/test_control_git_workflow.py::test_sync_control_does_not_merge_an_already_current_checkout
tests/test_control_git_workflow.py::test_sync_control_trace_fetches_then_fast_forwards_once
tests/test_control_git_workflow.py::test_sync_effect_boundary_rejects_unexpected_mutation
tests/test_control_recovery.py::test_control_lineage_effects_follow_proven_evidence
tests/test_control_scheduler.py::test_control_init_does_not_treat_remote_observation_failure_as_absence
tests/test_control_scheduler.py::test_control_init_rejects_wrong_or_unregistered_existing_path
tests/test_control_workspace.py::test_cleanup_ref_only_screening_real_git_trace
tests/test_control_workspace.py::test_done_published_changed_worktree_retires_without_historical_report
tests/test_control_workspace.py::test_done_unregistered_checkout_retains_all_resources
tests/test_control_workspace.py::test_execution_leaf_symlink_fails_closed_without_following_target
tests/test_control_workspace.py::test_historical_cadence_excludes_non_done_and_reconsiders_done
tests/test_control_workspace.py::test_missing_current_checkout_is_not_recreated_or_globally_pruned
tests/test_control_workspace.py::test_retirement_restart_restores_occupied_ref_after_delete_crash
tests/test_control_workspace.py::test_retirement_restores_occupied_ref_when_shutdown_follows_delete
tests/test_control_workspace.py::test_workspace_cleanup_restart_converges_after_each_retirement_boundary
tests/test_control_workspace.py::test_workspace_cleanup_restart_rejects_changed_ref_after_interruption
tests/test_control_workspace.py::test_workspace_cleanup_revalidates_ownership_before_worktree_removal
tests/test_daemon_cross_layer.py::test_merge_pending_control_merge_is_not_retried_then_fresh_syncs
tests/test_daemon_lifecycle.py::test_restart_recovers_dropped_submodule_worktree_without_lifecycle
tests/test_daemon_recovery.py::test_hosted_preparation_refusal_recovers_same_execution_without_restart
tests/test_dependency_application.py::test_added_dependency_real_partial_unpack_preserves_index_and_files
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target
tests/test_dependency_application.py::test_added_or_renamed_dependency_replays_exact_native_result
tests/test_dependency_application.py::test_attribute_conversion_composes_with_dependency_cuts
tests/test_dependency_application.py::test_changed_dependency_observes_and_resumes_native_cuts
tests/test_dependency_application.py::test_dependency_roots_survive_real_worktree_retirement_and_package_history
tests/test_dependency_application.py::test_real_partial_nested_unpack_holds_without_reapplication
tests/test_dependency_application.py::test_remote_only_recursive_addition_and_later_advancement
tests/test_execution_workspace_submodules.py::test_clean_submodule_execution_worktree_can_be_retired
tests/test_git.py::test_branch_delete_race_and_guarded_expected_old
tests/test_git.py::test_exact_ref_and_object_absence_ignore_diagnostic_language
tests/test_git.py::test_nonsemantic_statuses_fail_closed_for_ref_and_object
tests/test_git.py::test_path_absence_uses_empty_ls_tree_output_not_diagnostic
tests/test_git.py::test_ref_exists_uses_show_ref_status_not_localized_diagnostics
tests/test_git.py::test_remote_ref_rejects_invalid_or_wrong_identity
tests/test_git.py::test_resolve_commit_never_inferrs_absence_from_revision_diagnostic
tests/test_git.py::test_resolve_ref_commit_accepts_only_freshly_proven_absence_after_race
tests/test_git_state.py::test_code_sync_completes_before_invalid_control_workflow
tests/test_reconciliation.py::test_legacy_checkpoint_publication_without_generation_refuses
tests/test_resource_authorization_store.py::test_commit_failure_rolls_back_exact_facts
tests/test_resource_binding.py::test_fresh_restart_and_read_only_proof
tests/test_resource_binding.py::test_preclaim_foreign_resource_is_never_adopted
tests/test_resource_binding.py::test_read_only_proof_does_not_run_configured_clean_filters
tests/test_resource_binding.py::test_real_topology_substitution_is_not_a_valid_binding
tests/test_resource_binding_owner.py::test_admission_preserves_archived_branch_worktree_and_evidence
tests/test_resource_binding_owner.py::test_owner_admission_commit_failure_never_launches_or_splits
tests/test_resource_binding_owner.py::test_recovery_refuses_missing_or_altered_report_generation
tests/test_rework_handoff.py::test_advanced_install_uses_admitted_remote_for_relative_dependencies
tests/test_rework_handoff.py::test_attribute_installation_real_owner_exit_reopens_exact_native_cut
tests/test_rework_handoff.py::test_bound_ticket_continuity_across_control_history
tests/test_rework_handoff.py::test_rework_process_loss_replays_same_admitted_handoff
tests/test_ticket_reset.py::test_reset_named_submodule_retirement
tests/test_ticket_reset.py::test_reset_recursive_submodule_safety
tests/test_tickets.py::test_filename_duplicate_missing_dependency_and_cycle_fail
tests/test_tickets.py::test_required_and_shaped_metadata_is_strict
tests/test_workflow_consumers.py::test_changed_commit_cannot_reuse_valid_graph
tests/test_workflow_projection.py::test_invalid_graph_never_schedules
tests/test_workflow_projection.py::test_nonregular_canonical_claim_is_diagnosed
tests/test_workspace_application.py::test_attribute_restore_uses_literal_pathspecs
tests/test_workspace_application.py::test_changed_attributes_expand_immutable_native_conversion_scope
tests/test_workspace_application.py::test_filter_gate_precedes_native_conversion
tests/test_workspace_application.py::test_no_tree_effect_does_not_rewrite_index_or_files
tests/test_workspace_application.py::test_real_native_io_failure_keeps_partial_files_and_old_index
tests/test_workspace_application.py::test_unknown_material_is_held_without_effect
tests/test_workspace_prune.py::test_apply_retains_audit_and_replays_durable_result_after_restart
tests/test_workspace_prune.py::test_interrupted_apply_resumes_only_its_durable_cohort
tests/test_workspace_prune.py::test_non_done_is_never_a_prune_candidate
```

### Removed collected IDs

Escapes below are pytest's displayed node-ID bytes, not decoded control characters.

```text
tests/test_cli_cross_layer.py::test_missing_dependency_is_blocked
tests/test_cli_cross_layer.py::test_product_workflow_copy_fails_closed
tests/test_cli_cross_layer.py::test_ticket_validation_and_dependency_blockers
tests/test_cli_parser.py::test_control_init_rejects_wrong_branch
tests/test_control_git_workflow.py::test_bootstrap_control_preserves_publish_and_refresh_order
tests/test_control_git_workflow.py::test_sync_control_does_not_retry_an_interrupted_merge
tests/test_control_recovery.py::test_control_lineage_initial_evidence_failure_never_creates_or_resets
tests/test_control_recovery.py::test_control_lineage_replay_never_overwrites_evidence[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa]
tests/test_control_recovery.py::test_control_lineage_replay_never_overwrites_evidence[cccccccccccccccccccccccccccccccccccccccc]
tests/test_control_scheduler.py::test_control_init_ignores_localized_rev_parse_for_absent_exact_ref
tests/test_control_workspace.py::test_cleanup_ref_only_screening_real_git_trace[0]
tests/test_control_workspace.py::test_done_clean_worktree_retires_without_historical_execution_report
tests/test_control_workspace.py::test_existing_branch_and_worktree_are_rediscovered_after_finalization_boundary
tests/test_control_workspace.py::test_expected_execution_worktree_on_wrong_branch_fails_closed
tests/test_control_workspace.py::test_local_execution_ref_cas_failure_retains_ref
tests/test_control_workspace.py::test_local_execution_ref_foreign_worktree_added_during_delete_is_preserved
tests/test_control_workspace.py::test_local_execution_ref_refuses_foreign_worktree_occupancy
tests/test_control_workspace.py::test_managed_execution_work_root_symlink_fails_closed
tests/test_control_workspace.py::test_proven_execution_resource_retirement_removes_local_refs
tests/test_control_workspace.py::test_unchanged_generation_does_not_recreate_missing_execution_worktree
tests/test_control_workspace.py::test_unregistered_checkout_keeps_exact_ref_identity_for_independent_cleanup
tests/test_control_workspace.py::test_workspace_cleanup_does_not_require_remote_provenance_history
tests/test_control_workspace.py::test_workspace_cleanup_dry_run_retains_unintegrated_execution
tests/test_control_workspace.py::test_workspace_cleanup_retains_published_pending_candidate_integration
tests/test_control_workspace.py::test_workspace_cleanup_targets_do_not_expand_after_registration_changes
tests/test_daemon_cross_layer.py::test_control_init_resumes_registered_unborn_control_worktree
tests/test_daemon_cross_layer.py::test_control_init_transport_failure_is_observation_error_without_mutation
tests/test_daemon_cross_layer.py::test_control_sync_trace_covers_runtime_observations[False]
tests/test_daemon_cross_layer.py::test_control_sync_trace_covers_runtime_observations[True]
tests/test_daemon_lifecycle.py::test_restart_recovers_dropped_submodule_worktree_without_lifecycle[None]
tests/test_daemon_recovery.py::test_workspace_preparation_conflict_keeps_hosted_service_blocked_and_alive
tests/test_daemon_recovery.py::test_workspace_preparation_error_keeps_hosted_service_blocked_and_alive
tests/test_dependency_application.py::test_added_dependency_real_partial_unpack_preserves_index_and_files[rename-admin]
tests/test_dependency_application.py::test_added_dependency_real_partial_unpack_preserves_index_and_files[rename-changed]
tests/test_dependency_application.py::test_added_dependency_real_partial_unpack_preserves_index_and_files[rename]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-admin-foreign-admin]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-admin-foreign-checkout]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-admin-ignored]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-admin-symlink]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-changed-foreign-admin]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-changed-foreign-checkout]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-changed-ignored]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-changed-symlink]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-foreign-admin]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-foreign-checkout]
tests/test_dependency_application.py::test_added_dependency_refuses_unknown_occupancy_without_effects[rename-symlink]
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target[add-False]
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target[rename-False]
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target[rename-admin-False]
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target[rename-admin-True]
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target[rename-changed-False]
tests/test_dependency_application.py::test_added_nested_closure_survives_retirement_and_packages_exact_target[rename-changed-True]
tests/test_dependency_application.py::test_remote_only_recursive_addition_and_later_advancement[False-available]
tests/test_dependency_application.py::test_remote_only_recursive_addition_and_later_advancement[False-unavailable]
tests/test_execution_workspace_submodules.py::test_clean_submodule_execution_worktree_can_be_retired[dependency]
tests/test_git.py::test_exact_ref_and_object_absence_ignore_diagnostic_language[\u0413\u0440\u0435\u0448\u043a\u0430]
tests/test_git.py::test_exact_ref_and_object_absence_ignore_diagnostic_language[missing]
tests/test_git.py::test_git_porcelain_locale_smoke[C.UTF-8]
tests/test_git.py::test_git_porcelain_locale_smoke[C]
tests/test_git.py::test_nonsemantic_statuses_fail_closed_for_ref_and_object[\u0413\u0440\u0435\u0448\u043a\u0430]
tests/test_git.py::test_nonsemantic_statuses_fail_closed_for_ref_and_object[opaque]
tests/test_git.py::test_path_absence_uses_empty_ls_tree_output_not_diagnostic[\u0413\u0440\u0435\u0448\u043a\u0430]
tests/test_git.py::test_path_absence_uses_empty_ls_tree_output_not_diagnostic[does not exist]
tests/test_git.py::test_remote_ref_rejects_invalid_or_wrong_identity[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\trefs/heads/main\n\n]
tests/test_git.py::test_remote_ref_rejects_invalid_or_wrong_identity[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\trefs/heads/main\textra\n]
tests/test_git.py::test_remote_ref_rejects_invalid_or_wrong_identity[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\trefs/heads/main^{}\n]
tests/test_git.py::test_remote_ref_rejects_invalid_or_wrong_identity[ref: refs/heads/main\trefs/heads/main\n]
tests/test_git.py::test_resolve_commit_never_inferrs_absence_from_revision_diagnostic[\u0413\u0440\u0435\u0448\u043a\u0430]
tests/test_git.py::test_resolve_commit_never_inferrs_absence_from_revision_diagnostic[opaque]
tests/test_git.py::test_resolve_ref_commit_accepts_only_freshly_proven_absence_after_race[\u0413\u0440\u0435\u0448\u043a\u0430]
tests/test_git.py::test_resolve_ref_commit_accepts_only_freshly_proven_absence_after_race[fatal: bad object]
tests/test_git_state.py::test_invalid_workflow_repeated_run_has_no_stale_merge_recovery
tests/test_inspection.py::test_workspace_human_submodule_observation[submodule]
tests/test_reconciliation.py::test_admitted_checkpoint_stop_refuses_legacy_without_generation
tests/test_resource_authorization_store.py::test_commit_failure_rolls_back_exact_facts[admission]
tests/test_resource_binding.py::test_archived_worktree_reports_and_evidence_refs_are_untouched
tests/test_resource_binding.py::test_preclaim_foreign_resource_is_never_adopted[registration]
tests/test_resource_binding_owner.py::test_recovery_refuses_missing_or_altered_report_generation[checkpointing-ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff]
tests/test_resource_binding_owner.py::test_recovery_refuses_missing_or_altered_report_generation[lifecycle-None]
tests/test_resource_binding_owner.py::test_recovery_refuses_missing_or_altered_report_generation[post-checkpoint-None]
tests/test_resource_binding_owner.py::test_recovery_refuses_missing_or_altered_report_generation[post-checkpoint-ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff]
tests/test_rework_handoff.py::test_advanced_install_uses_admitted_remote_for_relative_dependencies[nested-replay-absent-origin-canonical]
tests/test_rework_handoff.py::test_advanced_install_uses_admitted_remote_for_relative_dependencies[uninterrupted-absent-origin-canonical]
tests/test_rework_handoff.py::test_advanced_install_uses_admitted_remote_for_relative_dependencies[uninterrupted-decoy-origin-canonical]
tests/test_rework_handoff.py::test_advanced_rework_changed_attributes_preserves_cycle_material
tests/test_rework_handoff.py::test_bound_ticket_continuity_across_control_history[delete]
tests/test_rework_handoff.py::test_bound_ticket_continuity_across_control_history[unrelated]
tests/test_ticket_reset.py::test_reset_named_submodule_retirement[False-named]
tests/test_ticket_reset.py::test_reset_recursive_submodule_safety[False-nested]
tests/test_ticket_reset.py::test_reset_recursive_submodule_safety[False-submodule]
tests/test_ticket_reset.py::test_reset_recursive_submodule_safety[True-submodule]
tests/test_tickets.py::test_canonical_directory_entry_fails_closed
tests/test_workflow_consumers.py::test_changed_commit_cannot_reuse_valid_graph[cycle-dependency cycle]
tests/test_workflow_consumers.py::test_changed_commit_cannot_reuse_valid_graph[malformed-invalid ticket]
tests/test_workflow_consumers.py::test_changed_commit_cannot_reuse_valid_graph[missing-missing dependency]
tests/test_workflow_projection.py::test_invalid_graph_never_schedules[entries1-missing dependency: A depends on ABSENT]
tests/test_workflow_projection.py::test_invalid_graph_never_schedules[entries2-dependency cycle: A -> B -> A]
tests/test_workflow_projection.py::test_invalid_graph_never_schedules[entries3-metadata "type" must be]
tests/test_workspace_application.py::test_attribute_restore_uses_literal_pathspecs[False]
tests/test_workspace_application.py::test_no_tree_effect_does_not_rewrite_index_or_files[True]
tests/test_workspace_application.py::test_unknown_material_is_held_without_effect[partial]
tests/test_workspace_application.py::test_unknown_material_is_held_without_effect[untracked]
tests/test_workspace_prune.py::test_non_done_is_never_a_prune_candidate[abandoned]
tests/test_workspace_prune.py::test_non_done_is_never_a_prune_candidate[backlog]
tests/test_workspace_prune.py::test_non_done_is_never_a_prune_candidate[review]
tests/test_workspace_prune.py::test_non_done_is_never_a_prune_candidate[todo]
```
