# D004: bounded IPC admission and recovery decision map

**2026-12-30 · Bounded replacement implemented.**
The runtime now uses a common in-memory waiting collection and exact request
index in owner claim, RESET worker polling, expiry, wake/sleep, stall deferral,
shutdown and request inspection. Scheduler activity alone no longer refuses a
queued mutation. Ordinary CLI retry selection and explicit retry submit the
owner-published expected execution, cycle and resource generation; the owner
checks that binding during validation and again before recording admission.
The ordinary coordinator lock no longer covers validation, Git or receipt writes.
The native state-write boundary still serializes admitted effects with force
interruption writes; force closes ingress before waiting for that settlement.
Fresh DROP disposition creation and forced-retry formation admission recheck the
lifecycle gate at their native authority boundaries. Existing DROP intent and
formation settlement keep their own authority. Fresh RESET observes its exact plan
outside the writer lock, then checks lifecycle eligibility and unchanged runtime
authority/revision at native admission. Prior-cycle reopening preparation checks
fresh lifecycle eligibility at each independent effect boundary; an already
committed RESET retains its original settlement/reopen authority. Cleanup stages
its original cohort outside the writer gate and gates each freshly validated
target, retaining the existing cohort/result and independent resource proofs.
An uncertain native write still holds further effects and grants no supervisor
signal permission.
Forced contenders register independently of the short owner gate and precede
uncommitted graceful contenders; the first serialized eligible force commits the
canonical lifecycle identity. Committed intent is not replaced retroactively.
Same-action force escalates that identity; opposing action refuses. RESET owner
polling selects only RESET ahead of ordinary FIFO work. Local affected-cohort
validation includes real CLI/Unix IPC, disposable Git/SQLite, direct/internal
lifecycle and opt-in real systemd escalation; these are exercised cuts, not a
guarantee that every owner operation finishes within the admission budget.

Approved queue policy: **8 distinct unclaimed intents**, **8 simultaneous waiter
attachments per intent**, and an original **5-second monotonic wait-to-claim
deadline** that joining/retransmission never renews. The mutable client defaults
to a seven-second response budget per delivery; read-only calls retain two
seconds. Neither is a completion guarantee. A claimed request without committed
evidence reports unknown when its wait ends. A single automatic retransmission
is marked existing-evidence-only: it can join or return retained evidence, but
cannot create a new queued intent, including in a replacement instance. Missing
evidence remains unknown. Settled process-local results are bounded to one full
8-by-8 attachment cohort; they are not durable authority or indefinite retention.
RESET keeps detached transport aliases indexed through canonical settlement,
including after the original claim deadline. Each intent retains at most eight
distinct transport identities as well as eight simultaneous waiters; a new alias
beyond that bound refuses, while an existing ID still joins its exact intent.
The separate forced lifecycle ingress, per-domain authority, RESET destination,
no-start launch grant and schema retain their existing authority policies.

Implemented checks also live in `tests/test_ipc_waiting.py`,
`tests/test_ipc_coordination_evidence.py`, `tests/test_request_inspection.py`,
`tests/test_ipc_client.py` and `tests/test_reset_admission_gate.py`: bounded
queue/attachment saturation, exact-ID collision,
FIFO/RESET selection, serialized expiry/claim, listed CLI retry waiting during a
held iteration, selected committed receipt lookup over real IPC while
the owner lock is held, SQLite reopen, missing/malformed evidence, CLI loss of
one or both admission response frames, and ambiguity followed by refusal.
The RESET gate cuts hold pre-native lineage observation on both ordinary owner
and live-worker polling routes while real IPC force stop/restart closes ingress;
they require no new RESET intent/disposal, exact force result and native worker
retirement. A separate postcommit cut preserves the same RESET through force,
physical SQLite reopen and settlement. Claimed alias detachment through the
original deadline retains collision detection and never queues a second intent.
The lost-frame owner test freezes ordinary receipt-before-dispatch and does not
claim that a worker was launched. The executable matrix at the end maps the
implemented replacement's acceptance boundaries to maintained regressions.

## Rebaseline and scope

Source inspected: admitted product `de5a797e54dee88c0cb9328c1d78c06269f9baf1`,
`SQLiteRuntimeStore.schema_version = 23` (`runtime_store.py:935`). The earlier
schema-21 audit coordinates are historical leads. The external deep-audit plan,
UX-006 register and TASK-239/213 design documents are not present in the visible
checkout; no claim is made to have reviewed their contents. The injected approved
nonblocking-coordinator direction is used, and the actual lifecycle path and
topology tests were inspected and exercised. The visible lifecycle ledger is
`tests/RECOVERY_MATRIX.md`, supplemented by `docs/RECOVERY_CONTRACT.md`,
`docs/ARCHITECTURE.md:298–315` and `docs/launch-policy-proposal.md`.

