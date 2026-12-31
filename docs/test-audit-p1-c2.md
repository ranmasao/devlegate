# P1-C2 bounded test-deletion audit

Historical implementation evidence for the 0.5.8 first-wave slice. This is a
case/proof ledger, not a new suite policy or a runtime contract. Production,
coverage configuration, skips and CI policy were not changed.

## Collection and accounting

`./dev test --collect-only -q` collected **4,056 before / 3,962 after**.
Comparing complete node-ID sets found **94 removed, zero added**. All 94 are
listed below; no unaffected node changed identity. Single-valued parameters keep
their existing suffixes deliberately. Explicit IDs preserve `changes2` through
`changes5` after removing the first two runtime-store rows.

| Affected file in `tests/` | Before | After |
| --- | ---: | ---: |
| `test_aggregate_formation.py` | 24 | 21 |
| `test_candidate_owner.py` | 56 | 47 |
| `test_checkpoint_candidate.py` | 70 | 56 |
| `test_cli_cross_layer.py` | 43 | 42 |
| `test_control_cross_layer.py` | 43 | 41 |
| `test_control_recovery.py` | 140 | 135 |
| `test_control_scheduler.py` | 43 | 41 |
| `test_control_workspace.py` | 122 | 112 |
| `test_exact_product_delivery.py` | 43 | 39 |
| `test_inspection.py` | 137 | 133 |
| `test_pin_identity.py` | 25 | 21 |
| `test_reconciliation.py` | 30 | 24 |
| `test_review_provenance.py` | 26 | 22 |
| `test_rework_handoff.py` | 166 | 142 |
| `test_runtime_store.py` | 66 | 64 |
| **Affected total** | **1,034** | **940** |

Six of the historical 100 candidates were already absent before this slice:
`tests/test_rework_handoff.py::test_reviewed_route_effect_measurement` suffixes
`[same-base-resolved]`, `[same-base-attributes]`, `[same-base-dependency]`,
`[same-base-removed-dependency]`, `[same-base-added-dependency]`, and
`[same-base-renamed-dependency]`. The five impossible material-installation
combinations and the same-base resolution repeat receive no second deletion
credit. Both `[same-base-net-zero]` and `[advanced-base-net-zero]` remain.
All other listed candidates were present and removed; there are no uncertain
retained candidate rows.

## Exact removed selectors and surviving proof

In each section the filename is the exact `tests/` path. Each listed test name
is prefixed with that path and `::test_`; each bracket is a literal collected
suffix, not a wildcard. “Unparametrized” means the single node without brackets.
Witness names have the same `test_` prefix; cross-file locations are explicit.
Every remaining case in a cited family is retained.

### `tests/test_aggregate_formation.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `installation_forms_exact_aggregate[True]` | `[False]` proves installation START is not review reuse: H has exactly A as parent, START stays rooted through ref positioning and the installation root is released. The advanced interrupted family writes `third.txt` and proves the real extra-change route. |
| `interrupted_aggregate_never_reinvokes_hooks[False-commit-before]`, `[True-commit-before]` | Remaining commit-refusal rows leave the same native HEAD=A, exact index and `commit-admitted` durable formation. Reopen refuses, no execution source appears, hooks are not reinvoked and explicit RESET disposes. The pre-native-call cut had no distinct post-cut authority. |

