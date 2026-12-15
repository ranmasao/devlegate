# Logical custody substitution: implementation boundary

Historical generation-custody implementation record through schema 14. See the
[cycle workspace WIP inventory](cycle-workspace-work.md) for the replacement's
current authority, explicit refusals and remaining consumer work.

Historical schema-8 implementation record. Current fact lifetimes and schema are
described in [resource identity](resource-identity.md); worker admission and actual
installation effects no longer reside in the custody row.

Status at that cut: logical custody substitution implemented. The model/boundary table below
preceded implementation. Production preparation, retry, transfer installation and native
resource proof now consume schema-8 logical custody; authorization/admission
alone still grants no currency. The consumer inventory and BASE measurements
below are historical observations of the substitution's starting point. This
document does not authorize installed-instance conversion.

## Implemented substitution and retained boundary

`resource_custody` stores generation, role, installed head, pending candidate
head, observed source-retirement status and a monotonic worker-admission flag.
That independent flag commits before worker-operation WAL publication, so losing
the journal cannot turn a launched transfer into historical launch-absence proof.
It does not replace process identity/outcome/retirement receipts. Addresses/assignment remain
in the existing immutable authorization/admission relations. Fresh claims commit
with owner admission; pending successor claims retain the exact source's current
authority. Source release and successor installation are one conditional SQLite
transaction. Active reservation supersession no longer clears owner progress in
a separate transaction before recording its replacement. Reserved execution
admission requires a settled current installation.

Fresh preparation recognizes untouched, ref-only and exact complete native
materialization cuts. Retry switches logically without any filesystem write.
ResourceBinding no longer writes or reads physical reservations, creation or
handoff receipts, generation markers, witnesses or reflog anchors. Live topology,
safe paths, locks, submodules and independent operation WALs remain. Mutation WAL
entry/settlement and worker retirement/stall recording reject superseded custody.
Historical operation and installed-head reads remain independent of live currency.

Transfer installation uses native pending candidate/source-retired facts, not
scratch inode reservations, special worktree locks or reflog suffixes. Candidate
storage retains exact path/config/alternate/input/head/tree/parent and conflict
observations without persisted physical identities or reflog digests. Native
cherry-pick result identity is checked against its immediate HEAD observation.
Pin intents/results remain for independent reachability/publication obligations;
their hardlink/reflog proof is removed. Reset control binding no longer persists
filesystem identities. Cleanup's unbound matching-path/SHA route now refuses;
source export uses indexed live subjects rather than ordering authorization pages.

Reset, DROP and abandonment have current retirement gates and final relational
release with local settlement. Ordinary ref cleanup retains retiring authority
until remote absence is actually known. Independent historical pins can still
be inspected/disposed under their own admitted exact scope.
Reset also conditionally cancels the exact uninstalled pending successor named
by its bound execution/active transfer in the source's release transaction. A
started installation cannot be cancelled by that path, and candidate files/WIP
are retained. The waiting-REWORK reset regression exercises owner restart after
reset admission, with and without a recorded candidate confirmation, without
using or deleting candidate edits.

The test-only manager `prepare`, `_ensure_branch`, stale-registration repair and
`create_reserved` entry points are retired. Topology-only fixtures create native
Git resources explicitly and grant no custody. Cleanup fixtures use real admitted
and settled generations; chronological report/log fixtures release each prior
claim rather than manufacturing overlapping current admissions. Native refusal,
lease/CAS/occupancy, worker retirement, WIP and source-export regressions remain.

Reset cancellation selects only pending subjects whose exact predecessor is the
reset target, even while another cycle is bound. Cleanup acknowledgement-loss
replay is observational after release: the admitted cohort must still match its
exact subject, all native resources must remain absent and no live subject may
occupy the slot. No new deletion is authorized. Fresh pre-worker classification
and preparation share the same native classifier; materialized observations are
reused within preparation instead of repeating the full topology/status proof.
Abandonment selects live custody before binding report evidence and refuses
unsettled claims even when resources are absent. An older same-head report cannot
select a released generation or hide the current one.

## Supported boundary

One mutation owner per project and no overlapping workers are assumed. Managed
ticket refs and administrative workspaces are reserved for owner operations or
an explicitly authorized operator procedure. Independent administrative
replacement/reassignment, malicious host owners, and mixed-time restores are
outside the supported contract. Detected foreign or contradictory resources
still refuse. Operator product branch/index/worktree independence, published
product drift, read-only inspection, and permitted execution workspace edits
remain supported.

A coherent stopped restore may change device, inode, hardlink topology and
reflogs. It must preserve SQLite/WAL, actual WIP, Git objects/refs, registrations,
and independent operation/process evidence coherently. This is not a promise of
cross-path relocation: project keys and configured absolute resource addresses
remain path-derived. Source export is read-only and cannot repair custody.