The ledger's broad worker-launch and mutable-receipt rows need the **specific**
no-start exception documented in the launch proposal: settled no-start can
continue under its native bound, and an exact immutable manual grant can survive
reopen. Neither exception makes arbitrary historical receipts dispatch authority.
This document adjudicates D004 and the reported transient retry refusal, rather
than refreshing every ledger row or reopening other audit defects.

**Conclusion:** a bounded coordination implementation and narrowly scoped request
identity/observation work are justified. A generic recovery engine, durable command
queue, new table or blanket automatic repair is not justified by this evidence.

## Research baseline producer/consumer and lifetime map (historical)

All source paths below are under `src/devlegate/`; spans refer to the rebaseline.

| Actual route | Admission and ACK | Dispatch, lifetime and reopen authority |
| --- | --- | --- |
| `retry`, ordinary failed execution | `runtime.py:1190–1200, 2140–2183, 2342–2441`: validate fresh eligibility, write accepted receipt, then ACK `{accepted, ticket_id}` | `11487–11494, 13764–13825`: `_retry_owned` / `_retry_locked` runs an iteration, potentially the entire worker session and publication. Active-command ownership remains until it returns. A plain receipt deduplicates ACK only; a crash before dispatch does **not** replay that command. |
| `retry`, retained reconciliation | Same route; sets `retry_authorized` alongside receipt, clears only matching manual hold | Dispatch only wakes ordinary planning. The retained operation's state/proofs, not the receipt alone, drive continuation. |
| `retry`, exact no-start HOLD | Fresh native eligibility, generation and retirement proofs create immutable `NoStartDispatch` in accepted receipt | Dispatch wakes planner; exact unique native launch row consumes the grant atomically with launch state. Reopen may discover this specific grant. See launch proposal; unchanged. |
| `retry --force` | `_force_retry_transition`, `1726–1859`, performs control sync, exact retirement, formation and pin work **before** its final authorization/receipt save | Later `_retry_owned(..., True)` runs an iteration. Native formation and `force_retry_authorization` have their own proof/reopen contracts; accepted receipt alone is not general effect permission. Force retry is an ordinary mutation, not forced lifecycle. |
| `drop` | `1202–1212, 2184–2186, 2343–2344`: `_drop_owned` executes before accepted receipt is written | Dispatch is a no-op. An error/loss can therefore follow drop effects without a mutable receipt. The exact drop disposition, pin and retirement facts own recovery, not request absence. |
| `reconcile-authorize-product` | `1245–1259, 2187–2189`: fresh plan; reservation and planned transfer progress saved with receipt | Dispatch wakes existing transfer planner. Persisted exact transfer authorization/progress owns resumption. |
| `reconcile-resolve` | `1228–1243, 2190–2209, 2402–2413`: candidate path/content fingerprint, fresh product proof; exact confirmation persisted with receipt | Dispatch wakes planner. Revalidation/application belongs to existing transfer protocol; confirmation is not permission for another candidate. |
| `reconcile-control` | `1261–1271, 2210–2216`: exact from/to validation, then ordinary receipt | Dispatch calls `_reconcile_control_owned` (`14018–14032`) / `recovery_transactions.reconcile_control_lineage`. A receipt alone neither proves control checkout changed nor authorizes replay after restart. |
| `abandonment-recover` | `1214–1226, 2124–2129`: exact execution/head/terminate validation, then receipt | `_recover_abandonment_owned`, `12425–12507`, repeats validation, then records recovery/retirement or a replacement publication. Receipt-before-dispatch cut is not itself a durable recovery intent. Existing abandonment state/effect proofs govern reopen. |
| `cleanup-workspaces` **apply** | `1273–1290, 2636–2669`: receipt captures bounded cohort, then sweep and result save **inside admission**, before response | No separate dispatch. Completed result is replayed; receipt without result is conservatively readmitted against its original cohort (`1471–1479`). Each actual deletion retains independent custody/lease/dependency proofs. Dry-run and `workspace-ls` use independent observation, not mutable queue. |
| `reset` | `1396–1401, 2620–2628`: `ticket_reset.admit` commits exact operation or returns already-fresh; bypasses ordinary mutable receipt | `ticket_reset.py:560–573` polls the waiting slot on the worker owner thread. Can admit during scheduler/retry-owned worker. Same-ticket active intent is coalesced by domain, including after reopen; operation state drives retirement/disposition/requeue. `ticket_reset.py:552–557` is its durable admission. It is not complete when ACKed. |
| `stop`, `restart`, graceful or forced | `ipc_server.py:170–186` → host callback `daemon.py:147–177` → `runtime.request_lifecycle:874–901`; separate lifecycle path, not ordinary slot | Canonical process-local lifecycle ID; same action coalesces, opposing accepted action refuses. Force records interruption before signal permission. Host later proves retirement and publishes exact lifecycle outcome (`daemon.py:179–279`). Restart readiness is separately completed by replacement. |

The research baseline had **one waiting slot**, one active ordinary command and a
scheduler flag (`runtime.py:800–818`). `_submit_operator_command:1433–1554`
rejects ordinary commands whenever `_scheduler_active`, or an incompatible
pending/active command exists. RESET can occupy the slot during an active
retry-owned worker. Same ID plus fingerprint coalesces; RESET additionally
coalesces equal intent with different transport IDs.

