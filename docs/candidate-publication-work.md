# Immutable candidate publication — implementation boundary

`ServiceEngine` publishes
immutable candidates through its actual owner state-write lock and revision CAS.
Normal/restart publication, committed source attribution, immediate G3 delivery,
same-base REWORK and DONE/RESET/DROP/abandonment candidate retirement use native
relations. The
mutable work-branch/ACK producer, upstream-slot readers and transfer predecessor-push
producer are removed. Candidate effect tests, actual owner lifecycle regressions
and the cost comparison below cover different proof boundaries; none substitutes
for independent project validation on the exact reviewed checkpoint.

## Implemented native boundary

Fresh schema 13 retains `candidate`, `execution_source` and `cycle_discard` alongside
the existing
admission, custody, report/review and delivery relations. Older databases refuse;
there is no importer, historical row synthesis, or state conversion.
The cutover refuses provisional schema 10 as well: its resource-operation journal
could still contain mutable publication obligations. No decoder ignores those
obligations and then admits a new candidate operation.

| Relation/field | Meaning and writer | Reader/retention |
| --- | --- | --- |
| `candidate.creating_execution`, `checkpoint`, `ref` | Exact H and globally nonreassigned identity; ref is `refs/heads/devlegate/candidate/<ticket>/<creating-execution>` | `CheckpointCandidate`; immutable even after closure/release |
| `absent_before_create` | Explicit eligible absent precondition and create intent, inserted with the creator's association under owner revision CAS before push | Recovery can settle an exact expected ref only after this intent exists |
| `confirmed` | Actual exact remote create result observed and committed | Later absence/replacement is contradiction; no creation replay after confirmation |
| `retirement_kind`, `retirement_control` | Operation-specific authorization, committed before conditional expected-H deletion | Unknown/foreign refs hold; authorization is immutable and retained |
| `absent` | Observed exact absence after authorized retirement | Replay only observes absence; a later occupant cannot be deleted |
| `execution_source.execution_id`, `checkpoint`, `effective_base` | Distinct execution's exact H/A association | Immutable, including same-SHA attempts; not a report or review verdict |
| `candidate_execution` | Retained candidate attribution, independent of the current workspace/execution | FK binds exact H; indexed open-cycle consumers prevent retirement |
| `product_ref`, `product_tip` | Alternative actual canonical product reachability observation | No pretend candidate identity or push; subsequent observations never overwrite the admitted tip |
| `validation_execution` | Exact retained review publication offered for reuse assessment | FK plus exact checkpoint/base/source relation checks; policy assessment is still required |
| `cycle_discard.cycle_id`, `execution_id`, `kind`, `authority` | Exact operation closes the latest cycle under the existing owner CAS; kind is RESET, DROP or abandonment, authority is its committed requeue/terminal commit or immutable DROP disposition blob | Immutable, conflict-replacement-safe attribution; not a delivery or review verdict |

The candidate's configured endpoint comes from its creator's immutable
`resource_intent`/`resource_admission`, without copying endpoint lists into a
progress document. Current fetch and push endpoints must each be exactly that
one admitted endpoint. Git validates the generated branch name before any intent.

`SQLiteRuntimeStore.advance_candidate` uses the existing `_replace` transaction
and owner revision CAS. Creating the candidate and its source association is
atomic; a deferred composite FK requires the creator's source to name its own
candidate and exact H, not merely an existing execution ID. Admission also refuses
a creator already bound to a product or reused source, including conflict-mode
inserts. SQL rejects
reassignment, regression, conflict replacement (including `INSERT OR REPLACE`
with ordinary recursive-trigger settings), and deletion of retained identities.
Open creator/consumer cycles block retirement. Every closed creator/consumer cycle
must have either completed native delivery or its exact native discard disposition.
The retirement kind/control must match an actual disposition of an associated
cycle, rather than inventing DONE to close a discard. Mixed outcomes are supported.
That final
delivery can name a different candidate or a product-reachable source; it does
not assert that an intermediate rejected H was itself integrated.
Reset/DROP/abandonment disposition and
non-cycle source dependencies must be proved by their actual operation owner.

`CheckpointCandidate` receives the owner's lock assertion and scalar commit
callback. It does not create another owner or journal. Its effect algorithm is:

