---
"type": "devlegate.ticket"
"title": "Reduce redundant Git remote round trips at exact proof boundaries"
---

## Milestone
0.5.8 architectural debt; G00 P1, audited product 452b71508a190d9bfaeb7f5e8a1ece4637fd06e0, control b0be2558c2f670bd7845d455a82142dcf2821113. Rebaseline at admission.
## Goal
Reduce network round trips without changing authority, semantics, failure independence or effects. G00 measured 292/313 Git processes and 16/22 remote requests in ordinary execution/acceptance; local remote Git time approximately 1.1s each. P1 projects 13/16 requests, RESET 23→16, advanced REWORK 34→26, idle 4→3. Network timing is projected, not production measurement.
## Scope
Use bounded exact multi-ref ls-remote observation (match full ref names, never suffix/prefix approximation; distinguish absent from unavailable/malformed/duplicate evidence). Reuse existing Git CLI helpers; no new reader, network client or persistent cache. Rebaseline these nine independent cuts, skip any no longer applicable with evidence:
- Cleanup pass: share initial remote observation between _reconcile_workspace_backlog, _publish_workspace_cleanup_inventory and _workspace_cleanup_cohort only where no intervening effect or independent recheck requires new observation.
- _publish_checkpoint_report: group product tip and candidate existence.
- _report_matches_execution_state: remove immediate duplicate require_available after _apply_execution_lifecycle pre-gate only if no intervening effect; keep pre-control-change and pre-push proofs.
- _retire_done_candidates / CheckpointCandidate.retire: group product/candidate reads separately at authorization and immediate pre-delete boundaries; retain post-delete acknowledgment.
- _revalidate_cleanup_retirement: group exact work ref and product at both distinct observations.
- _integrate_accepted: omit fetch only when independently observed remote tip is the exact verified locally usable commit/object; if remote advances to a nonlocal/unknown tip fetch and prove safe fast-forward through existing route.
- clean_reset.retire_ticket_generation: batch candidate/work observation at each destructive stage, not across effects.
- _publish_abandonment_transaction: reuse exact fetched control ref as expected lease where the immediate duplicate ls-remote adds no proof; retain lease and stale rejection.
- require_assignment in transfer_transaction / reviewed_continuation: group control/product and fetch product only if moved or actually needed, with existing independent failure semantics.
Do not combine product/control fetch with different failure semantics. Preserve every fresh owner/custody/dirty/ref/reachability proof at effect boundaries, exact CAS/remote leases, acknowledgement and uncertain evidence holds. Continue screening remote devlegate/work/* for foreign refs (G00 P2 explicitly not authorized). No schema change.
## Validation
Remove obsolete exact-call trace test tests/test_control_workspace.py::test_cleanup_eligible_real_git_trace (T00 T0699) before changing the route, documenting surviving behavioral oracles. Coordinate with TASK-293: if still present, exact-count/ref-only trace [32] may prove bounded no-per-ref queries, not a rigid call sequence; do not delete retained semantics. Do not add back redundant matrices. Extend existing real Git cases for multi-ref exact present/absent/suffix collision and malformed/unavailable refusal, movement between authorization and deletion (no unsafe effect), remote advancement after push (fetch when needed), and independently failing control/product. Measure before/after requests for ordinary execution/acceptance and representative affected routes using disposable repositories; report counts, elapsed local time and limits separately, not exact-count product assertions. Required focused tests, lint, cumulative check and exact hosted CI.