## Minimal information model

Keep immutable `resource_intent`, actual `resource_admission`, execution and cycle
relations. Add one native custody subject per authorization, with an exclusive
current/preparing/retiring claim and a separately exclusive pending successor.
Do not add another current pointer to coordinator JSON, cycle latest, or a marker.
Historical authorization is not a live claim.

Required relational facts, before selecting concrete DDL:

* A subject references its exact authorization generation; execution, ticket,
  common directory, path, local ref and upstream endpoint come from that
  authorization. Slot exclusivity must cover both path occupancy and branch
  identity in the common repository, not merely ticket ID.
* A fresh exclusive preparation claim commits in the same owner revision-CAS
  transaction as authorization and ordinary actual admission, before `mkdir`,
  `update-ref`, `worktree add` or submodule materialization. Frozen admission
  observations must be absent; matching foreign resources cannot be adopted.
* A successor claim names its exact resource predecessor (not its chronological
  predecessor or reviewed origin). Reservation and ordinary successor admission
  do not displace the predecessor's current claim. At most one pending successor
  may target the slot; superseding a reservation conditionally retires only that
  pending claim, not the current source.
* A completed installation retains its exact initial installed head, including
  after supersession, for historical unlaunched-install proof. This fact is an
  observed effect, not another current owner. Ordinary creation uses the admitted
  base; retry uses the proved surviving predecessor head. Checkpoint/publication
  results remain their independently journaled effects.
* Retirement retains an exact pending disposition until its required worktree,
  local-ref and upstream effects are observed settled. A local-resource removal
  does not imply upstream release. A historical completed disposition may be
  inspected, but may not authorize removal after a slot is reused.

Use PK/FK/unique constraints and indexed exact generation/slot lookups. A subject
transition must condition on its prior claim and exact pending target in one
`BEGIN IMMEDIATE` transaction against the observed owner revision. Releasing the
source and installing the target are one SQLite transaction. Git/filesystem
effects are not part of that transaction. A lost commit acknowledgement is
classified by rereading the exact subject, never by repeating a marker rewrite.

## Authority and external-effect boundaries

| Cut | Authoritative local fact | Required observation / settlement | Refusal or replay |
| --- | --- | --- | --- |
| Fresh authorized, untouched | Exact exclusive preparation claim plus immutable authorization and actual admission | No path (including symlink), no two-way registration for the path, no branch registration anywhere, direct ref absent, exact upstream absent and known | Foreign preauthorization observation refuses even if unchanged or equal to base |
| Fresh ref-only interruption | Same preparation claim; no materialization settlement yet | Exact direct ref at admitted base; no path or registration anywhere for branch; known expected upstream | Conditional worktree creation may continue; foreign/unknown topology refuses |
| Fresh partial checkout | Same preparation claim | Full two-way registration, correct common directory/branch/HEAD, no locks, complete submodule materialization | Complete admitted postconditions can settle; incomplete or ambiguous checkout is preserved without launch or replacement |
| Fresh materialized before settlement | Same preparation claim | Exact admitted base and native materialization postconditions | Settle the same claim; no reflog, inode or directory receipt needed |
| Ordinary settled/reopen | Current custody subject, actual admission | Current native topology and operation-specific expected head; independent operation WAL | Absence of marker artifacts is immaterial; missing custody is not repaired |
| Retry before switch | Current predecessor plus exact pending successor | Retired predecessor worker, settled source effects, same surviving checkout/ref, exact successor authorization, expected known upstream | Retain staged, unstaged, untracked and ignored content; no workspace scan merely for identity |
| Retry after switch / lost acknowledgement | Exact successor current claim | Successor native topology and initial head / independent later checkpoint facts | Replay successor; predecessor cannot launch, checkpoint, mutate, retire or reclaim identical path/SHA |
| Active transfer reservation | Current source and pending target; target is not actually admitted | Existing source retirement, candidate/conflict/confirmation and pin obligations | Reservation leaves source authority intact; stale/conflicting target CAS rolls back all relational changes |
| Transfer source removal pending | Current source plus exact pending candidate install intent | Clean exact source, retired worker, candidate validation and pins; observe path and all branch registrations absent after removal | Preserve ambiguous surviving checkout; do not install replacement into it |
| Transfer conditional ref update | Same pending install with exact source/candidate/expected-old ref | Native direct ref either expected source or exact candidate; path/registration occupancy must fit admitted stage | Expected-old update, then reobserve; unknown or conflicting ref refuses |
| Transfer materialized before switch | Same pending install | Exact candidate, complete native checkout/submodules, independent source-retirement and candidate proofs | Atomically replace current source with target; do not infer actual execution admission |
| Transfer installed before actual admission | Target current custody; retained reservation is still unadmitted | Exact installed candidate, required publication/pins and launch absence | Only completion links actual admission/cycle/coordinator; no worker before link |
| Cleanup/reset/drop/abandonment pending | Exact current subject plus operation-specific admitted disposition | Exact retired worker, independent report/terminal/discard authority, current occupancy, expected direct ref and known upstream; destructive-safety checks | Ref-only leftovers still require current authority; absence alone cannot authorize release |
| Partial retirement | Same current retiring subject and pending disposition | Per-resource expected/absent postconditions at the admitted stage, no foreign occupancy | Continue observe-first; retain obligation on unavailable upstream or ambiguous removal |
| Retirement settled | Released historical subject, exact completed disposition | All effects required by that disposition observed settled | Does not authorize a later same-ticket slot; zero-delta transfer needs its explicitly authorized predecessor-specific reservation |
| Historical inspection/export | Immutable authorization/admission/publication and independent retained effect evidence | Read only what remains actually available; current checkout only with exact live custody | No directory discovery, marker fallback, report import or authority synthesis; report-only object export remains separate |