1. Prove admitted checkpoint provenance independently of local worktree lifetime.
2. Observe the exact remote ref. Before intent, *any* occupancy, including H,
   refuses adoption; unavailable observation is not absence.
3. Prove local reachability before a create; commit intent and association.
4. Push only H with an exact absence lease, then observe the actual remote result.
5. On restart, an exact ref with committed intent can settle without another push
   or the original workspace. A pending absent create still needs its local root.
6. Confirmed candidates are observed, never recreated. Retired ones cannot publish.
7. Retirement resolves a pending create intent by actual observation: an expected
   H confirms the lost result before retirement, absence cancels an unexecuted
   intent without creation, and foreign/UNKNOWN holds. Confirmed disappearance
   before retirement authorization remains a contradiction.
8. Retirement proves consumer completion, records exact authorization, deletes only
   with an H lease, then observes absence before local settlement. Authorization
   of an unexecuted intent is followed by another absence observation; it never
   permits deleting a later occupant, even at H. Recovery shares this boundary
   and never deletes an occupant after settled absence. Cancellation retains
   `confirmed=0`, rather than inventing a creation result.

Reuse requires current exact candidate availability, retained exact publication
attribution and an independent policy callback; equal SHA is insufficient.
Product-source association similarly requires policy assessment and fresh remote
A→H, A→P and H→P proof, with Git replacement objects disabled. Tracking refs are
not canonical observations. Neither case publishes another report or decision.

## Connected production paths

- `_retain_candidate_progress` asserts repository ownership, holds the existing
  state-write lock, checks the exact persisted coordinator, and advances native
  source/intent/confirmation/retirement using the observed revision. Failed or
  ambiguous writes fence further owner writes until restart.
- `_publish_checkpoint_report` proves exact admission, generation, worker start,
  worker retirement and checkpoint receipt. Before create it additionally proves
  the clean current local source. Replay of a committed create intent observes
  and settles the remote result without requiring the disposable checkout.
- Reports retain the existing v1 schema with two optional scalar locator fields,
   `publication_remote` (credential-free admitted endpoint) and `publication_ref` (ordinary
  candidate or canonical product ref). H and A remain `workspace_head` and
  `code_base_head`; `execution_branch` remains the local work address. New live
  publication/read paths bind this locator to `execution_source`; historical
   report parsing neither adds fields nor synthesizes native authority.
   A credential-bearing URL cannot be represented in a new committed locator:
   publication refuses it without echoing credentials. Actual Git authority stays
   bound to the admitted endpoint; no alternate display endpoint is guessed.
   Normal and restart review publication require exact native attribution and a
   matching locator before control mutation and immediately before the push.
   Report-only transfer/failure evidence does not claim a review source.
- Exact canonical H reachability uses a product locator without a candidate push.
  An unchanged same-base REWORK can bind the prior confirmed candidate and exact
  review publication as validation attribution. It still publishes a separate
  report for its own admission. Neither source availability nor reused attribution
  asserts project validation success: the reviewer assesses actual SHA/evidence
   under the existing policy.
   Product availability uses the same admitted fetch/push endpoint checks and
   no-replacement-object A/H ancestry proof at association and review-effect
   boundaries. Changed product-ref configuration, unknown ancestry and contradictory
   product observations refuse a new effect; historical source reads retain their
   original locator. Exact canonical DONE acknowledgement remains independent.
   Ordinary REWORK after a product-only source can publish a new immutable
   candidate at the unchanged H, supplying a stable validation ref without an
   empty commit. The existing CI job also permits manual dispatch on a selected
   retained candidate ref; it runs the identical suite and lint. Coverage publication
   remains restricted to push on default/release branches. Availability, dispatch
   and reuse coordinates are never validation verdicts. The independent reviewer
   must verify actual SHA and required results before acceptance. Hosted dispatch
   availability depends on the workflow being present on the default branch;
   no hosted dispatch or monitoring is performed by the runtime.
- G3 retains checkpoint/worker proofs and observes the candidate afresh before
  a new product effect. Already-canonical H and canonical DONE acknowledgement
  remain independent of missing disposable source availability. Optional cleanup
  contradiction cannot undo completed delivery.
