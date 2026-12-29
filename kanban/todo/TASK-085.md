---
"type": "devlegate.ticket"
"title": "Audit residual autonomous recovery and actionable diagnosis gaps"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. Replace general discovery with adjudication of unresolved A05/A09 failure cuts. A10 D003 no-process launch handled by TASK-274 (policy then implementation); D001/D002/D006 concrete defects by TASK-268/269/271; D007 by TASK-276. Own remaining recovery-policy decision map: ordinary retry ACK/dispatch and lost ID (D004), known effect vs uncertain vs operator HOLD, resumption and actionable evidence. Coordinate TASK-139/245; do not invent automatic recovery for every cut. No implementation or blanket re-audit.

## Milestone

Deferred residual recovery-contract research after L/C/O substitutions. Backlog only; no implementation authority.

## Goal

Identify remaining genuine ordinary recovery blockers and actionable read-only diagnosis gaps, rather than re-auditing the whole lifecycle or introducing another recovery engine.

## Context

TASK-097 established observation/proof/resolution separation; TASK-164 distinguished review and resource provenance; TASK-198–202 unified transfer and removed routine reconciliation commands; TASK-191/194/195/196 improved observation. Phases I–III at fb135883ef3ec584f456fddedc8daf7f723f2553 established lifecycle/authority maps. Existing research is an input, not a mandate to repeat it. TASK-139 covers ordinary deferred continuation; TASK-206/212 cover observation independence; the current audit program covers first-run/replay convergence.

## Required behavior

- Rebaseline integrated source; use existing lifecycle ledger and concrete residual incidents. Distinguish FRESH/RESUME/REWORK/new attempt, same-operation replay, safe automatic continuation, missing proof, genuine external decision and intentional operator hold.
- Check whether actual remaining reasons expose expected/observed identities, missing proof, progress and safe next action, without credentials or stale reads being mutation authority. Prefer existing status/inspect surfaces, not a generic diagnose protocol.
- Classify only remaining necessary operator decisions and bounded fixes. Coordinate with TASK-139, TASK-167 and observation tasks; no speculative agent-assisted planner, generic repair framework, historical adoption, new persistence or duplicated transition algorithm.
- Deliver evidence-backed residual failure-mode/decision matrix with exact source, reproduction or unknown, implemented versus missing behavior and narrowly scoped recommendations.

## Acceptance criteria

All recommendations address specific remaining gaps and identify the existing owning domain and required proof. An honest finding of no remaining generic redesign need satisfies the audit. No production changes or real resource mutation.

## Required regressions

For each proposed implementation supply a disposable setup/action/expected result and proof boundary, distinguishing observed and inferred behavior; no implementation or full-suite rerun in this audit.

## Self-hosted incident — 2026-12-28: retry candidate but transient mutable IPC refusal

Operator reported inference-limit exhaustion during TASK-274 REWORK, then ran interactive `devlegate retry` twice on the self-hosted Arch installation. Both candidate lists showed TASK-274 and `worker exited with status 1`. Selecting it first returned `devlegate: service error: service busy; mutable request was not admitted`; repeating the same interaction returned `retry accepted: TASK-274`. No service restart was reported. Limit exhaustion is operator-reported, not independently established by the generic exit code (TASK-245 owns classification/resumption).

This is distinct from D003 no-start (TASK-274), TASK-194/206's read-only availability fix, and TASK-128's truthful timeout/uncertain admission fix. Reviewed current release/0.5.8 source `ServiceEngine._submit_operator_command` rejects non-RESET mutations when `_scheduler_active` is set and when another incompatible command is pending/active; the same message can also arise at other refusal boundaries. Candidate views are owner-published observations, not current mutation authority. Transient owner/scheduler contention is a plausible explanation; the exact branch of the observed live refusal has not been established.

Extend the existing D004 adjudication with this concrete incident: distinguish ordinary short polling/observation contention from genuinely incompatible in-flight mutations, stale selection, lifecycle drain, definite non-admission and unknown/admitted outcomes. Assess the smallest safe existing-boundary solution so a valid operator-selected retry need not be manually re-entered merely because an ordinary owner iteration was in progress (e.g. bounded coordination with the next safe owner admission boundary versus retrying only a proved never-admitted same intent). Preserve exact execution/ticket binding, single mutation owner, priority drain/reset, revalidation, same-request coalescing, honest ACK versus dispatch and no automatic replay of uncertain admissions. Do not silently choose another candidate, broaden retry eligibility or create a durable general command queue. Compare existing nonblocking-coordinator direction from TASK-239/213 and avoid redesigning it here. This is additional research evidence, not authorization for queue or transport changes.