`_claim_owner_work:2713–2726` chooses the waiting command before a new scheduler
iteration. `_run_polling:11509–11704` claims, admits, publishes admission event,
dispatches, releases active ownership, refreshes observation, then waits.
`_wait_for_service_event:11781–11795` clears and rechecks the pending slot before
sleep to avoid a lost wake. Worker polling services **RESET only**, not arbitrary
ordinary requests. A common queue cannot turn that poll into nested retry,
cleanup or control mutation while a worker's owner stack is active.

Slow ordinary scheduler occupancy includes control/product synchronization,
workspace preparation/transfer, worker supervision, checkpoint/formation,
publication and observation. It is not bounded by the nominal polling interval.
Some have safe return/check boundaries; a held Git subprocess or a live worker
may not yield an ordinary mutation boundary within the admission deadline.
These are coordination waits; a matching live worker, active RESET/disposition,
changed execution or incompatible publication is a **domain conflict** to refuse
after fresh owner validation, not an excuse to retry another candidate.

### Locks and lifecycle evidence

`_admit_operator_command:2608–2697` holds `_operator_command_lock` throughout
validation, recording and cleanup sweep. `request_lifecycle` takes that lock
before `_lifecycle_lock`, and force then takes `_state_write_lock`. Thus slow
validation, SQLite contention, forced-retry Git/formation and cleanup can delay
even force admission. The nominal one-second admission wait does not bound
time waiting for that lock after event timeout. Launch admission also takes
operator/lifecycle locks around generation proof and atomic native/state commit
(`runtime.py:5456–5481`); preserve that atomicity when narrowing lock scope.

By contrast, the separate lifecycle path can admit force while scheduler Git or
a worker is active. It must not be replaced just to put all commands in one
physical FIFO. Force arriving at checkpoint/publication cannot reclassify that
already admitted effect (`923–931`). A successful force ACK commits applicable
interruption and, **only for stop**, the execution-scoped manual-retry barrier
(`959–970`) before abort permission. A failed/uncertain state save grants none.

`lifecycle_receipt.py:21–59` writes the exact instance/request file **first**, then
the latest state-key view, with separate fsync/replace operations. A reader can
see exact completion while latest still shows handoff; the restart topology test
explicitly accounts for this. Neither view is the ordinary mutable receipt.
There is no durable lifecycle `accepted` file: ACK is live-instance admission;
completed/retired/handoff/failed outcomes come from the host's retirement and
replacement paths. Owner lock release and manager/process proofs remain separate.

At the research baseline, ordinary refusals and unknown outcomes shared `application_error`
(`ipc_server.py:666–671`); `ipc_client.py:130–136` marks them application errors
without an uncertainty flag. Implement distinct structured reason/outcome codes
at this existing error boundary. Never infer retryability by matching a generic
busy string: it covers scheduler contention, incompatible work and cancelled
commands, and an application message can itself describe an unknown admission.

## Historical research evidence (before replacement)

All resources were disposable test Git repositories, SQLite databases and local
Unix sockets. No installed owner or provider was contacted. Times are local
samples, not service latency guarantees or attribution of the Arch incident.

| Experiment and reproducible node | Actual observation | Proof limit |
| --- | --- | --- |
| `test_ipc_coordination_evidence.py::test_listed_failed_retry_during_ordinary_iteration` | A real failed-execution fixture was owner-published as a candidate. With ordinary iteration held on an Event, actual interactive `cli.main` over real IPC returned the reported busy/non-admission in **0.037 s**, zero new receipts/dispatches, no waiting command. After release, another selection succeeded: exactly one receipt and dispatch for T-1. | CLI entrypoint is in-process; Unix transport, owner handoff, Git and SQLite are real. Failure supervisor and final dispatch are inert doubles; this is not spawn/containment proof, nor proof of the live incident's branch. |
| `test_ipc_owner.py::test_timeout_waiting_for_owner_lock_returns_committed_admission[validation/receipt]` | Force request over real IPC did not finish during a deliberate 0.1 s hold of ordinary validation/receipt. After release force completed in **0.162 / 0.102 s**; original ordinary receipt survived reopen and duplicate ACK. | Controlled owner-lock barriers; no held live worker in this test. Confirms lock dependency, not an unbounded production stall. |
| `test_ipc_owner.py::test_force_admitted_during_scheduler_git_but_cannot_finish_before_git` | Graceful plus force admitted in **0.003 s** while real scheduler Git was held; authority remained until Git returned. | Real Git/input barrier, not arbitrary preemption or remote effect cancellation. |
| `test_cli_topology.py::test_real_cli_force_stop_escalates_existing_graceful_lifecycle[direct/internal]` | Held inert workers: force admission **0.961 / 0.104 s**, owner exit **2.835 / 1.414 s**; canonical graceful ID retained, exact interrupted execution/manual hold and completed outcome asserted. | Independent CLI/service/worker processes, actual local containment. No real systemd-manager variant was run. |
| `test_cli_topology.py::test_real_cli_force_restart_escalates_existing_graceful_lifecycle` | Real CLI force restart escalated graceful restart with active inert worker, retained canonical ID, observed replacement/completion and old worker absence. | Existing internal-host topology; not queued ordinary work plus competing lifecycle in one combined scenario. |
| `test_ipc_owner.py::test_unclaimed_timeout_cancels_queue`, `::test_claimed_timeout_before_owner_admission_is_unknown` | Unclaimed timeout removes slot and creates no receipt; claimed timeout reports unknown even before receipt exists. | Direct owner coordination boundaries, not socket-deadline proof. |
| `test_ipc_owner.py::test_retry_request_receipt_coalesces_duplicates_and_survives_restart` | Same ID returns ACK without another dispatch; fingerprint mismatch and competing ID refuse; reopened same receipt does not enqueue. | Dispatch is held inert double. |
| `test_ipc_client.py::test_mutable_ambiguous_delivery_replays_same_request_identity`, `::test_mutable_transport_failure_is_uncertain_and_not_replayed` | Lost first response yields one identical-ID/payload retransmission; exhausted/unanswered transport remains uncertain. | Controlled real socket peers, not durable owner effect proof. Despite the second test's historical name, current client may attempt a second transport delivery. |