## Historical BASE production inventory

This inventory was obtained by reading production callers, not by treating test
fixtures as consumers. It describes the pre-implementation design checkpoint;
the physical dependencies in this table have now been removed.

| Producer / consumer | Current physical dependency | Replacement boundary |
| --- | --- | --- |
| `ResourceBinding.plan` | Rejects distinct `st_dev` for workspace root and Git common directory | Remove hardlink feasibility precondition; retain exact endpoint and prior topology observations |
| `creation_pending`, `prepare`, `_record_creation` | Directory-content scan, `reservation.json`, reflog creation label, hardlink witnesses, admin marker, physical `receipt.json` | Atomic exclusive preparation claim and native conditional effects/postconditions |
| `require_local`, `_observe_local`, `_validate_local_identity`, `require_ref` | Receipt inode/device comparisons, witness target equality, reflog prefix digest/size, marker | Current logical subject followed by native two-way topology, direct-ref/HEAD/common checks and live locks |
| `prepare_handoff` | `handoff-intent.json`, open directory identity, marker unlink/rewrite, duplicate creation receipt | Exact pending successor and atomic predecessor-specific custody switch after retirement and source proof |
| `install_transfer`, `_register_transfer` | `transfer-started.json` source reflog prefix/suffix, physical scratch reservation, witness reflog, generation creation receipt and special lock label | Exact native pending install facts and admitted current postconditions; preserve source WIP protection and candidate/pin policy |
| `require_unlaunched_install` | Historical transfer-started/reservation/creation receipts and witness marker | Historical installed-head/lineage effect plus actual launch-WAL absence and released candidate claim; never today's mutable ref as historical proof |
| `_expected_head`, `transfer_source_absent` | Initial head / generation from physical creation receipt | Relational initial materialization effect plus existing checkpoint effects and exact retirement disposition |
| `_remote_authority`, `prove` | Recursive historical handoff-file chain; exact remote SHA still reported continuity-unknown | Current logical custody and operation-specific expected remote effect; report exact observation under reserved namespace, not absolute ABA continuity |
| `runtime._prepare_execution_workspace`, `recovery_workspace` | Preparation/handoff classification; recovery blocks lost creation receipt | Use exact claim to classify untouched/ref-only/materialized/ambiguous; never launch ambiguous state |
| `TransferTransaction._prepare`, `ticket_reset._retire_unlaunched` | `receipt.json` existence chooses install/retirement branches | Read the exact installed/pending logical subject, not a filename |
| `clean_reset.retire_ticket_generation` | Reads common inode and saved admin path from creation receipt | Current custody plus independently admitted retirement and current native occupancy; retain dirty-discard mount/repository/special-file checks |
| Runtime cleanup, ref retirement, DROP, abandonment and `abandonment_admission` | `require_ref`, `require_local` and worker/remote authority with retained physical proof | Exact current subject at each mutation gate plus existing operation-specific dispositions, pins, CAS/lease and remote observations; settlement releases only required effects |
| `tools/ticket_source.resolve` | Scans authorization pages, uses creation receipt/common inode, orders generation candidates by handoff files/history | Select current/pending custody by indexed lookup; pending refuses, historical report-only export remains independent; preserve source availability and stopped-owner guard |
| `inspection._execution_prompt` | Exact immutable authorization lookup and saved prompt proof, not a current worktree claim | Retain historical subject lookup; do not require live custody for immutable prompt/report/review evidence |

### Obsolete adoption branches are not compatibility requirements

