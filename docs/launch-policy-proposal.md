# Definitive no-start launch recovery

**2026-12-28 · Phase 2, approved retained-execution retry implementation.**
The injected current review approves extending accepted retry receipts with an
immutable exact no-start dispatch binding, consumed by the unique native launch
row in its existing admission transaction. Earlier proposals requiring RESET or
execution replacement were rejected. Local implementation and regression evidence
do not establish integration or closure of D003 or the epic.
D011 mirrored RESET-stage deletion remains deferred to TASK-213; TASK-189's
destination policy is unchanged.

## Approved contract

| Observation | Outcome |
| --- | --- |
| Definitively rejected before spawn, exact independent no-start and empty-containment retirement proof | Supervisor returns no-start/retired; owner commits native `LAUNCH_FAILED`. No report, formatting, write-tree, formation admission or post-worker processing. Preserve execution, generation, immutable admission, START, WIP and Blackboard. **Implemented.** |
| First proved rejection | Next ordinary serialized scheduler pass may admit one additional launch with a distinct native launch key, after ordinary independent resource/workflow/admission gates. No inner retry loop. **Implemented.** |
| Two proved rejections | HOLD this execution. Derive exhaustion by SQL count of existing immutable `worker_attempt.state = 'launch-failed'` facts for this execution. Poll, reopen, status and manual requests do not replenish the automatic allowance. **Implemented.** |
| Deliberate operator retry of proved no-start HOLD | At most one retained-execution launch per distinct intentional request, durably bound to its exact authority and consumed once across duplicate delivery/lost ACK/reopen. Another rejection returns to HOLD without automatic allowance. **Implemented at owner/IPC boundary; CLI limitation below.** |
| CLOSED/drained launch admission | Not a rejection. Does not spend or replenish the rejection allowance; normal lifecycle gates still govern subsequent launch. A consumed manual grant stays consumed, even when its launch closes without spawning. At exhaustion a fresh explicit retry binds that latest CLOSED boundary. A durable operator cancellation holds launch and is not cleared by no-start retry. **Implemented.** |
| Unknown creation/acknowledgment/retirement outcome | HOLD; do not infer no-start from missing PID or empty allocation, retry, signal, fabricate report or destroy WIP. **Existing behavior retained.** |
| Started uncaptured fast exit | Native FAST_EXIT, normal independent retirement/report/formation eligibility. Never use no-start recovery. **Existing behavior retained.** |
| Captured leader / known return | Exact independent identity/containment retirement and normal known-return recovery/report rules. **Existing behavior retained.** |
| Already queued RESET's fresh admitted execution | Uses the same owner no-start normalization and SQL-derived automatic bound. Remains queued until a real start; preserves the fresh execution/configuration/START/WIP across rejection/reopen. **Implemented.** |
| Explicit RESET cancellation/disposition | Existing independently guarded discard/start-clean operation wins. No-start recovery grants no discard permission and is not a RESET-specific retry loop. **Existing behavior retained.** |

## Actual owners and authority

`WorkerSupervisor.run` recognizes `ContainmentSpawnRejected` only after exact
empty-boundary retirement. A generic exception, lost spawn acknowledgement,
missing captured identity or today's absent containment is not a no-start proof.
The joiner starting but failing exec is a started process.

`ServiceEngine._recover_no_start` is the shared serialized owner normalization
for ordinary settlement and scheduler reopen, including queued RESET. It projects
only settled native facts, without workspace proofs or terminal refusal before
ordinary control synchronization. It normalizes to the existing `agent_pending` boundary,
retaining the native START. Before dispatch the ordinary owner validates the
workflow/product/control/resource bindings; `_prepare_execution_workspace`
re-observes the same local resource and START without re-preparing or cleaning WIP.
The read-only workspace projection describes exact dirty no-start custody as
reusable, but grants no launch authority. The ordinary status plan describes the
exhausted allowance as blocked; hosted owner progress explains the HOLD and the
normal `devlegate retry <ticket-id>` action. Both guarded and hosted retry
candidates expose the eligible no-start boundary. Read-only projections are not
permission. Existing candidate fields and IPC schemas are retained.

The shared native eligibility query counts existing durable attempt facts.
CLOSED admissions do not count. There is no counter, second journal,
schema change, migration, independent scheduler or specialized RESET engine.
Store reopen still projects settled no-start launch stages to pending; the owner
checks the durable bound before any continuation. Physical payload can still
name `worker-launch` if the owner died after native settlement; the count and
exact native START survive that cut. Unknown ADMITTED remains unknown.

