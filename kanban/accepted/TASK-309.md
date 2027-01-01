---
"type": "devlegate.ticket"
"title": "Prevent ordinary worktree retirement from discarding late human edits"
"depends_on": ["TASK-291"]
---

## Scope
O00 R9/C13 safety fix independent of performance. O00 operational proportionality audit, product 180ce83efae46388929f374bff02b22b4fb0174b, control 450a912a (schema 23); TASK-267 f61d2947 did not alter runtime source. Rebaseline at actual admission, including TASK-285/245. Audit reports and prototype are external evidence, not a patch or new contract.
execution_workspace.py _retire checks cleanliness then runs git worktree remove --force; O00 disposable control wrote a file after clean check, force discarded it, plain remove refused modified/staged/untracked files (ignored files treated differently). No unsafe live-host effect claimed.
## Change
Use ordinary non-force worktree remove for non-destructive ordinary retirement wherever Git supports it, relying on Git's fresh refusal as well as operator diagnostic. Preserve exact generation/custody, registration, current ref CAS, cleanup intent and replay; refusal must retain WIP and hold custody, not release it or delete branch. Submodule-initialized worktree may require force; retain only necessary explicitly scoped existing behavior with exact current proofs, report limitations and do not silently broaden force. Explicit authorized abandonment/RESET retain their separately admitted destructive policy, not conflated with routine cleanup. Respect existing ignored-file policy; if unavoidable differences require operator choice, report instead of new deletion policy.
## Validation
Extend existing real Git race test with late tracked/staged/untracked edit after clean observation before ordinary removal, prove bytes/ref/worktree/custody retained, subsequent safe cleanup after resolution. Preserve submodule and authorized abandonment/RESET witnesses, physical reopen and second ticket cleanup. No schema. Use existing focused real Git/SQLite/native owner/reopen witnesses, preserve independent guarantees and the test-retention contract; report collection delta, before/after operation counts as diagnostic measurements, lint and complete cumulative check. Hosted exact-checkpoint CI remains reviewer-owned. No migration, legacy reader, broad rewrite or live-resource experiment.