Production `src` callers no longer invoke `ExecutionWorkspaceManager.prepare`:
the actual ordinary path uses `ResourceBinding.prepare`, the reviewed path uses
`ReworkTransfer`, and active reconciliation uses `TransferTransaction`. The old
manager entry point can create/adopt a branch and prune a stale registration
without an admitted generation. Its test-only use does not justify retaining
that alternate preparation protocol. Trace tools and all manager helper callers
before removing helpers shared with bound topology or submodule operations.

`runtime._observe_cleanup_candidate` also has a still-reachable no-generation
branch. With `completed_only=False`, it conditionally checks bindings only when
at least one report has `resource_generation`; otherwise a matching done ticket,
registration and published checkpoint can reach `manager.retire` and ref cleanup
without an exact custody subject. In G2 that branch must refuse unknown resources,
not acquire custody from a matching SHA. Tests such as
`test_done_clean_worktree_retires_without_historical_execution_report` and
`test_done_published_changed_worktree_retires_without_historical_report` manufacture
unbound manager workspaces; adapt the valid cleanup regressions to real admitted
subjects and retire expectations of adoption. Missing reports need not preclude
an independently authorized current retirement, but missing custody does.

The baseline `test_cleanup_eligible_real_git_trace` measurement below reaches
this older unbound cleanup policy. It measures actual production code, but is
not proof that its fixture is an eligible logical-custody subject. Its fixture
must be changed before using it as replacement acceptance evidence or attributing
a before/after cost difference to equivalent guarantees.

Mutation gating also extends beyond `require_local`/`require_ref`:
`begin_operation`, `finish_operation`, worker retirement/stall recording and
effect-directory allocation currently validate immutable authorization or
receipts, not exclusive logical currency. Each future mutation needs its exact
current or narrowly authorized pending-operation role. Historical receipt reads
must remain possible without granting those mutations. Do not blanket-add a
current check to historical lookup/inspection helpers.

## Retained effect evidence and its removal condition

Removing all JSON journals is not this substitution. Their actual obligations are:

| Facts / actual readers | Lifetime and independent reason | Later precise cut |
| --- | --- | --- |
| Worker intent/receipt, `worker-retired.*`, stall evidence; runtime recovery, lifecycle drain, supervisor and handoff | Through execution retirement and historical worker attribution; proves launch admission, exact process/containment binding and retirement independently of resource custody | Replace with the worker/effect owner, preserving launch-before-process and exact retirement cuts; not a current-pointer table |
| Checkpoint / force-checkpoint intents/results; `_expected_head`, publication preconditions, report validation | Until exact checkpoint/report/replay obligations settle; protects failed hooks, lost commit observation and post-worker WIP | G5 candidate formation with all checkpoint consumers |
| Publication/predecessor-publication intents/results; recovery, transfer install, reset/drop/abandonment remote preconditions | Until exact conditional remote effect and dependent lifecycle work settle; distinguishes unavailable observation from absent | G4 immutable candidate publication and release, including remote predecessor consumers; do not retain recursive custody traversal |
| `abandonment_refs` local/remote pin intents/results; transfer, DROP, reset and abandonment | Reachability and exact conditional pin publication/removal; disposition alone cannot establish a pin | G4 pin/publication lifetime substitution with all evidence consumers |
| `ImplementationTransfer` intent, segment outcomes/approvals and release claim; conflict confirmation and source digest | Candidate identity, original conflict, authorized staged tree, changed-candidate refusal and release; these are not installed-workspace custody | Remove persisted inode/device and reflog-continuity fields in G2 while retaining native candidate topology, exact inputs/head/tree/parents and source-resolution authorization. Replace remaining segment journal only with the candidate-formation owner, not a generic state machine |
| Reset retirement stages, DROP disposition, cleanup cohorts and abandonment per-resource receipts | Exact independently admitted destructive scope and partial-effect settlement; some resource effects outlive scheduler exclusivity/cycle closure | Resource-specific operation-owner cut: pending targets, required effects, conditional effects and local settlement together. Diagnostic cleanup churn is separate |
| Lifecycle outcomes and worker containment evidence | Exact owner/worker retirement; service socket disappearance is insufficient | Lifecycle owner cut, independent of filesystem resource continuity |

Same-operation descriptor/mount checks and safe evidence-file reads remain useful
without being durable logical identity. Candidate config/alternate checks,
submodule administration, live Git locks and native two-way registrations remain
independent. Atomic hardlink publication of a complete evidence file is a local
publication algorithm, not a cross-filesystem custody witness; any retained use
must be described accordingly, rather than blanket-replacing `os.link`.

## Historical validation and comparison plan

