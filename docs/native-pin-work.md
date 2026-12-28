# Native preservation pins after G5

Fresh schema 21 replaces the standalone pin protocol in the existing project
SQLite owner. There is no migration, old-file reader, history importer or external
cleanup. Settle incompatible installations with their admitting runtime at the
quiescent boundary in `DEVELOPMENT.md`; preserve SQLite/WAL, WIP and Git roots.
The subsequent schema-22 [scratch custody cut](scratch-transfer-work.md) removes
scratch intent/release files; TASK-258 still owns final conformance. This pin
change implements neither G1 nor G6.

## Facts and ownership

`preservation_pin` is one conditional effect identity, not four receipt tables:

| Column / fact | Decision and actual consumer |
| --- | --- |
| `ref`, primary key | Exact exclusive native slot admitted after observing absence. Namespace and execution suffix are checked, including by the SQL insert trigger. Inventory still enumerates actual local/remote Git refs; directory occupancy is never authority. |
| `execution` FK **or** `installation` FK, exactly one | Immutable attribution. Ordinary pins reference execution; installed/reserved target pins reference their existing installation. This also covers active reconciliation before target execution admission. Both resolve to existing cycle/resource authorization. No duplicate generation, ticket, endpoint, remote-name, control or provenance snapshot is stored. |
| `head` | The exact promised object for this particular pin effect. A source/checkpoint record proves where an object came from, not whether creation of this exclusive ref was admitted. RESET can preserve installed C before any worker/report, while separately preserving source H; an installation START root precedes completed formation. These consumers cannot reconstruct pin intent from a later report, candidate, matching ref or generation. One exact effect argument is smaller than multiple optional source-kind/FK dispatch paths. |
| `local_created` | One monotonic settlement bit. The row itself is pre-effect local intent; settlement records an independently observed direct local ref. |
| `remote_stage` = 0 / 1 / 2 | Not admitted / absence-lease intent / independently observed publication. Expected absence is a constant of this protocol, not a stored nullable `before`. Head and endpoint are not repeated. Local settlement is required before remote admission. |
| Former receipt generation, remote and repeated head/ref | Derive through the retained subject and the one exact pin identity. |
| Former hashed directory, file existence, separate result documents | Eliminate. No consumer needs filesystem identity as an additional authority. |
| Owner revision | Check against the current singleton revision at admission and each settlement. No historical revision column: no historical reader needs it, and an old revision would not grant present permission. |

SQL checks enforce object shape, subject XOR/FKs and legal states; triggers refuse
identity changes, backward/skipped transitions, deletion and `INSERT OR REPLACE`
over retained attribution. A generation index on existing installations bounds
latest-operation selection. `PinFacts.write` uses `BEGIN IMMEDIATE`, current owner
revision, exact execution/resource permission and compare-before-update, then the
existing store commit/fault boundary. Failed transactions roll back; a lost commit
acknowledgement is resolved by reopening the same identity. No aggregate pin copy
or semantic JSON column is introduced.

One bounded call shares a connection/schema validation between existing resource
projection and pin facts. The existing execution/installation subject readers are
reused. The immutable identity is carried from admission through native effect
and settlement; settlement does not reconstruct it from Git or files. No database
write transaction remains open during Git. Current permission is rechecked before
mutation and inside the settlement transaction. There is no cross-call cache.

Mutation requires the exact open cycle and current logical custody. The latest
execution can preserve its own roots; the latest installation can preserve its
exact source/target while that operation authorizes installation. Reviewed REWORK
admits its target before installation, so its still-unsettled latest installation
also authorizes source H preservation. A settled installation does not grant its
historical source new pin mutation permission. RESET explicitly permits its exact
retiring subject, under its existing control/disposition admission and current
owner revision; remote publication does not gain that retiring permission.
Historical `require_pin` reads confer no mutation permission.

DROP recovery first uses `require_pin` to validate the exact settled native fact
and independently observe its present direct ref. That read is valid for retiring
custody under the existing exact report/disposition gates; it does not call pin
admission or settlement. Only a missing/unsettled fact takes the ordinary creation
path, whose current-custody permission refuses after retirement. A missing, moved,
symbolic or unowned ref cannot be recreated from a disposition. Pending settlement
after custody retirement is deliberately refused rather than given broader write
permission. RESET's explicitly authorized retiring preservation remains separate.