Required proposed regression: controlled real CLI/IPC request while an otherwise eligible failed execution is listed and ordinary owner work is held, followed by release; prove intended single admission or a precise bounded refusal, no duplicate spawn/receipt and correct conflict/drain and lost-ACK cases. Keep operator UX observation attributable here; TASK-157 is the general UX register. Recommend a bounded implementation follow-up if needed, not another broad audit.

## Curator decision — 2026-12-28: common IPC command coordination and lifecycle priority

Ordinary mutable commands should be coordinated through a shared bounded owner-admission queue, not rejected merely because ordinary scheduler work is active. Read-only queries remain independently available. Distinguish queued (not yet admitted), authoritatively admitted, completed, rejected and uncertain; do not acknowledge an ephemeral queue entry as durable acceptance. Prefer a bounded in-memory waiting queue with existing durable owner receipts/intents for admitted work, rather than a new persistent general command journal. Research and propose the smallest coherent implementation consistent with the accepted nonblocking-coordinator direction, including explicit queue-full/deadline/cancellation behavior and exact request identity.

Curator explicitly requires a separate highest-priority lifecycle class for `stop --force` and `restart --force`, ahead of ordinary mutation and graceful lifecycle/reset requests. They must be able to escalate a graceful drain while a worker is active, without waiting behind unrelated queued commands or the end of the worker session. Preserve their existing distinct semantics (only forced stop records the execution-scoped manual-retry barrier; forced restart must not acquire it by implication). RESET remains a distinct operation; no new reset force flag is authorized. Do not equate priority with bypassing durable authority, exact containment/retirement proof, or arbitrarily interrupting an already admitted noninterruptible atomic effect. Define ordering of conflicting lifecycle requests and safe settlement/rejection of queued but unadmitted requests, and prove no delayed command crosses service restart/stop without fresh authorization. Use actual CLI/IPC and deterministic interleavings with held worker, ordinary command queued, graceful drain, force escalation and competing lifecycle requests. Existing lifecycle priority implementation and UX-006 must be inspected before proposing changes; do not replace a functioning separate lifecycle path solely to make all commands use the same physical queue.

This is an approved product direction for the remaining design decision, not authorization for a wholesale rewrite or implementation in this research-only ticket.


## Admission scope — 2026-12-29 (after definitive no-start integration)

Explicitly scheduled for a bounded design/evidence pass, overriding the prior backlog-only scheduling note; still research only. The product now includes the approved atomic launch admission and exact immutable no-start dispatch grant. Do not reopen that policy, alter RESET destination, or expand to quota/stall recovery. Prioritize the concrete IPC coordination incident and D004 rather than recreating the general recovery inventory. Inspect live source: `ServiceEngine._submit_operator_command` uses one waiting slot, one active command, special RESET admission during a worker, and rejects ordinary mutations on `_scheduler_active`; `_admit_operator_command` holds the operator lock through validation/receipt and some effects; `request_lifecycle` currently takes the operator then lifecycle lock. These are source leads, not proof of the exact live incident or force priority failure. Follow actual wait/wake/dispatch, lifecycle drain, CLI/transport same-ID retry, and receipt publication/reopen paths. Identify ordinary scheduler work that cannot admit promptly, and genuine conflicts; evaluate whether existing slot/owner admission can be generalized with minimal changes.

Deliver a concrete replacement design for the already approved bounded in-memory common waiting queue, separate highest-priority forced stop/restart handling (retain working lifecycle path), no durable queue and existing receipts for committed admissions. Specify command classes and ordering, same-ID/fingerprint coalescing, capacity and deadlines, cancellation/timeout before owner claim versus uncertain after claim, fresh owner revalidation, read-only independence, contention/lock behavior and graceful-drain escalation. Define actual CLI lost-ID recovery without blindly replaying accepted commands; distinguish intentional new retry from transport retransmission. Map current ordinary mutable methods, their admission/dispatch lifetimes, any that already complete within admission, RESET during live workers, and which delivery/resumption claims the receipts actually support. Existing exact no-start grant remains unchanged; do not make ordinary historical receipts into general durable dispatch permission by implication. Propose only the smallest viable implementation and explicitly identify obsolete slot/branches to remove, dependencies on FRAME/RECEIPTS and which work belongs separately to the epic. Measure or reproduce targeted disposable interleavings if possible (inert workers, no provider calls); document exact observations versus inference, including what happens if a force request arrives during a long ordinary admission and the separately published lifecycle receipt. Provide focused executable regression scenarios and a bounded implementation assignment with concrete acceptance criteria; no production implementation, new journal/table, generic recovery framework, broad audit, full local suite or operator-resource mutation in this pass. If a necessary product decision remains, ask precisely; do not implement before architect approval. Use visible current source and existing docs; unavailable external audit files are not a blocker for this scoped evidence.