At the design checkpoint no replacement runtime measurements were available. The prior
authorization comparison is historical and cannot establish G2 savings. Capture
the actual BASE and replacement ordinary creation, same-head WIP retry, transfer
prepare/install/replay, and cleanup routes using the same disposable real owner
fixtures. Exclude repository/schema setup, instrument the injected Git runner,
Python metadata/open/write/fsync operations and SQLite trace callback, and time
the owner orchestration region separately from the worker. Report network calls
separately, C-level SQLite durability limitations, trigger trace duplication and
host/cache variability. Compare artifacts and SQL work as well as elapsed time.

Required proofs include pre-effect SQL visibility, duplicate claims/stale CAS
rollback, real interruption cuts, preserved staged/unstaged/untracked/ignored
WIP, stale predecessor refusal through actual owner routes, pending versus actual
transfer admission, exact partial retirement, honest historical reads, and a
coherent stopped same-path restore without inode/hardlink/reflog preservation.
Distinct workspace/common-directory storage must be exercised if available.
Physical-only namespace-interference tests retire only when the corresponding
production mechanism has been substituted; meaningful foreign topology,
containment, locks, WIP and lifecycle regressions remain.

## Observed BASE effects and costs

Production code was unchanged at the design checkpoint, so these are BASE observations,
not evidence of an implemented substitution. The strict-xfail owner regressions
in `tests/test_resource_binding_owner.py` express the desired native-effect and
restore contract. Remove their local TODO/xfail when the production replacement
satisfies them; do not make current failure the supported contract.

Running these tests with `./dev test -q --runxfail --tb=short` demonstrates:

* `test_logical_preparation_recovers_admitted_native_effects[ref-only]` and
  `[materialized]`: the production owner commits authorization/admission before
  the intercepted real Git effect. On restart it refuses with `creation effect
  is uncertain: receipt missing`. The materialized arm has the exact registered
  worktree and expected HEAD; neither arm launches a recovery worker.
* `test_logical_custody_survives_same_address_coherent_copy`: an actual owner
  execution supplies admission, Git registration, checkpoint, publication and
  worker journal. After retirement, the test adds different staged and unstaged
  tracked bytes, untracked binary content and ignored binary content. A stopped
  copy of the complete disposable fixture preserves its configured paths and
  changes filesystem identity without preserving hardlinks. The test removes
  generation markers, witnesses and the execution-ref reflog. Reopening retains
  the exact SQLite state/admission and WIP, but current `require_local` raises
  `resource directory or registration was replaced`. The worker result is a test
  provider; this does not test actual process-containment restore or a second
  storage device.

A disposable pytest wrapper measured outermost calls of the actual production
`ResourceBinding.prepare`, `prepare_handoff`, `install_transfer` and
`ServiceEngine.cleanup_workspaces` methods, excluding fixture construction. It
wrapped Python `os.stat/lstat/open/mkdir/fsync/link/rename`, `subprocess.run`, and
attached a SQLite trace callback to `SQLiteRuntimeStore._connect` results. A
single-threaded active-region counter ignored nested regions and reported each
method call separately. The wrapper was removed after measurement; reproduction
needs only these hooks, the named test nodes and the current source checkout.

The focused command selected these four existing owner-route nodes with `./dev
test -q -s` (the measurement invocation additionally loaded the temporary plugin):

```text
tests/test_resource_binding_owner.py::test_owner_admission_proof_and_restart_are_read_only
tests/test_control_recovery.py::test_explicit_retry_recovers_agent_running_with_fresh_identity
tests/test_control_workspace.py::test_same_ticket_lineage_reuses_published_branch_for_later_attempt
tests/test_control_workspace.py::test_cleanup_eligible_real_git_trace
```

All four passed in 31.19 seconds including fixture/test work. Relevant measured
method regions (one local sample):

| Actual region | Git | fetch / ls-remote / push | Python lstat / stat / open | mkdir / fsync / link / rename | SQL SELECT / BEGIN / COMMIT | Elapsed ms |
| --- | ---: | --- | --- | --- | --- | ---: |
| Fresh `prepare`, admission/restart owner | 44 | 0 / 0 / 0 | 690 / 43 / 17 | 4 / 18 / 5 / 0 | 12 / 2 / 0 | 399.173 |
| Same-head WIP retry `prepare_handoff` | 70 | 0 / 0 / 0 | 1472 / 96 / 35 | 2 / 17 / 5 / 0 | 54 / 9 / 0 | 463.716 |
| Advanced-base reviewed first `install_transfer` | 381 | 6 / 16 / 0 | 7484 / 539 / 298 | 8 / 24 / 9 / 1 | 288 / 46 / 6 | 1682.936 |
| Same-base reviewed second `install_transfer` | 303 | 5 / 13 / 0 | 5815 / 415 / 314 | 8 / 24 / 9 / 1 | 334 / 54 / 5 | 1523.132 |
| Cleanup eligible preview | 35 | 1 / 3 / 0 | 599 / 30 / 0 | 0 / 0 / 0 / 0 | 1 / 0 / 0 | 131.299 |
| Cleanup eligible apply | 115 | 4 / 12 / 1 | 732 / 122 / 0 | 4 / 0 / 0 / 0 | 12 / 2 / 2 | 547.880 |