- DONE cleanup enumerates native candidate associations of the exact cycle,
  including intermediates. Existing dependency and canonical-product proofs
  precede native retirement authorization and leased deletion. Lost delete result
  re-enters the actual cleanup proof and settles absence without another delete.
   Open cycles remain SQL blockers; closed mixed DONE/discard cycles require their
   actual independent settlements.
   DONE and discard skip legitimately retained native consumers before remote IO.
   Their cleanup observations distinguish `retained` from `absent` and `blocked`;
   deferred abandonment replay does not release already-released local custody.
- RESET preflights candidate contradictions before local disposal, preserves its
  independent execution pin, and atomically records native discard with exact
  requeue closure. A durable `releasing-candidates` stage settles conditional
  retirement before fresh execution activation, including lost deletion/local ACK.
  A stopped settled checkpoint may cancel an unexecuted create or observe and
  retire its lost result. Checkpointing with an unsettled local effect still holds.
- DROP keeps its operation-specific disposition blob and independently receipted
  checkpoint pin. It retires only local workspace/ref custody, closes the exact
  cycle with that immutable disposition, then conditionally retires candidates.
  Candidate contradictions are screened at admission, before the mutable request
  receipt; an already-observed contradiction is a refusal, not an uncertain effect.
  A bounded native query resumes unfinished DROP candidate effects after an idle
  restart; completed disposal cannot delete a later occupant or touch a fresh
  execution's resources.
- Abandonment records native discard with verified terminal publication, then
  advances candidate cleanup independently of terminal success and local/pin
  cleanup. Mutable remote work refs are foreign observations only: admission or
  cleanup holds without adopting/deleting them. Independent reconciliation pins
  retain their exact generation/worker/publication and conditional-delete proofs.
  The existing abandonment remote-authority policy gates both candidate deletion
  and independent remote pin deletion, including idle restart replay. Manual or
  invalid policy retains the candidate without authorizing retirement; an explicit
  correction to leased authority can finish the same exact terminal subject.
- `ReworkTransfer.require_source` checks the exact retained report/candidate as
  well as independent local source, worker-retirement and source-pin proofs.
  Installed transfer C remains an installation fact, not a review candidate.
  Installation no longer pushes a mutable upstream predecessor.
- Resource operation journals accept only worker/checkpoint/force-checkpoint
  effects. The old publication/predecessor receipt reader chain and ACK pin
  namespace are removed. Resource authorization has no upstream-slot columns or
  predecessor-remote projections. Configured remote endpoints, local custody,
  source pins and worker/checkpoint evidence remain independent.
- Cleanup output lists the owned worktree and local ref, without a synthetic
  upstream slot. Fresh foreign work-branch screening is separate from candidate
  availability and never grants deletion ownership. The shared remote observer
  also serves canonical product/control and independently published source pins;
  it does not project an execution publication head.
- Deferred discard replay covers RESET, DROP and abandonment. Native unsettled
  consumers and owner-held operation tickets are excluded before the 100-row
  bound. Legitimate retention does not block the original discard's completion;
  settled absence does not become recurring idle remote proof work. Unknown or
  conflicting effects selected for retirement still report a hold.
- Retained abandonment local cleanup has its own replay selection after operation
  consumers finish, independently of whether a candidate deletion settles on that
  pass. This covers no-candidate cycles and restart after committed absence but
  before the cleanup projection refresh. It reuses the historical terminal
  authorization and exact local receipts; it neither manufactures absence nor
  releases already-released custody. Blocked contradictions still require explicit
  retry. REWORK retention derives the source ticket from its admitted previous
  execution: neither REWORK provenance nor transfer progress has a `ticket_id`
  column. The same operation-ticket set gates bounded selection and effects.
  The mixed RESET/DONE owner regression admits an independent exact source through
  the owner transaction boundary while the creator's review is retained. RESET
  releases the creator's custody without deleting the shared candidate; after
  the review barrier is removed the independent execution publishes its own
  immutable report/locator and reaches exact DONE. A committed-absence restart
  cut finishes local cleanup with the original authorization. This proves native
  association and real terminal effects, not concurrent scheduler admission: the
  normal serial review barrier still refuses earlier independent publication.
  Additional real owner regressions publish a failed independent consumer before
  abandonment, retain the shared candidate after creator custody release, then
  RESET that stale failed consumer. Restart refreshes abandonment cleanup even
  though RESET already settled candidate absence. DROP/DONE instead disposes the
  independent lifecycle-blocked consumer first, retains the creator's review
  source until exact DONE, and proves DROP's separate inspection pin remains
  readable after candidate release. No test bypasses the serial review barrier,
  stale retry refusal or independent local source/worker/custody proofs.