### `tests/test_candidate_owner.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `owner_refuses_unattributable_candidate_before_intent[foreign]` | Remaining `[same-H]` and `[UNKNOWN]` prove owner refusal before native source/report publication. Component `test_checkpoint_candidate.py::test_preintent_occupancy_is_never_adopted[True]` exercises the non-null occupancy guard; UNKNOWN preserves pending intent independently. The pre-intent guard never compares the occupant's SHA. |
| `owner_reset_retains_shared_source_until_independent_done[settle-absence]` | `[None]` retains the real shared RESET/DONE route. `cohort_finishes_local_release_without_reprobing_settled_candidate` reopens a new owner after durable absence, forbids remote reprobe, and proves local custody release. Component conditional-retirement `[after-absence]` independently proves the settled state. |
| `product_source_rechecks_admitted_configuration_before_review_push[push-endpoint]` | `[fetch-endpoint]` proves the owner recheck before control publication. Component `test_checkpoint_candidate.py::test_remote_endpoint_change_refuses_before_intent` changes pushurl and proves the other operand of the same endpoint comparison. `[product-ref]` stays independent. |
| `review_publication_refuses_invalid_locator_before_control_effect[missing-locator-False-False]`, `[missing-locator-False-True]`, `[missing-locator-True-False]`, `[mismatched-locator-False-True]`, `[mismatched-locator-True-False]`, `[mismatched-locator-True-True]` | Keep `[missing-locator-True-True]` and `[mismatched-locator-False-False]`. Source-kind resolution precedes the same report endpoint/ref inequality. These witnesses prove exact refusal, unchanged canonical control ref and no published report; restart does not select another locator guard. |

`owner_missing_candidate_holds_new_effect_but_not_product_noop[False]` is
explicitly retained: removing `require_available`'s exact remote observation
makes it fail, while the independent canonical-noop path has different semantics.

### `tests/test_checkpoint_candidate.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `done_releases_intermediate_candidate_after_exact_cycle_completion[product]` | `[changed-candidate]` proves cycle completion eligibility, refusal before delivery, independent inspection veto before retirement authorization, then exact deletion while retaining the final source. Exact product delivery's equal/zero-forward rows independently prove product-source delivery. Eligibility joins consumer cycles, not final-source kind. |
| `done_retains_candidate_for_a_reused_open_cycle` (unparametrized) | `candidate_release_with_mixed_delivered_and_discarded_consumer_cycles[True]` first completes delivery, admits a new open consumer and proves the candidate and authorization unchanged. The mixed test additionally checks SQLite delivery/discard rows and subsequent exact release. |
| `independent_source_consumer_refuses_retirement_before_authorization` (unparametrized) | The retained changed-candidate DONE row's `inspection_needs_source` veto asserts the entire candidate unchanged before successful release. It detects omission of the pre-authorization callback even though a later callback still refuses deletion. |
| `pending_creation_retirement_observes_without_creating[authorize-retirement-abandonment-False]`, `[authorize-retirement-abandonment-True]`, `[settle-absence-reset-False]`, `[settle-absence-reset-True]`, `[settle-absence-abandonment-False]`, `[settle-absence-abandonment-True]` | Keep `[authorize-retirement-reset-False]` and `[authorize-retirement-reset-True]`: both absent unexecuted intent and lost real creation are resolved without another create. Kind is stored/compared exactly but does not choose the algorithm. Settled absence uses the same branch independently covered by conditional retirement `[after-absence]`. Owner abandonment remains covered across terminal publication, retained/manual policy and replay. |
| `pending_creation_retirement_preserves_unresolved_intent[unknown]` | `[foreign]` retains unconfirmed foreign-ref refusal before authorization and unchanged source/intent/no push. `foreign_or_unknown_after_retirement_intent_holds_without_delete` proves unavailable observation with unchanged authorization; `unknown_does_not_record_absence_or_lose_pending_intent` proves the same observation exception before and after create intent. UNKNOWN exits before candidate-state-dependent logic. |
| `preintent_occupancy_is_never_adopted[False]` | `[True]` proves refusal even for exact H, with no candidate/source/push. The branch is `observed is not None`; no value comparison. Foreign **pending** intent is a separate retained owner witness. |
| `product_reachable_source_records_actual_tip_without_push[base]`, `[head]` | `[forward]` proves actual remote tip attribution without candidate creation or push. Equality short-circuits the same A/H/tip ancestry pairs. Owner zero formation and exact delivery `[equal]`/`[zero-forward]` retain equality delivery proof. |
| `unavailable_validation_policy_does_not_infer_success_from_sha[product]` | Obsolete manufactured policy: production `_publish_checkpoint_report` passes `require_validation=lambda: None` to `product_source`, recording availability rather than validation success. `[reuse]` remains because that production route supplies a real independent validation callback. No reachable guarantee is removed. |

