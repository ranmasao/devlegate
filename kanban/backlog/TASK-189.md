---
"type": "devlegate.ticket"
"title": "Clarify reset disposition and post-reset worker scheduling"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. Curator-selected destination policy remains backlog by default, todo explicitly, next admission binds current product. A10 D011 duplicated fast-exit stage projection is separate: coordinate with TASK-274 settled no-start dispatch and share exact derived stage without weakening retirement/authority comparison. Do not introduce scheduling hold or broaden RESET semantics; do not implement merely to fix the projection. Recheck the existing CLI spelling decision before activation.

## Post-audit policy gate — 2026-11-28

Phase II/III confirm reset disposition is independent of retirement mechanics. Curator selected option E, backlog default and todo explicit on 2026-12-01; retain current implementation until this ticket is explicitly scoped/scheduled and integrated. Any later implementation must fully complete the selected durable disposition and ordinary scheduling in the same integrated ticket; no transient hold or future-ticket dependency. Do not resolve this policy implicitly in retirement consolidation.

## Milestone and scheduling

Devlegate 0.5.7 — self-hosting operator workflow refinement, to be revisited during the current iteration. **Backlog until explicitly rescoped/scheduled.** Destination and fresh admission base policies are selected; exact CLI spelling remains open. No automatic promotion or worker launch.

## Problem and observed incident

On 2026-11-23 the operator ran `devlegate reset TASK-056` to discard the accumulated execution and planned to refine the canonical TASK-056 text before permitting another worker. Reset successfully retired the prior generation, then published a control update, moved TASK-056 to `kanban/todo` and immediately activated scheduling. The service started another execution before the operator could request the ticket edit.

In the current implementation, `ticket_reset.py` always publishes the destination `kanban/todo/<ticket>.md` during the `requeue` stage (unless already there), then records `queued` and calls `owner.wake()`. The behavior is consistent with the existing implementation, but it conflates two distinct operator intentions:

1. **Reset the ticket's execution**: safely cancel/retire the old worker and owned resources, discard the prior attempt's continuation authority, preserve the canonical ticket and historical audit evidence, and make the ticket eligible for a later fresh start.
2. **Authorize immediate scheduling** of a new execution.

A reset operation does not always imply that the operator wants the second action. Unwanted early admission can bind a stale specification and require another destructive reset. This is a lifecycle/control-policy issue, **not merely a CLI or journal wording defect**.

## Historical alternatives considered (superseded by curator decision below)

Determine the simplest operator-facing semantics that let the operator reset a ticket and, when needed, modify or inspect it *before* another worker is admitted. Avoid introducing mandatory options or complicated control flags without demonstrating that simpler behavior is insufficient.

Evaluate at least these alternatives against actual user workflows:

- **Existing behavior:** every reset returns the ticket to `todo` and makes it immediately runnable.
- **Reset into backlog:** explicitly or by policy, leave the ticket in `backlog` until the operator moves it to `todo`.
- **Preserve prior workflow state:** distinguish resetting an execution from changing ticket scheduling; establish which prior states are meaningful/safe to retain.
- **Hold / deferred activation:** separate resetting the old execution from allowing a fresh one, without an additional ticket move; assess the extra persistent state, crash recovery and operator complexity.
- **Optional CLI destination/mode:** e.g. `--to todo|backlog`, only if justified. Decide whether it is necessary at all; **see the superseding curator decision below**.

Compare outcomes for a reset initiated from `review`, `todo` or `backlog`, both with and without an active worker, and the common case where the operator simply wants a new execution immediately. Use backlog as default, todo by explicit choice; document minimal explicit interface. After reset the next admitted cycle starts at current canonical product HEAD, not at the discarded base or reset-time HEAD.

The chosen policy must distinguish a reset request/acknowledgement, proven retirement of the old execution and authorization for a new worker. The requeue/disposition and any scheduling hold must remain durable and replayable after restart; no transient in-memory or CLI-only "do not start yet" flag that is lost at the next owner cycle.

## Functional boundaries for the eventual implementation

- Retain existing owner-controlled reset admission, exact old-generation/containment retirement, fail-closed handling of ambiguous ownership and runtime-store writes, reset audit artifacts and historical execution/report boundaries.
- A requested **non-runnable** post-reset state must prevent a fresh worker across the control-publication, runtime-state and scheduler boundary, including normal wake-ups, service restart and reset replay. Never introduce a window where a ticket can be automatically admitted before the non-runnable disposition becomes authoritative.
- A requested **runnable** outcome must permit the normal existing scheduler without an unnecessary second operator action, if that is the selected policy.
- Reject or reconcile competing reset, stop, retry and ticket-stage changes deterministically; do not overwrite an independently updated canonical ticket or silently switch the chosen disposition.
- Do not turn reset into ordinary REWORK/RESUME, lose provenance, create concurrent workers, or imply that the abandoned attempt completed normally.
- Preserve the existing ticket ID and canonical content unless the operator separately requests an edit. Do not add data migrations or a compatibility architecture; there is no external customer base.
- Keep reset UI/journal wording changes in the existing **TASK-157 / UX-002** backlog observation. This ticket owns post-reset disposition/admission semantics only; it may coordinate with UX-002 after the policy is decided.

## Acceptance and regressions (after policy selection)

1. Show an explicit documented decision table for source state, chosen operation/mode, resulting canonical state and whether a worker is immediately runnable. The default must be justified from operator workflows, not arbitrarily chosen for implementation convenience.
2. Reproduce the TASK-056 incident in a disposable service: reset a ticket that needs editing, ensure the selected non-runnable path leaves time for the operator's change and **does not launch a new worker**, even with an already running scheduler.
3. Verify a normal "reset and immediately rerun" workflow remains simple and correct.
4. Exercise resets from `todo`, `review` and `backlog`, including active and absent workers, unknown ticket IDs, rejected admissions and control-lineage changes.
5. Inject crashes/restarts before and after old containment retirement, control ticket-state publication, reset-state persistence and scheduler wake. Assert no premature/duplicate new worker, no lost intended disposition, no unproven retirement and idempotent replay.
6. Run existing reset/worker/retry/lifecycle suites and authoritative CI/Ruff without weakening the owner and resource-generation safety guarantees.

## Curator decision — 2026-12-01

Option E is selected: provide an explicit reset destination of todo or backlog, using the canonical ticket state rather than a new hold. Reset discards the owned cycle workspace and its accumulated tracked/untracked/ignored side effects; no continuation from discarded implementation. The selected disposition is durable; backlog prevents new admission, todo authorizes ordinary eligible scheduling after proven retirement. The default when the option is omitted is backlog; todo requires explicit selection. The next admitted cycle starts at the current canonical product HEAD at new admission, even after a delay in backlog; do not bind the new base at reset request. The exact CLI spelling remains open. Expanded operator interaction/TUI is deferred. This decision supersedes the open choice among alternatives above, not the remaining default/implementation gate. See docs/architecture/g0-curator-decisions-2026-12-01.md.

## Current status

**Decision backlog, not an implementation authorization.** The destination-choice policy is selected as E; the omitted-option default is backlog; CLI spelling remains unresolved. No additional hold is selected. Revisit with the operator in this iteration before moving to `todo`. TASK-056 is a motivating incident, not a dependency or part of this ticket's scope.