## Actual producer / consumer / lifetime inventory

| Producer and purpose | Readers and last consumer / disposition |
| --- | --- |
| Runtime forced-retry formation: `recovery/force-retry/<ticket>/<execution>` | Retry checkpoint attribution, successor worker revision/Change Explorer context and historical source proof. Preserve WIP through the one authorized successor. Independent worker retirement and formation remain mandatory. |
| Runtime reconciliation admission: `reconciliation/<ticket>/<execution>` | Same-base resume, `ActiveTransfer` source validation, automatic reconciliation and historical displaced-source attribution. Admission/report, current product/control eligibility and native resource observations remain separate. |
| `TransferTransaction._prepare`: `recovery/workspace/<ticket>/<source>` or the exact reconciliation source ref | Advanced reviewed continuation and active transfer preserve H locally **and** publish with an absence lease before in-place installation. Installation/release replay, source proof and source packaging consume the exact retained source. The remote preservation root is independent of candidate publication. Ordinary same-base REWORK does not enter this protocol. |
| `ActiveTransfer.complete`: reconciliation `-rewritten` and automatic successor reconciliation pin | Preserve installed C independently of source H and its report, including before successor execution admission. Exact installation subject remains attributable after admission. |
| `retain_stale_install` and retained-installation handling in `transfer_transaction.py` | Preserve a superseded/unlaunched installed source before choosing another target or disposition. An installation assignment is not worker admission. |
| `checkpoint_formation.form`: `recovery/installation/<ticket>/<execution>` | Technical START reachability across formation's native branch positioning, hooks and interruption. `_release_installation_start` conditionally deletes only after the last formation/disposition consumer; typed missing-settlement recovery uses exact intent plus current direct-ref observation. Completed-row recovery may observe an already absent root, never delete an unowned present ref. |
| Runtime DROP: `executions/<ticket>/<execution>` | Exact pending report/disposition replay and discarded candidate retirement. A disposition alone or a same-SHA unowned ref is insufficient. DROP retains its preservation evidence and independent candidate/native retirement boundaries. |
| `clean_reset.retire_ticket_generation`: execution pins for exact old source and, for admitted application, installed C | RESET validates worker absence/retirement and exact current application, admits preservation before native worktree/ref disposal, and reopens observe-first. These are not candidate aliases or another execution admission. |
| `abandonment_admission.resources` | Samples real Git pin inventory, bounds reports to the cycle, validates each exact binding/pin and records gaps. Prior-cycle pins stay outside current disposal scope. It does not discover pin files. |
| Runtime abandonment retirement | Existing terminal authority, admitted exact pin cohort, worker retirement, current Git observations and conditional local CAS/remote leases authorize each deletion. Missing effect after an admitted deletion can settle that deletion; no admission means no deletion. Local pin deletion now explicitly uses `--no-deref`. No namespace sweep or historical adoption. |
| Resource/source, explicit historical inspection, worker revisions and `tools/ticket_source.py` | Existing native formation/worker/installation and exact pin readers supply source identity/reachability. Published reports, immutable Git objects and independently observed dependent roots remain separate. No historical selected path reads legacy pin files. |

The retired `recovery/operator` namespace remains in **Git inventory** so an old
or foreign occupant is visible and refused. There is no producer/adopter for it.
Candidate, execution-source, formation and installation relations are not replaced
by pins. `retain_workspace_dependencies` remains an independent native object and
recursive dependency-retention effect, now invoked only after pin admission.
Physical dependency storage and its own roots/retention are unchanged.

Main pin settlement is not current proof of recursive dependency roots. At RESET's
`worktree-pending` replay, the exact retiring pin producer rechecks/re-retains those
roots before disposing of the last checkout. DROP does the same at
`_retire_drop_workspace`, while the checkout still exists, after its exact
retirement proofs. Missing roots may be conditionally restored from available exact
objects; moved or symbolic roots HOLD without overwriting them or removing the
checkout. Ordinary settled-pin reads do not add a recursive scan. Advanced
continuation already rechecks independent roots in `NativeApplication` before its
resumed native effects; no duplicate check is added there.