### `tests/test_cli_cross_layer.py`

| Removed test | Current proof and equivalence |
| --- | --- |
| `accepted_integration_blocks_dependent_worker_after_product_publication` (unparametrized) | Its attempt count was sampled only after service death, not during the pending integration interval. `test_workflow_consumers.py::test_scheduler_status_and_inspection_share_committed_transitions` proves dependency eligibility only at DONE; `test_exact_product_delivery.py::test_native_delivery_real_effect_cuts_converge[done-reply]` proves exact interrupted delivery. The retained live integration-window test directly observes pending acceptance with no dependent launch. The production subprocess restart witness `[integration_product_after_effect]` in `test_cli_topology.py` was also run. No CLI/owner/process lifetime oracle is replaced by a callback. |

### `tests/test_control_cross_layer.py`

| Removed test | Current proof and equivalence |
| --- | --- |
| `unclassified_review_edit_after_admission_fails_closed` (unparametrized) | `test_rework_handoff.py::test_running_amendment_publishes_and_reviews_current_spec[stale]` makes the same separate review-edit and acceptance commits, refuses and additionally forbids worker launch and DONE. |
| `zero_delta_remote_only_descendant_is_safely_retried` (unparametrized) | `test_control_recovery.py::test_zero_delta_checkpoint_recovery_observes_drift_after_restart` has the same remote-only advance plus a lost checkpoint/reopen boundary and fresh retry base proof. |

### `tests/test_control_recovery.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `checkpoint_recovery_preserves_source_before_reconciliation[process_loss]` | `[None]` retains source checkpoint, original base, actual remote drift, no publication and resumed real revision-channel observations. `process_loss` does not select the operator-abort retry distinction. `[operator_abort]` remains. |
| `engine_reconciliation_and_update_base_resumes[ref]` | `test_rework_handoff.py::test_published_active_transfer_replay[cas-reset]` uses the real ActiveTransfer origin, cuts after the ref CAS and disposes with RESET. Other native application cuts stay in this family. |
| `owner_refuses_unproven_same_base_checkpoint[divergent remote]` | `[unreceipted checkpoint during replay]` leaves the same unauthorized occupied execution-work ref and checks unchanged reconciliation, no worker/report and preserved actual ref. The guard checks occupancy, not its SHA. |
| `reconciliation_fails_closed_on_bad_evidence[False-unreadable]`, `[True-conflict]` | `[False-conflict]` and `[True-unreadable]` retain both inconsistent and unavailable native evidence plus normal/reopened owner entry. Both paths call the same evidence pinning routine and refuse before reconciliation publication. |

### `tests/test_control_scheduler.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `exact_integration_replays_interrupted_product_push[before]`, `[after]` | Exact-delivery native cuts `[intent]` and `[product-reply]` cover the same retained delivery states and count one product push, one DONE commit/push, canonical Git result, SQLite completion and report preservation. `[after-forward]` stays for the intervening independent descendant. |

