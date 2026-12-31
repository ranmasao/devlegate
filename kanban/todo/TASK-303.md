---
"type": "devlegate.ticket"
"title": "Distinguish corrupt local ref evidence from absence and retire unused Git helpers"
---

## Milestone
0.5.8 architecture debt; G00 ref corruption finding and P7; product 452b7150, control b0be2558. Rebaseline.
## Goal
Correct an observation contract violation and remove demonstrably unused Git wrapper surface. G00 reproduced a garbage loose ref reported as absent by resolve_ref_commit despite its documented guarantee; Git refused creation over it, so no unsafe mutation has been demonstrated.
## Scope
Using supported Git plumbing, distinguish reliably absent refs from malformed/corrupt or otherwise unprovable refs. Do not interpret unknown as absence or mutation authority. Preserve symbolic/dangling ref semantics where already explicitly handled; inspect all consumers of resolve_ref_commit and ensure precise refusal/diagnostics without relaxing any exact proof or CAS/lease. No custom object parser, direct loose-ref reader, broad corruption repair, schema change or new abstraction. In git.py verify production use of create_branch, delete_branch, compare_and_swap_ref; retire unused wrappers and tests testing only dead implementation, retain live create-if-absent/deletion and CAS behavior proofs. If a real consumer remains, preserve it and explain.
## Validation
Extend existing disposable real-Git ref witness to distinguish absent and corrupt, and show no unsafe effect or foreign ref adoption. Preserve relevant dangling symbolic case and caller refusal semantics. Report deleted/retained proof cases. Focused tests, lint, cumulative check and exact hosted CI.