Real Git regressions cut RESET after main-pin settlement and before worktree
disposal, reopen the owner, and separately remove/move/symbolically replace either
the outer or inner dependency root. Missing roots are re-retained and survive
reflog expiry/GC after checkout removal; conflicting roots preserve the checkout
and an unknown occupant before any retirement effect. DROP covers the analogous
settled-pin/retiring-custody cut with missing or conflicting dependency roots.
Advanced continuation's existing real owner-exit missing/foreign-root cuts prove
its independent guard and WIP preservation.

## Effect / permission / recovery matrix

| Durable fact + current observation | Owner action |
| --- | --- |
| No intent; local absent and direct | Admit exact subject/ref/head before any dependency/ref effect; use expected-zero `update-ref --no-deref`. |
| No intent; present same SHA, moved, symbolic (including dangling), malformed or unobservable | Refuse and preserve. Matching content never creates authority. |
| Admitted local; absent / exact direct head | Supported replay observes first, validates current permission, performs only a missing creation, then independently observes and settles. Returned effect or lost outcome commit never causes a second creation of an already observed root. |
| Settled local; absent, moved, symbolic or unobservable | HOLD. Do not recreate or treat the SQL bit as current native proof. |
| Remote not admitted; remote absent | Check exact admitted fetch/push endpoint and settled direct local root, admit remote stage 1, then push with an absence lease. |
| Remote not admitted; same-SHA or conflicting occupant | Refuse; do not adopt or push. |
| Remote stage 1; exact head | Supported replay observes before deciding, settles without another push. The one remote observation is sufficient; do not repeat it solely for a lost acknowledgement. |
| Remote stage 1; absent | The supported replay may perform the still-unproved absence-leased push. A competing writer causes lease refusal. Cooperating-writer/ABA limitations remain: Git cannot distinguish an intervening delete/recreate at the same SHA. |
| Remote stage 2; missing, moved or unobservable | HOLD; do not repush. Settlement is historical attribution, not proof of present reachability. |
| Wrong subject/cycle/generation/endpoint, conflicting identity or stale revision | Refuse before new native effect; retain intent, WIP and independently rooted objects. |
| Retirement/disposition | Reobserve actual roots and current applicable operation authority. Retain the immutable pin row after conditional Git deletion. Historical readability never reopens a cycle or permits external cleanup. |

The former normal/replay split and its flags are retired. Native intent committed
before an effect, current owner authorization and independent direct/ref/remote
observations provide one safe observe-first contract for initial calls and
recovery. This replaces the old normal path's directory-occupancy ambiguity and
its refusal to observe an effect after a lost command result. A subprocess status
alone proves neither success nor failure: an exactly observed admitted effect
settles, while an absent/moved/conflicting outcome refuses. Runtime FORCE RETRY,
reconciliation and RESET retain their own freshly proved source/disposition
preconditions. Ambiguous source/worker/native observations still enter actionable
HOLD rather than launching, guessing success or discarding WIP.

## Retired mechanisms and remaining slice

Removed: all four pin JSON readers/writers, hashed pin directory identity, the
separate replayable-file helper, `ResourceBinding.directory` and its execution
hash, file-missing exception gates, obsolete file-corruption fixtures and empty
file-inventory assertions. Still-valid filter/index/WIP/ref/owner regressions now
assert actual invariants. DROP refuses missing native settlement explicitly.
Adjacent redundant local-ref reconstruction after `require_pin`/successful creation
is removed; mutation/recovery/disposition freshness observations remain.

At the initial measurement snapshot against the admitted source, the net change
was **+197 production lines**, **+262
test lines**, and a separate **230-line measurement tool** (excluding documents).
This is not a line-count reduction: Python path/file/replay machinery is replaced
by typed identity, SQL constraints, owner/CAS transactions and native boundary
checks. The pin module gains four small fact/observation helpers and a typed
missing-settlement error while losing directory identity and the separate file
replay helper; its new relational module has one six-column table, three integrity
triggers and one existing-relation index. Four independent serialized
intent/receipt documents become one immutable subject/slot with two monotonic
effect dimensions. The added integrity/current-permission and rollback guarantees
need a native transaction boundary; fewer states would conflate pre-effect intent
with observed local/remote success. Reusing the existing subject readers and one
connection per bounded call avoids a second authority model or duplicate schema
checks. Tests add real effect/commit cuts, lease and foreign-ref checks, rather
than four table-shaped serializer fixtures.

Subsequent recovery corrections add the read-only settled DROP proof and the
bounded recursive checks at RESET/DROP last-source boundaries, plus their
regressions. The snapshot line counts above are not final-size claims.

