---
"type": "devlegate.ticket"
"title": "Decide and correct definitive never-started worker launch routing"
---

## Context

Audit baseline c2e5de4d716dcaddaf1b680d1f3e399c21219a98; current rebaseline anchor 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (TASK-266, schema 21). See docs/architecture/deep-audit-program-2026-12-27.md on control. Recheck actual source at admission; audit paths are evidence leads, not proof of current behavior. Use disposable fixtures and inert workers, never real provider requests or operator resources. No production migration, generic framework, or unrelated changes.

A10 LAUNCH-POLICY + LAUNCH / D003, RESET / D011 dependency. At anchor runtime.py:5470–5506 settles proved LAUNCH_FAILED then can fall through to post-worker; 5540–5603 can attempt formatting/checkpoint. runtime_store.py:109–124 correctly restricts formation to retired/fast-exit attempt. A09 isolated SQL/adapter replay cut reproduced contradiction, not full service incident.

## Phase 1 — policy only, explicit approval before implementation
Document minimal exact state outcomes for definitive rejection before spawn, uncertain creation, captured return, fast exit, cancellation and queued RESET. Compare same admitted execution with bounded distinct launch retries versus actionable no-process HOLD/terminal refusal with no checkpoint. Recommend bounded behavior, exact manual retry eligibility, report and operator visibility, persistence through reopen. Never fabricate WorkerClaim, no unlimited retries, no trigger weakening. Obtain Curator/Architect decision before changing admission/retry policy; return report and decision question if approval unavailable. Do not infer quota failure or treat rejected launch as failed real checkpoint (TASK-139/245).

## Phase 2 — implementation only under recorded approved policy (separate follow-up if necessary)
Apply one proved no-start dispatch outcome at settlement and restart; no post-worker fallthrough. Preserve exact independently observed retired leader and containment, WIP and admitted START, true fast exit eligible for formation, uncertain external window holds. Compare RESET fast-exit projection and remove direct mirrored stage only after exact shared derivation is proved; do not change TASK-189 destination policy. If split, leave D011 explicitly tracked in TASK-213.

## Acceptance
Physical reopen after each selected cut with real SQLite trigger and inert/real disposable worker fixture. Known rejection zero formation INSERT attempts, zero write-tree and no synthetic report; true fast exit normal; unknown held; retry bound across restart; no duplicate invocation. Report precise policy approval and focused validation. Research deliverable alone does not claim correction integrated.