### `tests/test_control_workspace.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `bound_publication_lease_rejects_intervening_remote_generation[True]`, `[False]` | `test_checkpoint_candidate.py::test_concurrent_create_is_rejected_by_real_absence_lease` races a real push, proves nonzero lease refusal, unchanged foreign remote and unconfirmed native intent. The owner occupancy family retains entry-point refusal. Every execution gets its own candidate ref regardless of predecessor. |
| `bound_publication_no_op_checkpoint_uses_formation` (unparametrized) | `test_candidate_owner.py::test_owner_commits_exact_reviewable_source[True]` follows a full iteration, proves exact formation/source/committed locator and no candidate refs. The existing witness was extended with the no-op's exact start/after/base, null native return and candidate-namespace absence assertions; its nearest witness previously did not explicitly inventory that namespace. No replacement case was added. |
| `bound_publication_pending_settles_exact_effect_once[False]`, `[True]` | Owner restart family plus component real-create cuts prove observe-first completion after intent/lost remote/local acknowledgement. Independent request and receive-pack evidence distinguishes a successful no-op push from no push; second-owner publication proves actual recovery work. |
| `bound_publication_real_git_trace` (unparametrized) | Trace equality mirrored implementation. Component absent-create asserts exact one absence-leased push, exact remote H and no local workspace effect; owner exact-source tests prove committed independent-reader locators. |
| `bound_publication_rejects_wrong_remote_identity` (unparametrized) | `test_git.py::test_remote_ref_rejects_invalid_or_wrong_identity` owns adapter validation; owner UNKNOWN refuses before candidate/source/report effects. |
| `historical_marker_does_not_enable_feedback_free_rework` (unparametrized) | No source reader of the historical marker/protocol strings remains. `missing_review_artifact_fails_closed[False]` proves the live missing-feedback contract, no second worker and idle hold. |
| `product_checkout_mutation_stops_lifecycle_before_checkpoint` (unparametrized) | Recovery's `dirty_product_after_worker_is_reconciliation_pending_without_mutation` retains the same unsafe-local classification with stronger original files/index/ref preservation checks. |
| `unattributed_or_mismatched_review_blocks_before_worker_launch[headerless-malformed attribution header]` | `[malformed-malformed attribution header]` exercises the same absent parse result and owner refusal before another worker; mismatched attribution remains independent. |

The separately retained `bound_candidate_pending_foreign_ref_preserves_intent`
is essential: a pending foreign ref is not pre-intent occupancy. Its exact error,
unchanged native candidate, no Git mutation and no report assertions detect
omission of the foreign-pending guard.

### `tests/test_exact_product_delivery.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `actual_product_sync_fetch_must_extend_settlement[divergent]` | `[rewind]` proves the same non-forward fetched-history refusal after settlement, with WIP/report/control preservation. `[unknown]` and `[forward]` remain distinct. |
| `exact_product_positions[aggregate]`, `[zero]` | `[base]` proves the exact leased H update; `[equal]` proves no product push when H is present; `[zero-forward]` retains product-only zero-delta delivery. Aggregate formation independently proves the direct A parent. Delivery does not branch on H's formation shape. |
| `native_settled_product_rewind_refuses_republication[False]` | `product_contradiction_after_done_cut_only_acknowledges_canonical_effect` retains the same settled-tip rewind at the local-DONE cut, with acknowledgement distinct from republication. `[True]` retains zero-forward rewind. |

### `tests/test_inspection.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `independent_execution_rework_prompt_exact_prior_review[True-prior-report]`, `[True-prior-publication]`, `[True-prior-review]`, `[True-generation-admission]` | Keep all four `[False-…]` fault rows plus `[False-None]` and `[True-None]`. Actual bounded Git failures make prior report/publication/review/admission unavailable before prompt header rendering, through real Unix IPC. Durable Git/SQLite snapshots remain unchanged. Both successful header formats remain proved; fault detection is header-independent. |

### `tests/test_pin_identity.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `observe_first_reopen_never_repeats_a_proved_effect[before-commit-False]`, `[before-commit-True]` | The failed settlement transaction rolls back to intent plus actual ref, the same state as retained returned-effect rows. Those count replay mutations and require native local/remote settlement. `intent_rollback_and_lost_intent_ack` independently covers SQL rollback and lost intent acknowledgement. |
| `preintent_occupant_is_never_adopted[symbolic]`, `[moved]` | `[same]` and `[dangling]` prove no native creation intent for occupied refs, including a symbolic form that cannot resolve to a commit. `_local` occupancy is rejected before adopting or comparing a head. |