- DONE cleanup cohorts resume candidate retirement before releasing the last
  local ref/custody root, including after immediate cleanup lost a deletion or
  settlement acknowledgement. A prior exact retirement authorization remains
  authoritative across mixed terminal dispositions; settled candidate absence is
  skipped rather than reprobed as a new remote obligation.
- Read-only source export uses exact independently receipted local objects or
  committed report history. It can capture an exact published candidate after
  disposable workspace/ref removal without asserting a fresh remote observation.
  Missing commit/tree objects still refuse; no historical association is created.

## Historical admitted producer/consumer audit

This table is the pre-cutover inventory. Its producer/receipt rows are historical;
the connected replacements above supersede them.

| Existing authority/effect | Actual production path | Necessary replacement |
| --- | --- | --- |
| Mutable execution upstream plus atomic generation ACK | `abandonment_refs.publish_checkpoint` called by `runtime._publish_execution_branch`; local ACK pin and two remote refspecs | Candidate relation/create-only branch; remove ACK pin/intents/results and publication WAL only after all consumers switch |
| Upstream slot and predecessor fields | `resource_intent.upstream_ref`, `prior_upstream`; `ResourceBinding` projections `remote_ref`, `prior_remote`; coordinator `execution_remote_head` | Separate local work address/custody from source availability; remove mutable slot authority with its real consumers |
| Remote receipt chain | `ResourceBinding.latest_remote`, `_remote_authority`, `require_publication_predecessor`, handoff/unlaunched-install checks, `prove` | Independent checkpoint/worker/custody proof plus exact candidate/product association; no recursive predecessor remote proof |
| Publication normal/restart advancement | `runtime._require_checkpoint_authority`, `recovery_publication_proved`; `recovery_workflow.recover_checkpoint_publication`, `recover_lifecycle_report` | Same native intent/confirmation authority at normal and restart cuts; allow independently available H without disposable workspace when safe |
| Transfer predecessor push | `TransferTransaction._prepare` → `install_transfer` → `publish_predecessor` → `save_installed`; `ReworkTransfer.require_source`, `advance_stale`; `ActiveTransfer` source checks/admission | Remove pre-worker mutable remote replacement and `predecessor-publication` receipts; keep source/target proofs and independent installation custody |
| Report/control/review selection | `ExecutionReport`, `execution_provenance`, `runtime._report_publication_facts`, `_published_report`, accepted report selection | Emit an explicit committed candidate/product locator and bind it to `execution_source` and actual report publication; no SQLite-only discovery or historical synthesis |
| G3 candidate availability | `runtime._integrate_accepted` reads checkpoint/publication receipts and freshly probes `report.execution_branch` before a new product push; `_prove_published_product_checkpoint` separately proves product inclusion for cleanup | Keep exact A/H/P, fresh independent source availability before new product effect, and canonical-DONE ACK independence |
| Cleanup/terminal effects | `_retire_integrated_workspace`, `_retire_execution_refs`, `_assert_cleanup_has_no_execution_dependency`, `_revalidate_cleanup_retirement`, `_retire_drop_workspace`; `clean_reset.retire_ticket_generation`; abandonment admission/disposal | Candidate consumer-driven authorization/retirement distinct from worktree and local-ref retirement; finish exact pending effects before releasing custody |
| Inspection/export | `tools/ticket_source.resolve` local custody/report-only route; runtime revision namespace/report selection and independent inspection | Retained exact candidate/product locator without mutable workspace fallback; truthful historical unavailability |
| Indirect operational consumers | Resource proof previews, startup/state validation, retry/reconciliation selection, cleanup cohorts, status plans and drain | Consume one replacement authority; preserve existing human/structured rendering semantics |

### Independently retained mechanisms

- Local work ref/worktree naming, worker admission and custody remain independent.
  Checkpoint formation and hooks/signing policy are not candidate effects.
- `TransferTransaction` pins its source H before retiring the source checkout.
  `ImplementationTransfer` reads A/H/B through canonical object-store alternates;
  those alternates do **not** pin objects against GC. Its import, exact installed
  C, source-retired flag, worker retirement and release tombstone must survive the
  remote authority substitution. Review candidate immutability cannot replace them.