The ordinary receipt-before-dispatch reopen regression in
`tests/test_ipc_coordination_evidence.py` additionally freezes that cut: an
ordinary accepted receipt, without `no_start_dispatch`, returns the same ACK
after physical SQLite reopen without putting any command in the waiting collection.
It protects the distinction from the exact no-start grant. Its final validation
result is recorded with the commands in the worker report.

The 2026-12-28 report establishes two candidate displays, generic status-1 exit,
first busy refusal, then success, with no reported restart. It does **not** prove
quota exhaustion, scheduler branch, active-command conflict, or a stale candidate.
The historical reproduction demonstrated one sufficient mechanism. The same
message also occurred on cancellation and Git observation errors; source alone
cannot attribute the original event. TASK-245 owns failure classification.

## Historical failure-mode / decision matrix

This matrix records the research baseline, not the implemented queue behavior.
O = exercised above; S = source-established; U = exact incident cut unknown.
Recommendations name the existing owner and required proof, not another engine.

| Cut / observation | Current behavior | Safe decision / missing behavior / bounded owner recommendation |
| --- | --- | --- |
| Listed failed candidate; ordinary owner iteration active (O/U) | Immediate definite non-admission; operator repeats selection | Common admission coordinator should retain **the exact selected intent** for a bounded wait and revalidate at next safe boundary. No receipt/worker before admission. On expiry return a precise never-claimed refusal. |
| Read-only status/candidates while owner busy (O/S) | Published facts/progress remain independently readable; candidate is not a lease | Preserve TASK-194/206/212 independence. Add attributed waiting/claimed/admitted state to existing progress/inspect surfaces; never turn its freshness into authority. |
| Stale candidate: ticket moved, execution superseded, generation changed (S) | Fresh eligibility checks can refuse, but ordinary retry payload/candidate carry only ticket identity | Queue delay increases this risk: bind expected execution/cycle/generation before enqueue and compare at claim/commit. Refuse with expected/observed safe IDs and missing proof; never silently retry newest failure. FRAME/RECEIPTS interface prerequisite. |
| Incompatible in-flight ordinary operation (O/S) | Generic busy now, active lifetime may span full worker | Waiting may expire; fresh validation must still refuse active worker, RESET, disposition or incompatible exact operation. Report domain conflict separately from scheduler wait. No expanded eligibility. |
| Unclaimed timeout/cancel/disconnect (O/S) | Timeout cancels slot; mutable socket disconnect is not currently propagated as queue cancellation | Coordinator must atomically remove an unclaimed entry and settle all waiters. Definitive non-admission requires winning that claim race; disconnect alone does not prove it. |
| Claimed, validation/receipt underway; ACK missing (O/S) | Unknown response or delayed lock wait; transport retransmits once with same ID | Join/query same intent only. If commit/effects uncertain, HOLD and inspect exact operation. No automatic replay with a new ID, even if a later busy/drain error is definite for that later delivery. |
| Accepted ordinary retry receipt, crash before dispatch (O/S) | Duplicate returns ACK after reopen but does not dispatch | Admission is known; delivery may be missing. Expose that limitation. TASK-139 / RECEIPTS must define any specific durable continuation permission before promising guaranteed delivery. Do not copy no-start grant semantics onto ordinary receipts. |
| Accepted domain intent, known effect or pending exact effect (S) | RESET, transfer, no-start, cleanup and native effect protocols have their own recovery | Observe first; use their existing owner, immutable operation and effect proofs. The queue only coordinates admission, not recovery. An ACK is not worker-start, checkpoint, Git publication or completion proof. |
| Lost CLI request ID after two ambiguous deliveries (S) | `ipc_client.request:44–74` generates ID; `_retry_daemon:278–343` neither prints nor retains it | CLI/inspection gap: expose the ID and exact intent before send, support **read-only recovery** below. Missing receipt/old status is not proof of no effect (drop/force-retry pre-receipt effects particularly). |
| Graceful drain; ordinary command unadmitted (O/S) | New commands refuse; pending slot eventually rejects on shutdown or admission | Lifecycle class must atomically close admission and settle all unclaimed waiters; replacement never inherits queue. New operator authorization required after restart. |
| Force during worker or scheduler Git (O) | Existing distinct lifecycle path escalates; Git may still delay retirement | Retain path, exact canonical receipt, manual-hold distinction and independent containment proof. Queue ordering alone must not regress it. |
| Force during long ordinary admission (O/S) | Blocked behind operator lock, even before ordinary receipt exists | Narrow coordinator lock; split observation/planning from final commit/effect gates. Force closes new admission ahead of uncommitted ordinary work. An already admitted noninterruptible atomic effect settles at its existing proof boundary; no arbitrary interruption. |
| Competing lifecycle actions (S; partial O via existing tests) | First accepted action wins; same action canonicalizes, opposing refuses | Preserve first **admitted** action; prioritize forced contenders before unadmitted graceful/reset/ordinary work. Same-action force escalates graceful drain; opposing force does not silently change a committed restart to stop or vice versa. |
| Intentional operator HOLD / missing independent proof (S) | Manual stop hold, unknown launch/retirement, unsafe ownership or divergence stays blocked | Show execution/generation, expected vs observed evidence and safe observe/explicit action. No automatic retry of uncertain worker creation or forced-stop hold. TASK-167 owns resource disposition, observation tasks own attribution. |