### `tests/test_reconciliation.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `checkpoint_initial_observation_rejects_unowned_or_stopped_git[True]` | `stopped_execution_cannot_publish_another_branch` proves stop refusal before Git even for another branch. `[False]` independently retains live owner-thread refusal. |
| `checkpoint_push_rejects_unowned_or_stopped_git[False]`, `[True]` | The initial-observation test and stopped-execution test enter the same publication owner/stop admission; synthetic later remote setup cannot reach a separate push guard. |
| `product_evidence_interrupted_after_pin_restarts` (unparametrized) | `product_evidence_existing_refs[equal]` begins with the identical exact native pin and no saved reconciliation. The deleted test repeated a call on the same synthetic engine, not a service restart. |
| `product_evidence_pin_complete_git_trace[False]`, `[True]` | Existing-ref `[absent]` and `[equal]` assert actual pin identity and saved evidence, without mirroring the complete read-command sequence. Race `[equal]`/`[conflict]`/`[absent]` proofs also remain. |

### `tests/test_review_provenance.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `real_git_rework_transitions[route0]`, `[route1]`, `[route2]` | Direct route is retained by owner `test_rework_handoff.py::test_owner_sync_acquires_rework_relation_and_reuses_it`. Deferred amendment and later-failed-attempt component tests assert real transition/publication identity and unchanged evidence. `advance_review_disposition_tracks_legal_moves_and_damage` retains legal moves and damage specificity. |
| `review_resolver_rejects_failed_generation[oversized event-True]` | `historical_review_survives_later_failed_attempt` supplies a real immutable report with transport failure and requires the exact failed-worker error; `[None-False]` retains the independent egress operand. |

### `tests/test_rework_handoff.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `added_dependency_owner_exit_replay_and_ipc_disposition[resume-add-dependency]` | `[resume-rename-dependency]` contains the added slot plus removal; `advanced_install_uses_admitted_remote_for_relative_dependencies[nested-replay-decoy-origin-canonical]` independently proves owner replay of addition from the admitted endpoint. |
| `added_dependency_owner_exit_replay_and_ipc_disposition[resume-rename-admin-dependency]`, `[reset-rename-admin-dependency]` | Keep ordinary-name resume and reset rows. `test_dependency_application.py::test_added_or_renamed_dependency_replays_exact_native_result[rename-admin-added-index]` proves actual admin-name choice and native reopen. The owner consumes the same typed dependency facts. |
| `attribute_installation_real_owner_exit_reopens_exact_native_cut[cache]`, `[conversion]` | `[unpack]` retains actual owner `os._exit`, fresh owner, exact admitted attempt, no repeated unpack, conversion, environment/admin identity and one launch. Native `test_workspace_application.py::test_changed_attributes_expand_immutable_native_conversion_scope` proves each unpack/cache/conversion state using real Git and exact raw bytes. |
| `attribute_installation_real_owner_exit_reopens_exact_native_cut[overlap-reset]` | Owner `reset_explicitly_disposes_admitted_application[partial]` and dependency `[overlap-reset-exit-dependency]` retain explicit disposition, real IPC admission, exact attempt, no worker, preserved raw/index until authorized disposal. Native expanded-attribute refusal retains the conversion-specific unsafe raw state. RESET selects HEAD/dependency slots, not a second attribute classifier. |
| `attribute_installation_real_owner_exit_reopens_exact_native_cut[settled]` | `rework_effect_replay[installation-after-False]` proves SQL-settled owner replay before application construction; the settled early return is independent of attribute shape. |
| `changed_dependency_advanced_rework_replays_exact_attempt[foreign-root-exit-dependency]` | Native `test_dependency_application.py::test_dependency_retention_refuses_foreign_roots[different]` refuses before index effects. Owner `[missing-root-exit-dependency]` retains real process exit and independent root recovery. Foreign-root refusal originates before owner installation decisions. |
| `changed_dependency_advanced_rework_replays_exact_attempt[outer-index-dependency]`, `[nested-index-dependency]`, `[nested-ref-dependency]`, `[None-dependency]` | Native `test_dependency_application.py::test_changed_dependency_observes_and_resumes_native_cuts` retains all four real Git states, root/index/raw/admin identity and no repeated effects. Owner real-exit rows retain exact attempt/reopen routing. NativeApplication alone classifies the before/after/dependency cuts. |
| `pending_acceptance_replays_exact_real_generation[exact]` | `[equal-checkpoint-rework]` rejects an SQL generation forgery, asserts unchanged pending delivery, then reopens and executes the entire exact acceptance path. |
| `reviewed_route_effect_measurement[advanced-base-False]`, `[advanced-base-True]`, `[advanced-base-resolved]`, `[advanced-base-attributes]`, `[advanced-base-dependency]`, `[advanced-base-removed-dependency]`, `[advanced-base-added-dependency]`, `[advanced-base-renamed-dependency]` | Measurement counts are not guarantees. Functional/replay proof remains respectively in closed-admission exact retry, aggregate SQL resolution acknowledgement, attribute `[unpack]`, changed-dependency real-exit/removal rows, and added/renamed dependency owner replay/IPC. Both net-zero rows remain. |
| `reviewed_route_effect_measurement[same-base-False]`, `[same-base-True]` | `real_reviewed_worker_preserves_workspace_and_submodule[same-base-False]` and `[same-base-True]` prove actual worker retirement, workspace/environment/submodule preservation, exact candidate attribution and delivery. These are stronger functional oracles than mirrored effect counts. |
| `running_amendment_publishes_and_reviews_current_spec[stale-rework]` | `[stale]` refuses the same separate pre-decision review edit before accepting a decision type. It asserts no duplicate worker or DONE. |