Native launch admission and the `worker-launch` aggregate transition now use
one owner state-write CAS/`BEGIN IMMEDIATE` transaction, as approved by the
2026-12-29 review. The last lifecycle gate runs with the existing
operator/lifecycle locks while the aggregate is still pending. A pre-admission
drain preserves that pending execution and an unconsumed manual grant. Once
native admission commits, the existing supervisor closes admission during drain
without spawning; CLOSED settles to pending and a consumed manual grant stays
consumed. Activity and worker endpoints close through the same finally path on
refusal and errors. Native INSERT validates the grant against the pre-transition
authoritative aggregate and exact prior native row before the owner revision
changes. The launch stage, prompt identity and transfer-progress clearance commit
together with that INSERT. Independent readers see valid pending/unused authority
before commit (including rollback) or valid running/ADMITTED authority after it.
An uncertain committed admission is held even without a visible PID. The former
pending+ADMITTED promotion is removed: this contradictory combination is refused,
not repaired on read. Missing native rows are never inferred from arbitrary
running state.

The strict formation trigger remains unchanged: only RETIRED/FAST_EXIT with exact
START/base is eligible. `require_worker_retirement` alone is not formation
authority. No rejected launch is consumed as a failed real checkpoint or a new
execution, preserving TASK-139/245's separation from real failed-WIP and
quota/stall policy. This uses the existing owner normalization/admission model
required by TASK-097/137/209 and the owner-driven continuation precedents.

## Approved manual retry authority and consumption

The actual `retry` route is `submit_retry` → `_submit_operator_command` → owner
`_validate_operator_admission` / `_record_operator_admission` →
`_dispatch_operator_command` → `_retry_owned` / `_retry_locked`.
`_mutable_receipt` and the submission path deduplicate accepted request IDs and
reject fingerprint mismatches. Serialized admission validates the fresh guarded
workflow/resource/retirement proofs and requires an exhausted, current settled
no-start boundary with no active grant and no cancellation or RESET disposition.
It adds a frozen `NoStartDispatch` value to that accepted retry receipt: exact
execution/cycle, generation, prior attempt and launch key, START and one
preallocated distinct native `launch_id`. The receipt's existing ticket, method,
fingerprint and acceptance remain part of the authority. Ordinary historical or
force-retry receipts are not grants. No new table, schema, counter, consumed flag
or grant journal is introduced. This is narrowly retained immutable admission
evidence in the existing opaque receipt aggregate, not a general receipt redesign.

`worker_attempt.no_start_eligibility` derives the same decision for planning,
owner dispatch and the native transaction. It selects only an exact current open
cycle/latest execution and matching latest settled attempt, and verifies that the
preallocated launch key has no native row. A second distinct request while that
grant awaits dispatch is refused; duplicate same-ID delivery returns the original
ACK. An in-memory command only wakes ordinary planning. Reopen discovers the
persisted grant and repeats the existing independent admission proofs. A changed
control head alone is never permission. Stale/superseded tickets, invalid
descendant evidence, unsafe workspaces, lifecycle drain, cancellation and RESET
priority retain their respective barriers.

The owner state-write path begins the existing `BEGIN IMMEDIATE` transaction;
`admit_attempt` reuses that connection and transaction, verifies the
current owner revision, reads the committed receipt/state and exact latest native
attempt, and validates dispatch eligibility and the preallocated launch key before
INSERT. Existing SQL custody/cycle/attempt constraints remain in force. The unique
immutable `worker_attempt.launch_id` row is the only consumption witness. Commit
precedes supervisor invocation. Rollback before commit leaves the grant available;
an uncertain committed ADMITTED outcome is held and never re-invoked. A new proved
rejection immediately returns to HOLD. An intentional new request may authorize
one more launch at that new exact settled boundary. CLOSED cannot reuse a manual
grant or replenish the automatic bound. Queued RESET's fresh execution uses these
same receipts, derivation and transaction without changing its disposition.

The focused admission cut regressions reopen real SQLite before the transaction,
after native INSERT while uncommitted, after rollback and after commit for first,
automatic and explicit manual dispatch. Concurrent independent readers assert the
old valid state while the writer owns the transaction. Reviewed advanced-product
installation has its own owner/reopen regression with real installation and
pending-only transfer progress; the four real-service auto-resume variants cover
same-base, advanced, conflict and lost-confirmation scheduling paths. Queued RESET
also reopens at pretransaction, INSERT/rollback and committed cuts with its exact
queued operation preserved; zero-delta retains its separate focused regressions.
The postcommit
real-service crash fixture retains exact ADMITTED authority, unknown HOLD, zero
worker invocations and no report/formation. It asserts exact failed stop and
internal-host restart receipts and nonzero daemon exits for unproved worker
retirement. Teardown is controlled locally, without weakening the
shared lifecycle harness.

**TASK-085/D004 CLI limitation:** `ipc_client.request(..., mutable=True)` retries
one ambiguous delivery with the same generated request ID. The normal CLI
`_retry_daemon` neither retains nor exposes that ID after both attempts fail; its
uncertain-outcome diagnostic tells the operator to inspect status. A later CLI
invocation generates a different ID and is a new intention, not recovery of the
lost ACK. Same-ID recovery is supported and tested at IPC/owner level; end-to-end
CLI lost-ACK recovery is not claimed. Normal CLI syntax is unchanged. Wider
ordinary ACK/dispatch/lost-ID and queue work remains with TASK-085/D004. Force
retry's independent captured-leader requirements are unchanged. TASK-139/245
still receive no failed checkpoint, synthetic WorkerClaim or quota inference.

