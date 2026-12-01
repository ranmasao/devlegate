---
"type": "devlegate.ticket"
"title": "G0: establish sufficient logical cycle custody and portable local authority"
---

## Milestone

TASK-213 / G0-A — technical research for 0.5.8 net simplification or 0.5.9 replacement; no production implementation authorization.

## Goal

Establish the smallest sufficient replacement for path-derived project identity, physical resource witnesses and per-execution custody handoffs. Identify complete self-hostable slices with credible net reduction in implementation, tests and orchestration costs.

## Context

Curator selected persistent ticket-cycle workspaces across executions (including tracked, untracked and ignored WIP), one mutation owner, shared existing Git repository, persistent unique project key created at initialization, nonreassigned managed resource identities, SQLite for reasonably sized operational metadata and Git for native refs/objects/index/registration. Managed administrative namespaces are exclusive; independent replacement/reassignment is unsupported, ordinary permitted workspace edits and human product development are not hostile interference. Supported quiescent coherent whole-instance relocation/restore does not preserve device/inode/path/hardlink identity; mixed-time operator restores and simultaneous active copies are unsupported. Preserve surviving WIP, retire workers before mutation, prove actual effects and refuse observed contradictions. No blanket transactional filesystem guarantee or automatic repair. At product a4674ab36b94029c239fb5bc94284ad59f044b16, source landmarks include runtime_locator.py, runtime_store.py, execution_workspace.py, resource_binding.py, active_transfer.py, transfer_transaction.py, recovery_workspace.py, runtime_state_validation.py, cleanup consumers and host/IPC addressing. Rebaseline on actual admitted product.

## Required behavior

- Research only. Inventory actual current callers/readers/writers and independent proof consumers of project/state addressing, generation intent/receipt/marker, inode/device/hardlink/reflog evidence, workspace creation/registration and retirement. Distinguish admission, ownership, materialization, worker retirement, effect and cleanup contracts; live authority vs historical readers and obsolete/test-only paths. Give exact source locations and explain which edges can disappear under the selected trust boundary.
- Propose minimal persistent project key placement, current locator/lock/socket/state addressing and cycle-unique resource names; compare necessary alternatives only. Describe minimal SQLite operation admission/result and current Git/worktree observations for create/continue/retire. No generic transaction framework, complete database redesign, separate mirror, migration, second owner or permanent replacement witness scheme.
- Use real Git and SQLite in isolated disposable repositories outside the assigned product workspace. Demonstrate logical custody after stopped coherent relocation/copy with changed paths and physical identities (including no retained hardlink continuity), appropriate registration repair and current remote observation. Exercise partial create/restart, occupied or unregistered target refusal, surviving tracked/staged/untracked/ignored WIP, and safe retirement classification. Demonstrate why matching name/SHA alone is insufficient. Test representative observed contradictions, not exhaustive mixed-backup detection. Include real reflog expiry/maintenance where relevant. Report unavailable capabilities explicitly; simulated device renumber is not actual device change, synthetic worker retirement is not kernel proof.
- Compare costs with current custody path: observed Git/local metadata operations and representative timing; identify removed vs retained code/fixture/proof families and estimate scope honestly. Recommend bounded vertical replacement slices, especially net complexity reduction for 0.5.8. No fixed LOC/performance quota. Preserve current worker/owner containment, exact effect proof, WIP and review/integration authority.
- Return substantive findings, commands/reproduction steps, results, uncertainties and recommended boundaries in ordinary worker report/report artifact. Leave product source, tests, configuration and managed refs unchanged; no permanent experiment harness or artifacts. No direct mutation of Devlegate-managed Git resources, state or control history. Disposable experiment Git effects only. A sufficient report with zero product delta is valid for normal independent review.

## Acceptance criteria

Reproducible source-grounded custody inventory and bounded experiment results establish which logical proofs are sufficient under the selected responsibility boundary, which current mechanisms have independent consumers, and which concrete vertical replacements are justified or blocked. Distinguish measured, estimated and UNKNOWN. Do not treat unproven replacements as successful findings; honest negative results with actionable limits are valid. No production changes or weakened proof contract.

## Required regressions

1. Disposable coherent stop/copy/relocate and reobserve with changed physical identity/path, valid registration and preserved WIP; compare current witness assumptions to proposed logical observations.
2. Partial creation interruption and repeat observation; unknown occupied target and mismatched registration refuse without destroying files; admitted resource identity alone is not effect proof.
3. Reflog/maintenance and retirement classification on representative real Git resources; retain required pins and do not infer worker retirement from Git state.
4. Evidence inventory and comparison reproducible from actual admitted baseline. Run relevant narrowly scoped existing checks, ./dev lint and git diff --check; report exact commands/results and limitations. Normal exact-candidate CI policy remains; no artificial product change to trigger CI.

## Operational end state

Research report through normal review; no product mutation or installation change. Architect selects implementation slices only after review. COW scope/performance, detailed source snapshots, publication and reconciliation are separate G0 research boundaries.