- Active reconciliation and reportless/unlaunched installed transfers can have
  required source H/C with no review candidate. Keep their specifically owned
  source pins and independent pin-publication receipts until their consumers finish.
- RESET/DROP/abandonment execution pins have their own disposition/source readers;
  they are not generation ACKs. Their retirement must be decided by those actual
  readers, not by namespace-wide deletion or ACCEPT alone.
- Immutable report/artifact/review publication, exact native delivery, local
  expected-old deletion, actual occupancy and dirty/ignored-WIP checks remain
  independent. Candidate availability cannot authorize resource disposal.
- Active-cycle revision inspection needs the appropriate intermediate roots.
  Terminal product ancestry can retain sufficient endpoints after exact DONE;
  it does not prove availability of every older intermediate source.

Advanced-base reconciliation, cleanup cohort replay, mixed terminal consumers,
reopening and independent source export/inspection have connected real-owner
regressions. Local workspace formation remains the existing independent boundary.

## Validation evidence and limits

The candidate boundary regression file exercises real bare-remote Git effects and real
SQLite admissions/CAS/constraints. It is intentionally a boundary test, **not**
proof of actual worker admission/retirement, owner IPC, committed report integrity,
service transfer/rework, or complete lifecycle integration. Callback substitutions
in that file do not claim those independent proofs.

`tests/test_candidate_owner.py` additionally runs real ordinary owner admission,
worker retirement/checkpoint, committed report publication, restart, exact G3 and
DONE cleanup. Its worker result is supplied by the fixture; SQLite, Git and owner
CAS/effect operations are real. It covers candidate and H=A locators, exact lost
create/confirmation cuts with missing disposable checkout, same-H REWORK reuse
with distinct publication/validation attribution, intermediate-candidate release,
missing candidate versus product no-op, and lost delete settlement through the
actual DONE cleanup proof. Focused command outcomes are in the worker report.
The owner regressions also exercise advanced-base active transfer with a
report-only original source and its independent retained pin, plus lost candidate
create settlement before product-drift reconciliation and a resumed successor.
Pre-intent same-H, foreign and UNKNOWN observations refuse before native writes.
Owner regressions now also cover the review-effect gate for missing/mismatched
locators and missing native attribution, changed fetch/push/product configuration,
real contradictory/unknown product ancestry, product-only REWORK validation refs,
RESET create/delete/ACK cuts and WIP preservation, and actual reviewed-candidate
abandonment. DROP uses the actual owner/SQLite/Git restart regressions, including
local-resource cuts and candidate-delete response loss. The real-service CLI
regression exercises DROP over IPC, restart and fresh execution admission.
Obsolete workspace tests for mutable predecessor values, ACK pair matching and
ACK-pin intents are retired. Their current replacements exercise create-only
candidate leases, exact pending intent/result settlement, native SQL identity
constraints, actual checkpoint/worker proofs and foreign-source containment.
Owner cleanup projection tests with withheld native eligibility do not claim to
admit a real mixed-disposition consumer; the separate real owner cases above
provide that proof. Existing snapshot and local retirement/WIP regressions retain
their own current admission, custody and conditional-ref boundaries.

Reproduce the candidate boundary and existing native relation checks with:

```sh
./dev test -q --basetemp=/tmp/opencode/candidate-effect-final tests/test_checkpoint_candidate.py
./dev test -q --basetemp=/tmp/opencode/candidate-store-final tests/test_runtime_store.py
./dev lint
```

The initial candidate boundary run passed 22 cases, including exact lost-create
and lost-delete cuts, absent/pre-intent/foreign/UNKNOWN observations, create lease
rejection, confirmed disappearance/replacement, distinct same-SHA candidates,
reuse attribution and H=A/forward-product no-push. Subsequent cases extend rollback,
retention, policy refusal, tracking-ref rewind and post-release identity coverage.
The existing runtime-store file passed all 64 cases after the fresh schema change.
Final command outcomes belong to the structured worker report.