At this historical schema-21 cut, shared safe-path/read/write/publish/fsync helpers
remained for the `implementation_transfer` scratch intent/release producer.
Schema 22 subsequently removed that producer and the resource JSON helpers; see
[scratch custody](scratch-transfer-work.md). Prompt/containment handoff, logs and
physical dependency storage remain separate from the pin model.

The historical next-slice proposal was to replace `transfers/<attempt>.json` and
`<attempt>.released.json` together with `ReworkTransfer._observe`/`release`,
unlaunched-install proof, supersession, RESET disposal and source packaging. Derive
A/H/B, assignment, candidate and consumed installation from existing
`workspace_installation`, aggregate/resolution, dependency and execution facts;
retain only unique scratch identity and release/disposition observations. Preserve
unresolved edited scratch content and the physical dependency object pools. Do not
relocate scratch merely to remove JSON. Final producer/consumer conformance and
justified payload/host handoff exceptions follow that bounded slice. The current
[conformance inventory](filesystem-persistence-conformance.md) records its completed
replacement and the remaining closure finding.

## Comparable real Git / SQLite measurement

The following measurements are the retained initial implementation sample. The
recovery corrections leave the measured ordinary/advanced continuation and
initial local/remote pin routes intact. They add recursive Git observations (and
conditional restoration of missing dependency roots) at repeated retiring RESET
and DROP last-source boundaries, which this sample does not quantify. No general
latency or final code-size improvement is inferred from these measurements.

`tools/measure_pin_protocol.py` reproduces local creation, remote preservation,
lost local/push acknowledgement plus reopen, advanced reviewed continuation,
abandonment retirement and an unaffected ordinary continuation control. Run once
per source tree in a fresh process, with existing vendored sources materialized:

```sh
python3 tools/measure_pin_protocol.py --source SOURCE \
  --fixtures NEW_SHORT_DISPOSABLE_DIRECTORY --output RESULT_JSON
python3 tools/measure_pin_protocol.py --summarize BASE_JSON NATIVE_JSON --brief
```

The comparison used an archive of admitted product
`c2e5de4d716dcaddaf1b680d1f3e399c21219a98` and the implementation, sequentially
on the same Linux/Python environment. Below, SQL = connections / trace statements /
changed rows / schema validations; Git = launches / update-ref / push / ls-remote.
Trace callbacks include trigger callbacks; row effects include trigger effects.
Elapsed time is one local sample, not a performance guarantee.

| Owner interval | Seconds before → after | SQL before → after | Git before → after |
| --- | --- | --- | --- |
| Local pin (observe-first creation) | .140 → .117 | 1/10/0/1 → 1/31/2/1 | 10/1/0/0 → 11/1/0/0 |
| Remote publication after local root | .118 → .150 | 1/10/0/1 → 1/31/2/1 | 10/0/1/2 → 10/0/1/2 |
| Local lost effect, before result | .082 → .076 | 1/10/0/1 → 1/24/1/1 | 6/1/0/0 → 7/1/0/0 |
| Local settlement after reopen | .077 → .090 | 1/10/0/1 → 1/22/1/1 | 11/0/0/0 → 12/0/0/0 |
| Push lost acknowledgement | .096 → .100 | 1/10/0/1 → 1/24/1/1 | 9/0/1/1 → 9/0/1/1 |
| Remote settlement after reopen | .069 → .056 | 1/10/0/1 → 1/22/1/1 | 9/0/0/2 → 8/0/0/1 |
| Ordinary unaffected continuation | 2.890 → 2.955 | 330/2850/37/323 → unchanged | 308/0/1/10 → unchanged |
| Advanced continuation | 5.078 → 5.153 | 400/3566/50/381 → 400/3634/56/381 | 621/6/3/20 → 617/6/3/20 |
| Abandonment preserve local+remote | .232 → .372 | 2/20/0/2 → 2/62/4/2 | 19/1/1/2 → 21/1/1/2 |
| Abandonment admission | 1.669 → 1.699 | 58/554/24/52 → 58/558/24/52 | 309/0/1/8 → unchanged |
| Abandonment retirement | 9.676 → 10.049 | 310/2881/39/285 → 310/2885/39/285 | 2777/2/2/29 → unchanged |