FRESH is a newly admitted implementation cycle/execution; RESUME is the existing
policy's new attempt continuing eligible failed/interrupted WIP; REWORK requires
the exact reviewed source/feedback binding. Reopen of the same operation or a
transport retransmission is none of these. Same-operation effect replay uses its
original authority. Exact no-start retries retain execution and START under the
approved native bound. An intentional new ordinary retry uses a **new request ID**
after fresh eligibility; it does not recover the lost ACK of the old one.

## Approved bounded replacement contract

### 1. Bounded waiting and exact identity

Replace the single slot with a bounded in-memory waiting collection, an ID index,
and the existing single active-owner claim. Keep the existing wake event and
single repository mutation owner. This is not a persistent queue, a worker pool
or a second transition algorithm. Approved initial limits: **8 distinct waiting
ordinary/RESET intents**, **5 seconds monotonic wait-to-claim deadline**.
Coalesced waiters do not consume another intent slot; separately cap waiter attachments (8 per
intent) to avoid unbounded handlers on one ID. Full capacity refuses immediately
with `queue_full/not_admitted`; no eviction and no selection substitution.
These are approved policy constants, not measured optimum values.

Identity: runtime state key + originating live instance + request ID + immutable
method/payload fingerprint, including ticket and expected execution/cycle/resource
generation where applicable; force, from/to and candidate digest remain semantic
fields. The originating instance binds ephemeral queue lifetime, not durable
effect permission. Same ID/equal fingerprint joins pending/claimed result, or
returns retained accepted evidence; same ID/different fingerprint refuses before
effects. Different ordinary IDs are distinct intentions, even for the same ticket.
Keep RESET's current domain-level same-ticket operation coalescing; transport-ID
coalescing does not replace `ticket_reset.admit`'s fresh operation checks.

Current retry candidates lack execution identity (`ipc_client.py:147–172`) and
current retry mutation is ticket-only (`ipc_server.py:187–212`). Therefore a
ticket-only queue implementation cannot meet exact selected-execution binding.
Extend the existing candidate/explicit-retry observation and mutation contract
together: capture expected execution/cycle/generation from owner-published evidence,
then require fresh owner comparison. Explicit `retry T` must resolve that same
bound observation before queueing too. An initializing/unknown binding refuses;
no fallback to whichever execution is current at eventual admission. Preserve
no-start native admission/grant fields and transaction unchanged.

### 2. Classes, ordering and worker-safe boundaries

1. **Forced lifecycle:** stop/restart force, separate existing lifecycle ingress;
   independent of ordinary capacity. Before ordinary owner claim or a new graceful
   lifecycle commitment, service pending forced lifecycle first. Among conflicting
   forced contenders, first serialized eligible intent wins; same action coalesces
   to canonical ID, opposing action refuses. Already admitted lifecycle action wins
   against later opposing action, irrespective of force. A same-action force
   promotes an admitted graceful drain, including while worker runs.
2. **Graceful lifecycle:** existing separate path, closes ordinary admission and
   begins drain before queued RESET/ordinary work. Same/opposing action behavior
   remains canonicalize/refuse. Simultaneous contenders linearize at the short
   lifecycle gate; priority never retroactively undoes an admitted action.