Rework adds direct fresh-schema tests for prior product/reused creator sources,
`INSERT`, `INSERT OR IGNORE` and `INSERT OR REPLACE`, exact creator H/association
and deferred orphan rollback. Multi-execution native delivery tests cover changed
final H, product-reachable final H=A, retained independent inspection and a reused
open cycle. Real bare-remote retirement cuts cover unexecuted and lost-result
create intents, RESET/abandonment authorization, foreign/UNKNOWN observations and
same-H occupancy after cancellation. These remain relation/effect-boundary tests;
the callback proofs are not substitutes for the separate owner/CLI lifecycle
regressions above. Mixed delivered/discarded native consumer cycles and immutable
discard `INSERT OR REPLACE` refusal are checked independently at the SQL boundary.

`.github/workflows/ci.yaml` has a branch-push `check` job with only `badges`
excluded. It checks out recursive submodules and runs the configured coverage
suite plus Ruff. Candidate branches match this trigger; the separate coverage
publication job remains limited to default/release branch pushes. Manual dispatch
runs the same job on a retained candidate ref; it does not waive validation or
enable coverage publication on that candidate. GitHub only exposes this trigger
after the workflow containing it is present on the default branch. Dispatch is
not successful validation: the reviewer still assesses the completed required
job on the exact reviewed SHA. Runtime never dispatches CI. The disposable
candidate regression verifies ordinary `ls-remote` branch visibility. No hosted
CI run was requested, invoked or monitored.

### Forced-stop and watcher lifecycle regressions

The IPC publication fixture runs a real changed worker checkpoint against a bare
remote. Its post-receive barrier is the candidate branch creation itself, after
native create intent and worker retirement. The test owner admits graceful then
forced stop while Git is outstanding, injects uncertain candidate observation,
and checks the durable publishing stage and lifecycle receipt. Restart confirms
the same native candidate/source and committed report locator without another
candidate push or worker launch. Mutable work and publication ACK refs must be
absent. A disposable service process reports exceptions over a pipe; client
assertions stay on the test owner. Barrier release and bounded exact-process
join/terminate/kill run even on client, missing-effect and cleanup failures.
The adjacent scheduler-Git fixture uses the same bounded harness.

Multistage CLI recovery waits allow 30 seconds for exact delivery followed by a
distinct dependent execution, or transfer installation followed by successor
worker/checkpoint/lifecycle publication. Their predicates still require the real
final effect; a deadline is not a successful settlement. Startup assertions stay
inside service teardown protection. When backgrounding local coverage, preserve
normal signal dispositions: plain `nohup` can pass ignored SIGINT to subprocesses,
invalidating both log-follower interruption and worker graceful-signal assertions.
That invocation artifact does not justify changing their expected signal results.

The former stop watcher waited indefinitely on a caller-owned event, including
when polling returned through an IPC lifecycle request or raised without setting
that event. That was a production invocation-lifetime leak, not just a fixture
thread: both ordinary events and the host's `ShutdownIntent` used that path.
The polling context now owns a separate finished event and joins its watcher on
every exit; its bounded event waits leave legitimate live service waits intact.
Regressions cover signal-event, lifecycle and exceptional exits without setting
the caller's event merely to retire the watcher.

Retired publication references in current tests assert absence or construct
foreign remote work refs to prove refusal. Local work-ref assertions still prove
workspace/custody safety. Transfer, reconciliation and discard pins retain their
independent source/inspection consumers; they are not candidate aliases or ACKs.
CLI identity tests validate missing and malformed current fields and contradictory
worker attribution. Worker-retirement tests observe the committed report locator
and exact native candidate, preserving containment, sentinel and original-claim
checks rather than assuming a remote workspace branch.

The CI check job retains its complete coverage/test selection, triggers and badge
restrictions. Verbose node IDs, 120-second faulthandler diagnostics and slow-test
durations identify a stalled boundary. Its 60-minute job timeout gives headroom
over the previously observed approximately 26-minute hosted run while bounding
failure substantially below the platform's six-hour default.

The [disposable owner comparison](candidate-protocol-costs.md) now measures actual
BASE/replacement publication, H=A, reuse, advanced-base transfer, exact delivery,
retirement and lost-delete replay. It includes indirect Git launches, trace2 child
events, SQLite reads/transactions/row effects and ref/metadata inventories. It
distinguishes changed effects and remaining unmeasured consumer workloads; no
whole-protocol speedup or end-to-end acceptance is claimed. Existing log-follow
cadence and bounded-reader contracts have not been changed.
