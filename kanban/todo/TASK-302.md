---
"type": "devlegate.ticket"
"title": "Reuse immutable acceptance commit proof within one integration pass"
---

## Milestone
0.5.8 architectural debt; G00 P3, product 452b71508a190d9bfaeb7f5e8a1ece4637fd06e0, control b0be2558c2f670bd7845d455a82142dcf2821113. Rebaseline at admission.
## Goal
Retire repeated proof of immutable commit/report facts within one acceptance pass. G00 measured counterfactual acceptance 313→222 local Git calls, saving 0.25–0.5s; not a timing guarantee. Separate from P1 network optimization.
## Scope
Trace _find_accepted_integration_commit, _accepted_integration_commit_matches_report, _accepted_integration_commit_is_exact and consumers _complete_accepted, _settled_accepted_report, _revalidate_cleanup_retirement, _retire_execution_refs. Carry one exact immutable proof value of commit/object identity, parent topology, exact report blob and immutable match facts where the same input has already been proved. Scope to one pass and exact object IDs; do not cache absence, ambiguous search, mutable control membership/chronology, refs, ancestry/reachability against changing tips, owner, custody or workspace state. Reobserve mutable authority and current control membership independently at each existing required boundary, including after any external effects; retain all leases, fail-closed paths, restart/recovery semantics. No persistent cache, new service, schema or generic reader.
## Validation
Use existing acceptance/recovery/cleanup witnesses; add/extend a real Git cut where control history moves after the immutable proof and before cleanup, proving refusal without unsafe ref/worktree effects. Preserve integration idempotence/exact report binding and handling of absent/unavailable objects. Review T00 cost/trace cases (including T0530) individually; retire or adapt implementation-count assertions only with independent retained behavior, and report net case accounting. Measure actual before/after subprocess counts and local timing in a disposable acceptance; do not hardwire G00 count or time in tests. Focused tests, lint, cumulative check and exact hosted CI.