These are method-region costs, not total iteration/IPC/worker costs. Install
callbacks perform real owner policy and state work inside the measured method;
its SQL transactions must not be attributed to physical witness writing alone.
The transfer test performs two distinct installations, not interrupted replay.
Cleanup preview and apply are distinct calls in its fixture. Additional no-op
cleanup calls during creation/retry were excluded from this table, not from the
measurement. Another creation in the retry fixture gave the same counters and
410.778 ms; creation in the transfer fixture gave the same counters and
434.158 ms. No speedup is inferred from this timing spread.

Git command counts exclude internal child Git commands. The bare remotes are
local filesystem repositories: fetch/ls-remote/push counts identify remote
observations/effects, not network packets or WAN latency. Python fd-open counts
do not include all `io.open`/buffered-stream opens; fsync counts exclude SQLite's
C-level durability syscalls and Git children. Trace callbacks attach after
connection initialization, omit its preceding pragmas, and count trigger
callback repetition. Read transactions closed by connection disposal need not
emit a COMMIT callback. The first transfer additionally traced 40 PRAGMA and 6
ROLLBACK; the second 49 PRAGMA and 5 ROLLBACK. Cleanup apply traced one INSERT and
one UPDATE. This is measured work in the existing mechanism, not a measurement
of what the proposed relational mechanism would cost.

### Observed replacement method regions (before worker-admission safeguard)

The same method-region instrumentation was applied to the three comparable
creation/retry/transfer nodes above after substitution. The retry node now also
asserts staged/unstaged/untracked/ignored WIP at launch and stale-predecessor
refusal; those assertions run outside the measured handoff region. One local
sample, excluding fixture construction and workers:

| Actual region | Git BASE / replacement | fetch / ls-remote / push replacement | Python lstat / stat / open replacement | mkdir / fsync / link / rename replacement | SQL SELECT / BEGIN / COMMIT BASE → replacement | Elapsed ms BASE → replacement |
| --- | --- | --- | --- | --- | --- | --- |
| Fresh `prepare`, admission/restart owner | 44 / 31 | 0 / 0 / 0 | 239 / 13 / 0 | 2 / 0 / 0 / 0 | 12 / 2 / 0 → 35 / 4 / 1 | 399.173 → 192.916 |
| Same-head WIP retry `prepare_handoff` | 70 / 24 | 0 / 0 / 0 | 358 / 16 / 12 | 1 / 0 / 0 / 0 | 54 / 9 / 0 → 52 / 6 / 1 | 463.716 → 145.790 |
| Advanced-base reviewed first `install_transfer` | 381 / 340 | 5 / 15 / 0 | 5104 / 323 / 225 | 4 / 0 / 0 / 0 | 288 / 46 / 6 → 406 / 44 / 8 | 1682.936 → 1042.380 |
| Same-base reviewed second `install_transfer` | 303 / 264 | 4 / 12 / 0 | 3890 / 241 / 236 | 4 / 0 / 0 / 0 | 334 / 54 / 5 → 424 / 50 / 7 | 1523.132 → 1093.683 |

Reproduction used `./dev test -q -s -p task253_cost` selecting the first three
baseline nodes plus
`tests/test_resource_binding_owner.py::test_done_ack_failure_recovers_exact_cycle_and_reopen_is_fresh[False]`.
All four passed in 35.44 s. The disposable plugin was removed: it installed an
autouse fixture that counted the same Python `os`/Git subprocess operations and
attached a SQLite trace callback after `_connect`; outermost method wrappers
enabled a Counter and timed `perf_counter()` around the three ResourceBinding
methods and `ServiceEngine.cleanup_workspaces`. Nested method regions did not
double count. Missing counter keys were zero. First/second transfer additionally
traced 73/76 PRAGMA and 5/4 ROLLBACK callbacks. Trigger repetitions are counted,
not distinct row updates. C-level SQLite/Git fsyncs and buffered stream opens are
not counted. These are measurements, not estimated savings or latency guarantees.

The owner DONE/reopen node performs real authorized immediate retirement, but
that path is outside `cleanup_workspaces`: its measured calls were no-op inventory
calls (one Git each), not an eligible cleanup cost. The previous unbound cleanup
fixture is not equivalent to current custody eligibility. No before/after cleanup
cost comparison is claimed. Interrupted replay costs, independent workspace/common
storage, byte-write totals and end-to-end orchestration costs remain unmeasured.
The baseline timing spread and the changed SQL/schema/proof obligations preclude
attributing all time differences to physical witness removal alone.