### `tests/test_runtime_store.py`

| Removed test and exact suffixes | Current proof and equivalence |
| --- | --- |
| `conflicting_transition_replay_is_atomic[changes0]`, `[changes1]` | `long_transition_prefix_cannot_be_truncated_reordered_or_skipped[transition0]`, `[transition1]`, `[transition2]` require the exact prefix error and unchanged SQLite revision/coordinator/ordered rows. Empty/replaced prefixes and long damaged prefixes hit the same slice comparison before append. |

## Independent negative controls

Mutations ran only in a disposable source/test copy with disposable pytest
repositories, never against a self-hosted runtime. Each was restored; a recursive
source comparison excluding `__pycache__` found no differences afterward. No
mutation or one-off harness is retained. To reproduce, copy the source checkout,
apply the indicated single omission, and run
`python3 -m pytest -q NODE --tb=short` in that copy. The unmutated witnesses passed
in the focused validation selections.

| Omission in disposable production source | Surviving NODE (normal `tests/` path) | Observed fault detection |
| --- | --- | --- |
| `checkpoint_candidate.publish`: make an extra real no-op push for observed H before confirming the pending create | `test_candidate_owner.py::test_owner_restart_observes_candidate_without_repeating_creation[None-remote]` | Fails `second-owner candidate requests`, actual one successful request versus expected zero; receive-pack alone would miss this no-op. |
| `checkpoint_candidate.publish`: omit foreign pending-ref refusal | `test_control_workspace.py::test_bound_candidate_pending_foreign_ref_preserves_intent` | DID NOT RAISE the required `DevlegateError`. |
| `checkpoint_candidate.require_available`: omit exact remote H observation guard | `test_candidate_owner.py::test_owner_missing_candidate_holds_new_effect_but_not_product_noop[False]` | DID NOT RAISE: unauthorized product delivery proceeded; later cleanup refusal did not rescue the oracle. |
| Exact accepted product push in `runtime`: send A instead of H | `test_exact_product_delivery.py::test_exact_product_positions[base]` | Fails with unproved published product checkpoint, before successful exact delivery. |
| Candidate creation push: omit absent-ref lease | `test_checkpoint_candidate.py::test_concurrent_create_is_rejected_by_real_absence_lease` | DID NOT RAISE; real racing base ref was overwritten by a fast-forward. |
| `abandonment_refs.publish_pin`: omit durable `remote_stage=2` write | `test_pin_identity.py::test_observe_first_reopen_never_repeats_a_proved_effect[returned-effect-True]` | Fails `remote pin has no native publication settlement` after reopen. |
| Runtime-store transition replay: omit stored-prefix comparison | `test_runtime_store.py::test_long_transition_prefix_cannot_be_truncated_reordered_or_skipped` | All three surviving rows fail DID NOT RAISE the exact prefix error. |
| Review resolver: omit transport-error operand, retain egress operand | `test_review_provenance.py::test_historical_review_survives_later_failed_attempt` | Fails error-specific oracle: conflicting disposition history is not the required failed-worker refusal. |
| Product reconciliation: omit absent pin creation | `test_reconciliation.py::test_product_evidence_existing_refs[absent]` | Fails `cannot pin reconciliation worker checkpoint evidence`. |
| `retain_dependency_root`: omit different-head refusal | `test_dependency_application.py::test_dependency_retention_refuses_foreign_roots[different]` | DID NOT RAISE `ApplicationHold`. |
| `_require_report_source`: omit locator inequality | `test_candidate_owner.py::test_review_publication_refuses_invalid_locator_before_control_effect[mismatched-locator-False-False]` | DID NOT RAISE; invalid locator published. |
| Candidate retirement: omit first independent-consumer callback only | `test_checkpoint_candidate.py::test_done_releases_intermediate_candidate_after_exact_cycle_completion[changed-candidate]` | Fails whole-row equality: retirement kind/control were committed before the still-refusing second callback. |
| Local pin creation: omit pre-intent occupancy guard | `test_pin_identity.py::test_preintent_occupant_is_never_adopted[same]` | DID NOT RAISE `EvidenceError`. |
| Native application: omit remaining expanded attribute conversion | `test_workspace_application.py::test_changed_attributes_expand_immutable_native_conversion_scope[unpack]` | Fails exact-C-material postcondition on resumed application. |