3. **RESET:** priority over unclaimed ordinary entries, still a distinct domain
   operation with its existing live-worker owner-poll opportunity. No new force
   flag. Already committed ordinary/domain effects are not undone by priority.
4. **Ordinary mutation:** FIFO among eligible unclaimed entries; do not skip a
   stale request by retargeting it. Revalidate then reject stale/conflicting work
   and proceed to the next entry. No nested ordinary admission in worker polling.

Before starting another scheduler iteration, drain eligible waiting admissions
using the same owner, with lifecycle checks between commands. A command whose
dispatch owns a worker session keeps existing ownership; later ordinary work can
wait only until deadline. RESET can be selected by worker poll even if ordinary
entries arrived first. A queue wake is not an interrupt of an in-progress Git
command; safe yield points are existing return/check boundaries, not arbitrary
exceptions into effects. No promise that every scheduler activity yields in 5 s.

### 3. Outcome, deadline and cancellation contract

| State / race winner | Required result |
| --- | --- |
| Queued, not owner-claimed | Volatile waiting only; **never** return durable `accepted`. Report deadline and origin if progress is observed. |
| Deadline/cancel wins before claim | Under the same short lock mark terminal not-admitted, remove index/entry, notify every waiter. A later owner cannot claim it. Disconnect cancels the waiter; remove intent if no waiters remain and still unclaimed. |
| Claim wins first | Do not remove command or infer non-admission on socket timeout/disconnect. Publish claimed state; if no authoritative result within response budget, return `outcome_unknown` with exact identity and read-only recovery action. |
| Validation refuses before effect/receipt | Precise not-admitted reason, expected/observed IDs and missing proof; no receipt or dispatch. Be conservative where validation itself has domain effects (RESET reopen preparation): use domain evidence rather than assuming all pre-receipt errors are effect-free. |
| Durable owner admission commits | Publish accepted evidence only after commit; dispatch/completion remain separately attributed. Do not acknowledge mere claim. |
| Recording/effect result uncertain | Unknown/HOLD; never assert rejection because receipt is absent or response lost. Existing uncertain-write refusal remains. |
| Lifecycle close / service replacement | Settle all unclaimed entries as draining/not-admitted and clear them before endpoint teardown/exec. Claimed work settles by existing authority/effect contract. No unadmitted command survives into replacement. |

Use the **original intent's absolute deadline**, not a fresh deadline for every
transport retransmission or joined waiter. Per-client transport timeout remains
bounded (currently 2 s per attempt); do not silently turn two deliveries into an
unbounded wait. Cancellation is a race-checked observation, not a rollback API.
After claim, the response may be uncertain even if the client deadline expires
before receipt commit. If two deliveries differ in their responses, the aggregate
client result must retain an earlier uncertain admission unless exact same-intent
evidence resolves it; a later drain/collision response cannot erase that uncertainty.

### 4. Contention and force escalation without a rewrite

The coordinator lock protects enqueue/index/claim/cancel/finish and short admission
gates only. Do **not** hold it over Git, validation, cleanup, worker wait or response
I/O. Owner validation remains on the repository owner thread; stage plans outside
the lock, then compare lifecycle epoch, expected execution/resource binding and
state revision at the final gate. On change, re-observe or refuse; a stale plan is
not permission. Use existing state-write lock and SQLite CAS for committed writes;
do not make an IPC handler a second repository owner.

Retain the lifecycle ingress: publish a pending force/drain gate under its short
lock so unrelated queued ordinary commands cannot overtake it. Force durable
interruption uses the existing serialized state-write path and exact current
execution, then grants supervisor abort permission. Pending force is **not** a
force ACK. If state contention lasts beyond response budget, report uncertain or
still unadmitted according to claim, not success. Do not hold lifecycle lock while
waiting for ordinary validation; do not invert state → lifecycle/queue lock order.

The implementation must split long `_record_operator_admission` cases rather
than merely replacing the slot container: drop/forced retry have pre-receipt
effects; cleanup currently includes the whole sweep. Preserve each domain's
existing native intent/effect admission before any side effect and retain its
completion semantics. At an admitted noninterruptible native effect, allow exact
settlement; gate the **next** fresh effect and worker launch behind drain. Force
is not permission to kill a Git atomic effect, erase its evidence, or relabel
checkpoint/publication. Move expensive launch proof outside the short gate only
with final binding/revision verification; retain atomic native launch + aggregate
commit and unique no-start grant consumption. FRAME must provide this boundary
if the owner cannot currently express a safely staged plan.

This preserves the working path demonstrated by the worker/Git topology tests,
while addressing the measured ordinary-admission lock obstruction. It does not
claim all database commits or external effects have hard subsecond completion.

### 5. CLI lost-ID and actionable read-only evidence (implemented portion)

The CLI creates the request ID before submitting a mutation and emits it and
`devlegate inspect service --request-id R` to stderr before send. Machine stdout
keeps its existing result shape. A fresh ordinary mutation remains a new intent;
there are no retry flags that turn mutation into recovery inspection.