Before the worker-admission safeguard, `git diff --numstat -- src tools` reported 675
added and 644 removed production lines (net +31); retained preparatory changes
contained no production edits, so this is also the cumulative production delta.
This is not yet a smaller total source implementation; the later independent
launch-admission fact adds further relational checks. ResourceBinding removed
237 net lines and the reserved-directory creator is retired, while native schema,
CAS/settlement methods and coupled release gates add code in the store/runtime.
The witness/marker/physical-receipt/reflog replacement and ABA test families in
`test_resource_binding.py` are replaced by native custody/WIP/CAS/refusal tests;
the meaningful filter, lock, topology, submodule and uncertain-operation proofs
remain. Test-only manager preparation and its fixture families were subsequently
retired. No quota or estimated later reduction is counted as a delivered gain.

### Final route observations and cost tradeoffs

The final native-classification and worker-admission code was measured with the
same outermost-region hooks described above: `subprocess.run` Git launches,
Python `os.lstat/stat/open/mkdir/fsync/link/rename`, SQLite trace callbacks attached
after `_connect`, and `perf_counter` around the method. Nested regions were not
double-counted. The disposable pytest plugin was removed after measurement.
Fixture construction, workers and other owner methods outside each region are
excluded. These are local Linux/Python 3.14 measurements with filesystem bare
remotes, not WAN measurements or end-to-end performance guarantees.

| Actual region | Git (fetch / ls-remote / push) | Python lstat / stat / open | mkdir / fsync / link / rename | SQL SELECT / BEGIN / COMMIT | Elapsed ms |
| --- | --- | --- | --- | --- | ---: |
| Ordinary fresh prepare | 32 (0 / 1 / 0) | 249 / 12 / 0 | 2 / 0 / 0 / 0 | 35 / 4 / 1 | 216.973 |
| Same-head WIP retry | 24 (0 / 0 / 0) | 358 / 16 / 12 | 1 / 0 / 0 / 0 | 52 / 6 / 1 | 139.775 |
| Advanced-base transfer install | 340 (5 / 15 / 0) | 5104 / 323 / 225 | 4 / 0 / 0 / 0 | 406 / 44 / 8 | 1397.499 |
| Same-base transfer install | 264 (4 / 12 / 0) | 3890 / 241 / 236 | 4 / 0 / 0 / 0 | 424 / 50 / 7 | 1152.617 |
| Eligible cleanup preview | 60 (1 / 3 / 0) | 952 / 37 / 12 | 0 / 0 / 0 / 0 | 39 / 3 / 0 | 203.815 |
| Eligible cleanup apply | 183 (4 / 12 / 1) | 1692 / 143 / 48 | 6 / 0 / 0 / 0 | 178 / 18 / 4 | 827.369 |
| Cleanup interrupted after worktree removal | 204 (2 / 8 / 0) | 2024 / 116 / 96 | 1 / 0 / 0 / 0 | 177 / 17 / 3 | 595.352 |
| That cohort's restarted ref retirement | 268 (4 / 19 / 1) | 2083 / 191 / 156 | 6 / 0 / 0 / 0 | 336 / 35 / 8 | 1025.791 |
| Cleanup interrupted after final ref release | 343 (4 / 19 / 1) | 3162 / 225 / 184 | 7 / 0 / 0 / 0 | 377 / 39 / 9 | 1308.930 |
| That released cohort's observation-only replay | 8 (0 / 1 / 0) | 36 / 1 / 0 | 0 / 0 / 0 / 0 | 20 / 3 / 0 | 24.747 |

Creation is now 44→32 Git calls rather than the earlier 44→31: planning and
preparation share a sufficient native classifier, including a fresh known-upstream
observation. Retry remains 70→24 and transfer 381→340 / 303→264. Python fsync and
hardlink counts in these regions remain zero; SQLite and Git durability syscalls
are outside those Python counters. SQL work increases on several routes. Cleanup
preview/apply is 35→60 / 115→183 compared with the recorded BASE route. Its
replacement fixture now admits and settles real custody and proves worker and
report effects; BASE's fixture was unbound. This is a comparison of actual route
costs, **not an equivalent-authority microbenchmark or a cleanup speedup claim**.
No authorized BASE cleanup or BASE interrupted-replay sample was recorded, so
their equivalent-authority deltas remain unknown. No private history or installed
instance was used to manufacture a missing sample.

