---
"type": "devlegate.ticket"
"title": "Evaluate deferred Git optimization opportunities only when justified by evidence"
---

## Milestone
G00 follow-up orientations, backlog only. Not required for 0.5.8; do not automatically implement.
## Recorded decisions
- P2: No approval to remove foreign remote devlegate/work/* screening. G00 observed no production creation of those refs; removing reads would save another three execution/one acceptance round trip but changes documented refusal semantics. Keep current contract until product manager explicitly decides remote prefix ownership and behavior.
- P4: batch redundant identity/config/rev-parse queries opportunistically when touching relevant boundaries, negligible standalone local saving. Preserve independent freshness and failure semantics.
- P5: repeated projection build (G00 24 launches, ~0.07s) — defer until meaningful measured cost.
- P6: batch Change Explorer multi-file observations only if workload telemetry demonstrates frequent use/cost; preserve tool capabilities, bounds and current worktree freshness.
- TASK-163 native Git reader remains no-go on current evidence, separate decision.
Rebaseline against actual production telemetry and integrated P1/P3 before proposing any implementation; no speculative cache, direct reader or removal of safety proof.