| Same owner interval | stat / lstat before → after | scandir before → after | JSON file load / dump before → after | Python fsync before → after |
| --- | --- | --- | --- | --- |
| Local pin | 4/87 → 5/0 | 2 → 0 | 1/2 → 0/0 | 7 → 0 |
| Remote publication | 2/74 → 3/0 | 2 → 0 | 1/2 → 0/0 | 6 → 0 |
| Local lost effect | 4/57 → 5/0 | 1 → 0 | 1/1 → 0/0 | 4 → 0 |
| Local reopened settlement | 4/57 → 5/0 | 1 → 0 | 1/1 → 0/0 | 3 → 0 |
| Push lost acknowledgement | 2/44 → 3/0 | 1 → 0 | 1/1 → 0/0 | 3 → 0 |
| Remote reopened settlement | 2/58 → 3/0 | 1 → 0 | 2/1 → 0/0 | 3 → 0 |
| Ordinary continuation | 376/2006 → unchanged | 32 → unchanged | 0/1 → unchanged | 9 → unchanged |
| Advanced continuation | 648/4915 → 651/4625 | 91 → 85 | 9/9 → 3/3 | 45 → 25 |
| Abandonment preserve | 6/115 → 8/0 | 2 → 0 | 1/4 → 0/0 | 11 → 0 |
| Abandonment admission | 194/1556 → 194/1444 | 30 → unchanged | 8/0 → 0/0 | 1 → unchanged |
| Abandonment retirement | 349/3576 → 349/3464 | 6 → unchanged | 8/0 → 0/0 | 1 → unchanged |

All native intervals have zero pin file opens/writes. Baseline advanced continuation
has six reads/six writes; abandonment preservation has one read/four writes,
admission and retirement each eight reads. Glob calls/entries are unchanged:
ordinary and advanced each 1/2, abandonment admission 2/2, other measured owner
intervals zero. Exact hashed pin lookup was not a glob; eliminated directory
occupancy/identity work appears in metadata counts, not a fictitious discovery
speedup. `json.load` internally invokes `loads`; do not add those counters as
independent documents. Advanced `loads` falls 30→24; abandonment admission 25→17
and retirement 72→64; `dumps` is unchanged at 26, 31 and 139 respectively.

Native SQL statements/row effects **increase** to enforce current permission and
retain immutable intent/outcome transitions with rollback/reopen, replacing
independent file fsyncs. Connections/schema validations do not increase. Extra
local symbolic-ref reads reject dangling symbolic pre-intent occupants and verify
post-effect directness; unchanged-head/source reconstruction is removed where it
provided no distinct freshness boundary. Advanced continuation retains the same
six ref mutations, three pushes, eleven fetches, two commits, two adds, one
cherry-pick, one read-tree and four write-tree calls. Ordinary control retains one
commit, two adds, two write-tree calls, six fetches and one push. Abandonment
retirement retains two update-refs, two pushes, 28 fetches, one commit-tree and one
merge. Current Git reads remain the independent proof boundary, not SQL state.

Startup/reopen/background and fixture costs are separate: pin reopen is
1/10/0/1 SQL and no Git on both versions (.003–.004 s before, .002 after).
Warm owner startup is 3/30/0/3 SQL and three Git reads, eight stat/36 lstat calls,
no file serialization/fsync/discovery effect (.022–.025 s before, .013–.024 after).
Ordinary/advanced background each uses 6/60/1/3 SQL, 30 Git commands, 75 stat/342
lstat/22 scandir, no Python fsync (.153–.175 s before, .143–.185 after).
Fresh disposable pin fixture setup uses eight connections/validations, 41 Git
commands and seven row changes; new schema declarations add five SQL callbacks
(182→187). Full reviewed fixture setup is 601 connections, 587 validations, 658
Git commands and 94 row changes; callbacks 5425→5430. External product/review
commits each use four Git commands, no SQL; they are outside owner intervals.

Counts exclude Git/SQLite/kernel internal syscalls and child-process internals.
Continuation uses existing deterministic test workers, so its fixture/provider
overhead is not a Linux production containment benchmark. Repositories have real
local Git and bare remotes, but no network latency. Metadata counts depend on path
depth. An initial longer-path abandonment benchmark exceeded AF_UNIX's path limit;
the completed comparison uses short disposable roots. Parallel exploratory runs
are not the sequential sample above. No blanket latency improvement is claimed.