`inspect service --request-id R` performs one read-only IPC lookup. If IPC is
unavailable, the CLI reads the existing SQLite store directly without creating
an owner or initializing the database. `SQLiteRuntimeStore.observe_request_receipt`
projects only the selected committed receipt's method, ticket, optional execution,
revision and admission certainty. It does not expose the receipt map, grant token,
cohort, prompts or credentials. The existing aggregate representation is retained;
this is not a new receipt store or a RECEIPTS optimization.

Live queued/claimed/admitted/error progress is sampled separately, attributed to
the live instance. It reports unavailable rather than waiting behind the long
baseline operator lock. `samples_atomic: false` is explicit. Missing, malformed
or unavailable receipt evidence is unknown, including after reopen; an absent
receipt cannot disprove drop/forced-retry pre-receipt effects. A committed ordinary
receipt proves admission, not dispatch, completion or a reopen dispatch grant.
Inspection never enqueues, replays or dispatches. Native no-start/RESET/cleanup
proof projections remain separate unfinished work; the current lookup does not
infer their completion from an ordinary receipt.

An earlier ambiguous delivery survives a later transport failure or definite
application refusal. A successful same-ID response can resolve the lost response;
an owner-reported `outcome_unknown` is surfaced as uncertain without automatic
resubmission. Diagnostics retain the ID and the read-only next action. Request IDs
are bounded to 1..256 ASCII letters/digits/underscore/hyphen/dot and validated
before transport/effects; CLI-generated IDs remain random hexadecimal tokens.

If the ID was genuinely never retained, current `status` and `inspect execution`
can identify known worker/domain effects but cannot uniquely recover a request
from a ticket name or generic exit code. Receipt-by-ticket matching is not a
safe replay algorithm. Report that limitation; preserve HOLD if admission/effect
is uncertain. An intentional new retry is appropriate only after fresh eligibility
and evidence resolve the old operation, or after a proved never-admitted refusal.
Do not silently recover an old uncertain command across a new service instance.

## Implemented replacement and separate policies

The bounded IPC coordinator owns queue/claim/deadline/cancel/wake,
short lock scopes, lifecycle arbitration and exact retry binding above.
Keep persistence and domain transition algorithms with their existing owners.

* **FRAME / TASK-239/213:** the coordinator reuses native owner/effect boundaries
  and exact expected-execution bindings; it is not a parallel engine. Mirrored
  RESET stages remain their own TASK-213 concern. Unrelated frame paging and
  receipt representation optimization are separate policies.
* **RECEIPTS:** commit/ACK/read-only identity attribution and honest unknown states
  are required interfaces. Ordinary at-least-once durable dispatch is **not** a
  queue acceptance criterion. Any new ordinary continuation grant needs separate
  architectural approval and exact consumption proof; existing no-start grant is
  already sufficient and unchanged.
* **TASK-139/245:** ordinary deferred continuation, failed WIP RESUME and quota/stall
  classification remain separate. No inferred limit exhaustion or automatic
  replenishment from status 1. **TASK-167:** resource disposition remains separate.
* **TASK-206/212 and observation owners:** independent attributed read surfaces;
  no new generic diagnose protocol. **TASK-157 / UX-006:** register and reconcile
  human queue/force/lost-ID UX, without duplicating this owner-admission contract.
  The external UX-006 text must be checked by the follow-up owner when accessible.

The `_operator_command` single-slot storage and slot-specific submission refusal
are retired. The common waiting collection serves `ticket_reset.poll_worker`,
stall deferral, shutdown and wait/wake checks together. Scheduler and active-owner
flags exclude concurrent dispatch, rather than rejecting new waiting intents.
RESET uses class-aware owner-poll selection. Immediate scheduler-busy defect
expectations are replaced by bounded wait/expiry and fresh conflict regressions.
Lifecycle receipts, native launch grants, effect journals and separate lifecycle
ingress retain their authority. No migration, journal/table or persistent queue
was introduced.

### Executable acceptance boundaries

The scenarios below specify disposable setups and controlled cuts. The maintained
regressions exercising them are:

* `test_ipc_coordination_evidence.py`: real listed/explicit CLI retry under an
  Event-held scheduler, native inert worker attempt, expiry with no later effect,
  stale/superseded binding and ordinary receipt-before-dispatch reopen.
* `test_ipc_waiting.py`: 8 intents/8 attachments, FIFO, original deadline,
  serialized expiry/cancel/claim, RESET transport aliases, competing lifecycle
  commitment and existing-evidence-only retransmission to a replacement.
* `test_cli_topology.py`: live-worker RESET-only polling, full waiting queue with
  graceful-to-force stop/restart, canonical lifecycle, retirement/owner release,
  replacement readiness and no old queued receipt; real systemd escalation is
  opt-in and was available for local validation.