## Evidence and reproducibility

### Historical Phase-1 findings

Admission product was `4fb4dd7493448ee62b31eb6654a8f1093d1e2fbe`, fresh schema
23. Earlier schema-21 audit coordinates were leads, not proof. The accepted
investigation used disposable real Git/SQLite owner fixtures, real delegated
Linux cgroups and a nonexistent spawn cwd (actual Popen initialization failure).
No provider request or operator resource was used.

| Historical cut | Observed defect before this correction |
| --- | --- |
| Before native rejection settlement | ADMITTED / worker-launch, no report; reopen held unknown outcome. Lost no-start observation could not be reconstructed. |
| After settlement, before aggregate save | LAUNCH_FAILED / worker-launch; reopen projected pending and admitted a second same-execution key. Rejection then attempted one write-tree and one real formation INSERT, refused by SQL. |
| After aggregate post-worker save | LAUNCH_FAILED / post-worker; retry validation accepted it, process-loss normalization recorded failure and admitted a different execution. |
| Uninterrupted rejection | LAUNCH_FAILED / checkpointing and synthetic no-process report without WorkerClaim. One write-tree and one rejected formation INSERT; reopen repeated both. Binary untracked WIP survived. |

These were deterministic interruption/reopen experiments, not power-loss
measurements, formatter/hook execution proof or reproduction of a full hosted
service incident. The obsolete defect-expectation tests have been replaced by
positive safety regressions; the historical measurements above remain evidence.

### Current regression boundaries

`tests/test_launch_policy_evidence.py` exercises uninterrupted and physical-reopen
ordinary owner cuts before/after settlement, before next admission and after
durable HOLD. Real SQLite authorization callbacks count **formation INSERT
attempts**, not just retained rows. Owner Git instrumentation counts write-tree;
report construction fails the fixture if reached. Checks include exact original
execution/generation/START, tracked and binary untracked WIP, immutable Blackboard
note contents, no new execution, no failed-execution classification, no report
publication, two distinct launches at most, repeated reopen, CLOSED not consuming
the bound and cancellation. Unknown or cancelled boundaries remain ineligible
for a no-start retry grant.
The live CLOSED/drain path retains START just as physical reopen does. The
ordinary success regression follows a first rejection with a real inert worker,
both uninterrupted and after reopen: that worker observes retained tracked and
untracked WIP, and its real report/checkpoint belongs to the original execution
and generation. Only that actual started attempt becomes formation-eligible.

`tests/test_ticket_reset.py::test_queued_reset_no_start_uses_owner_bound` uses the
real RESET admission/disposition/requeue route and repeats the no-start cuts for
the fresh admission, with zero formation INSERTs, write-tree or synthetic report,
unchanged fresh execution/generation/START and retained WIP/operation identity.
The existing successful retry-to-real-fast-worker regression proves normal
queued RESET continuation after one rejection and after an exhausted HOLD's
accepted manual retry, with physical reopen before dispatch.

`tests/test_no_start_retry.py` adds real control-remote advancement while exhausted,
cancelled or blocked by changed workspace HEAD, current workflow attribution,
superseded ticket refusal even with an accepted grant awaiting proofs, real retry
IPC candidates/admission/duplicate/conflicting/concurrent-distinct requests,
receipt-before-ACK and receipt-before-dispatch reopen, and native admission interruption before insert,
after insert/before commit and after commit. SQL traces establish receipt checks
and INSERT inside the same transaction. Wrong launch/revision, consumed grant,
cancellation and CLOSED cuts refuse another invocation. Repeated intentional
retry after another rejection receives a new exact grant. The real inert worker
cohort also continues after manual exhaustion with original execution, generation,
START, tracked/untracked WIP and Blackboard contents.

Focused commands (exact results are delivered in the worker's structured report):

```sh
./dev test -q --tb=short tests/test_launch_policy_evidence.py tests/test_no_start_retry.py tests/test_ticket_reset.py::test_queued_reset_no_start_uses_owner_bound tests/test_ticket_reset.py::test_reset_launch_failure_retries_pending_fresh_admission tests/test_ticket_reset.py::test_queued_uncertain_launch_holds_same_operation_after_restart
./dev test -q --tb=short tests/test_worker_attempt_store.py tests/test_worker_supervisor.py tests/test_worker_retirement.py
./dev lint
```

Real cgroup tests explicitly skip if delegation is unavailable; a skip is not
kernel-boundary proof. Final cumulative whitespace/conflict checking covers the
whole assignment. Hosted exact-checkpoint CI and integration remain outside this
worker's claim; local regressions do not close D003 or the epic.