Additional interrupted `install_transfer` samples (interrupted region → resumed
region) used `test_rework_effect_replay[retire-after]`, `[register-after]` and
`[custody-after]`: respectively 169→188, 277→77 and 350→21 Git calls;
260/29/3→260/32/5, 402/47/6→118/14/2 and 490/58/8→40/4/0 SQL
SELECT/BEGIN/COMMIT; 637.216→577.313, 1685.129→345.764 and
1414.533→43.466 ms. Each region had zero Python fsync/link/rename. The tests
verify the actual fault fired and each conditional resource effect occurs only
once after its successful cut. These are different source fixtures from the
ordinary transfer measurement, not a claimed replay speedup against BASE.

Fresh materialized-before-settlement replay reuses its native observation instead
of repeating the full proof: 27 Git calls, including one ls-remote, 35/4/1 SQL
SELECT/BEGIN/COMMIT and 138.123 ms. A ref-only replay measured 33 Git calls and
211.093 ms; its interrupted create region measured 8 calls and 44.576 ms. No
creation/handoff/physical reservation file is written in these regions. The
remaining file effects are independently owned worker/checkpoint/publication/pin
journals outside fresh preparation, and candidate effects in the transfer owner.

Measurement commands used `PYTHONPATH=src:. ./dev test -q -s -p custody_cost` with
the previously named ordinary retry/transfer and eligible-cleanup nodes, both
`test_interrupted_apply_resumes_only_its_durable_cohort` arms, both
`test_logical_preparation_recovers_admitted_native_effects` arms, and the three
rework effect nodes above. The two successful invocations completed 7 and 4
tests. The plugin simply wraps the named methods with an active Counter, the
listed Python functions, and a connection trace callback; the instrumentation
and exclusions above specify its reproduction boundary. Buffered byte-write
totals and total owner/IPC latency were not measured.

### Storage, consumer and regression closure

The real-owner independent-storage regression creates the configured state and
workspace on writable `/dev/shm` while the product/common Git directory remains
on the fixture filesystem. It asserts different devices, completes the ordinary
checkpoint/publication route, then reopens exact custody with staged, unstaged,
untracked and ignored WIP intact. This passed without a skip on the measurement
host. The separate coherent stopped-copy regression rematerializes the complete
same-address repository/state/WIP without retaining hardlinks, removes the ref
reflog, and proves exact custody and WIP after reopen. Neither test claims path
relocation, process-containment restore or mixed-backup detection.

The old physical-ABA matrix and test-only preparation/adoption routes are removed.
Remaining marker/witness/reservation filename references in tests assert their
absence. Rework/service fault hooks now interrupt actual installation/custody
transactions and native Git effects. Native contradictory branch/registration,
worker identity/retirement, locks, submodules, unknown upstream, CAS/lease and
WIP-preservation checks remain. Retired rewrite/rollback operation names have no
production writer and no longer participate in live custody journal selection;
historical files remain inert. The retained operation-journal table above is the
precise later cut, not another current authority.

Actual residual physical observations have independent consumers: candidate
evidence reads compare an open descriptor before/after reading, candidate
cherry-pick checks its directory within the same operation, reset dirty-discard
checks mounts/special files/foreign repositories, runtime checks the held owner
lock/process and prompt-directory operations, and containment retains its exact
process boundary. None persists workspace inode/device/reflog continuity.

Final cumulative Change Explorer `changes(BASE, WORKTREE)` sizes show 987,013→
993,481 UTF-8 bytes across the twelve changed production files, net +6,468 bytes
(not a claim of overall source reduction). ResourceBinding plus the workspace
manager shrink 103,758→87,977 bytes, while the SQLite relation/constraints and
exact operation gates add code elsewhere. The binding proof tests plus their real
owner regressions shrink 53,800→49,674 bytes while adding native interruption,
same-head stale custody, coherent-copy and independent-storage coverage. These
are raw source-byte counts, not generated-code, runtime-memory or LOC estimates.
The removed machinery is the physical reservation/marker/witness/creation/handoff
protocol and its alternate adoption path; it has not moved into another store.

Final focused validation completed the resource/custody/store/transfer/prune
group (214 tests), rework/reset/abandonment admission/publication group (206),
and clean-reset/dependency/submodule/export/log/abandonment/recovery-contract
group (245). Earlier affected owner workspace, control recovery/cross-layer and
real-service groups were also exercised; the obsolete repair/receipt assertions
found there were adapted and their exact regressions rerun. The real-service
watchdog marker-tampering arm is now a contradictory-registration arm and passed
with the retired worker's WIP preserved and no second launch. `./dev lint` covers
`src tests tools`; cumulative `check(BASE, WORKTREE)` is the whitespace/conflict
boundary. Exact commands/results and run limitations accompany the worker claim;
this document is not hosted-CI evidence.