* `test_ipc_owner.py`, `test_force_retry.py`, `test_daemon_cross_layer.py` and
  `test_workspace_prune.py`: held validation, receipt/state settlement,
  pre-receipt DROP/formation and cleanup gates, including uncertain writes that
  grant no signal permission.
* `test_request_inspection.py`, `test_ipc_client.py`, `test_no_start_retry.py`,
  `test_launch_policy_evidence.py` and `test_ticket_reset.py`: lost response
  frames, exact read-only lookup and SQLite reopen, independent observations,
  native launch transaction cuts and retained per-domain replay boundaries.

| Scenario / existing fixture to extend | Action and deterministic interleaving | Expected proof |
| --- | --- | --- |
| Listed retry, ordinary owner hold (`test_ipc_coordination_evidence`) | Keep real failed fixture/candidate; run real CLI/IPC selection while scheduler Event held; wait for queue-visible barrier, then release before deadline | One exact selected-execution admission/receipt and one inert worker/native attempt; no manual re-entry. Repeat with release after deadline: precise not-admitted and zero later spawn/receipt. |
| Capacity, FIFO, identity, timeout (`test_ipc_owner`) | Hold owner, fill 8 distinct entries, join same ID, mismatch payload, exceed waiter/entry cap; race deadline against claim with two barriers | Full/mismatch precise refusal; one claim per intent, bounded waiters; same-ID does not renew deadline. Claim-before-timeout unknown, timeout-before-claim zero effect. Distinct FIFO admissions still freshly validate conflicts. |
| Stale binding (`test_ipc_owner`, failed retry fixture) | Queue exact E; publish superseding execution/workflow before release | Expected/observed E and missing eligibility shown; no retry of successor, no duplicate execution or stale receipt. Real Git/SQLite boundaries. |
| Worker + ordinary queued + RESET (`test_ticket_reset`, CLI topology) | Hold inert worker, enqueue ordinary command, send RESET over actual CLI/IPC | Worker-owner poll selects RESET without nested ordinary mutation; exact reset operation once; ordinary conflicts/refuses or expires with zero effect. Existing RESET destination unchanged. |
| Worker + queued ordinary + graceful + same-action force (CLI topology) | Hold real inert worker, queue ordinary; start graceful stop/restart, then force before releasing worker | Force independent of ordinary queue capacity/session end; canonical lifecycle ID; unclaimed ordinary entries settle not-admitted, never execute in replacement. Stop only sets exact manual hold; restart does not. Exact receipt, containment absence, owner release and replacement readiness asserted independently. |
| Competing lifecycle (CLI topology) | Barrier before lifecycle commitment, concurrent forced stop/restart plus graceful/reset/ordinary; then repeat opposing force after one graceful action is admitted | Forced pending class wins before lower unadmitted classes; first admitted action canonical; opposing refuses, same force promotes. No two terminal actions, no spurious stop barrier on restart. Assert exact receipt rather than latest-view ordering. |
| Long ordinary admission (`test_timeout_waiting_for_owner_lock_returns_committed_admission`) | Hold validation, receipt commit, forced-retry native effect and cleanup separately; request force through actual IPC/CLI | Precommit observation cannot monopolize queue/lifecycle lock; force closes gate before fresh ordinary admission. Committed atomic effect settles without duplication, subsequent effect gated. State-write uncertainty grants no abort signal. No hard bound asserted for noninterruptible commit. |
| Lost ACK / lost ID (`test_ipc_client`, real owner/CLI fixture) | Drop first and then both response frames after receipt; duplicate same ID during claim; run printed recovery-only CLI command, including after restart and with missing receipt | One receipt/spawn, honest admitted-vs-dispatched output; recovery query never creates missing request or replays accepted ordinary receipt. Earlier ambiguous delivery is not overwritten by later definite drain error. Test receipt-before-dispatch crash separately from post-launch loss. |
| Teardown/restart cut (`test_daemon_lifecycle`, CLI topology) | Hold unclaimed commands, admit lifecycle, drop client, exec/stop/restart owner; reconnect with old request/instance | All old ephemeral entries gone, no delayed mutation; retained receipt only proves what its domain supports. New owner requires fresh explicit authorization for unadmitted work. Read-only status/inspect remains available during held owner and queue saturation. |
| Receipt exceptions (`test_no_start_retry`, `test_ticket_reset`, `test_workspace_prune`) | Duplicate/reopen at receipt-before-dispatch and effect-before-ACK cuts | Ordinary receipt does not dispatch; exact no-start grant consumed once in native/state transaction; RESET operation coalesces; cleanup uses original cohort and exact completion result. No new receipt semantics inferred from the queue. |

Acceptance is these bounded real-boundary regressions, removal of obsolete slot
paths, honest observation/ACK behavior and unchanged independent domain proofs.
There is no remaining evidence-backed need for a generic recovery redesign.
The assigned replacement approves the capacities, five-second deadline and
`inspect service --request-id R` interface. Any independently necessary unsupported
effect/frame boundary still requires a narrow architectural decision, rather than
expanding this into a recovery engine. No operator-resource action is required.