Additional existing negative controls were kept, including owner skipped recovery
and redundant-push defects, real Git failure injection at inspection proof reads,
creation/retirement acknowledgement cuts, native raw/index holds and SQL rollback.
Equivalent rows do not remove a unique detector: their current guard, post-cut
durable state and independent boundary are identified above. The only unreachable
policy row and measurement-only cases are called out explicitly.

## Validation and timing interpretation

The serial comparable candidate/formation/delivery/publication selection passed
**201 cases in 886.80 s before** and **164 cases in 754.37 s after**. The first
baseline attempt exceeded the command's 120-second limit; it is not included in
either complete measurement. No test timeout or retry policy was changed.

The 37 removed cases in that measured selection sum to **122.088 s** in the
baseline JUnit case timings (including pytest setup/teardown). The elapsed
selection difference is **132.43 s**, which also includes load variation and
changes in surviving-case costs. The other 57 removed cases were not timed in a
comparable before/after execution here. The historical projected **100 cases /
about 1,181 serial instrumented seconds** is not a measured saving for this patch,
nor a CI wall-time prediction.

Separate focused boundary and rework/native selections passed 115 and 46 cases.
These included real owner IPC, native Git/SQLite/ref effects, actual owner exit,
actual worker/submodule preservation and the production service restart at the
product-effect cut. Their timings are separate from the comparable serial sample.
No meaningful production guarantee or independent proof boundary was intentionally
lost; redundant command snapshots and historical measurement dimensions were
retired. Historical measurement documentation now points only to surviving routes.

The unrestricted base CI result is
[52917183054](https://github.com/ranmasao/devlegate/actions/runs/52917183054),
successful at source `620d4c6dd9c731abb9160a31c1c39fe74de81349`: its `check` job's
coverage test and Ruff steps both succeeded. This is base evidence, not acceptance
of these editable changes. The unrestricted suite was not rerun locally.
