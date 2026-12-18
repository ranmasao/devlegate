# Aggregate reconciliation computation (G5c.1)

This is the historical schema-18 computation cut and its measurements. Current
installation is the schema-19 [in-place WIP](in-place-installation-work.md); its
remaining requirements mean G5 is not complete. The [live transfer contract](implementation-transfer.md) describes
the exact A/H/B and manual-resolution boundaries. Fresh schema 18 refuses older
operational databases without migration; use the quiescent upgrade boundary in
`DEVELOPMENT.md` and settle old attempts with their admitting runtime.

## Producer and reader inventory

| Producer / boundary | Exact source authority and retained consumers |
| --- | --- |
| Active update-base | `ActiveTransfer` binds report execution/generation, report H and effective A, independently retained evidence pin, worker retirement, current control and eligible exact B. `TransferTransaction.require_source` rechecks the clean retained source until installation, then the independently owned source pin. |
| Advanced reviewed REWORK | `reviewed_source` proves retained candidate/publication/report/review applicability, distinct from the current source execution and its effective A. Same-base continuation stays on logical custody and never enters computation. |
| Report-only / zero delta | `ZeroDeltaTransfer` requires its exact retired report-only execution and H=A; source-empty classification returns B without scratch. Active report-only reconciliation retains its independent source/report proof. |
| Forced preservation | Ordinary and force purposes share `checkpoint_formation.form`: H=A or exactly one child of effective A. The independent force-retry pin and successor admission remain authority; forced WIP is not a reviewed candidate. |
| Installed, unlaunched renewed target | `require_unlaunched_install` proves actual settled installation, exact release claim/head/base and absence of worker admission. Active and REWORK renewed-target paths pin that C independently and use the prior installation's B as the next A. Tree/ancestry alone cannot grant source permission. Fresh worker START, immutable admission, historical report and review still have distinct identities. |
| Installation / release | The transaction imports exact C locally, retains/publishes the source evidence, and calls `install_transfer`; current native application evidence is described in the in-place WIP. Only downstream custody permits candidate-storage release. No technical candidate is pushed remotely. |
| Reset / discard / abandonment / cleanup | Existing source-retirement, custody, pending-operation and native installation proofs remain. The existing release tombstone is still read by unlaunched-install attribution. Unknown scratch is retained, including the shared object pool; resetting a waiting transfer does not approve or erase resolver edits. |
| Status / IPC / historical source | Conflict identity is now attempt/path/A/B/H, with native unmerged paths internally and gitlink refusal in presentation. There is no step/parent/source-commit copy. Confirmation still binds exact source bytes and request receipt. Change Explorer and source packaging consume the same attributed report/source/installation evidence, not transfer ordinals. |

The computation additionally proves H=A or `parents(H) == (A,)`, even when the
caller has source authority. Missing objects, arbitrary objects, merges and
linear multi-checkpoint chains refuse. No old-runtime compatibility fallback is
retained. A changed result is exactly one child of B; incorporated or empty
results use B where the existing origin policy permits that effect. Active
reconciliation retains its separate no-effect eligibility predicate.

Removed mechanisms are A..H range enumeration, the per-commit parent dictionary,
`LineageProof`/`prove_linear_lineage`, the unused patch-equivalence helper and its
test-only protocol, sequential picks, series offsets/stops, the segment loop,
ordinal/operator fields, per-segment outcome/approval files, and the final
post-resolution scratch checkout. Tests now form actual single-parent aggregates;
multiple conflicting paths share one exact decision.

Retained facts are the pre-effect attempt reservation and post-custody release
tombstone. New scalar SQL facts are one immutable `transfer_aggregate` per native
installation attempt, original index entries in `transfer_unmerged` keyed by
attempt/path/stage, and at most one exact `transfer_resolution`. Their writer is
the existing owner store transaction with revision/current permission checks;
their reader is the same prepare/observe/resolve/release path. Stage means Git
index stage 1/2/3, not a transfer ordinal. No per-pick, next-segment, serialized
operational blob, new remote ref, archive or permanent pin replaces the retired
files. Outcome plus original entries are atomic; decision persistence precedes
deterministic object formation and expected-old detached HEAD settlement.

Native default-strategy `cherry-pick --no-commit H` uses H's exact parent A rather
than a newly selected merge base. Git 2.31 lacks the useful tree-producing
`merge-tree --write-tree` interface (introduced in 2.38). Requiring that route
would change the supported minimum or introduce another algorithm and conflict
materializer. The retained one isolated application therefore has concrete
costs: init, one B checkout, one pick, write-tree, and (only for a changed tree)
one commit-object write plus expected-old HEAD update. HEAD roots C before SQL
outcome publication. The existing one local fetch imports C. Conflicts expose
that same checkout; exact authorization permits the result-object/HEAD effects,
not another checkout or staging an authorized external edit again. Ordinary
review formation continues using normal hooks/signing in the cycle workspace.

This is structural simplification of the live algorithm and state space, not a
line-count or across-the-board performance saving: production adds 67 net lines
(293 added / 226 removed), largely scalar SQL declarations/transactions, while
the affected tests add 211 net lines (350 / 139) at this measurement boundary.
Documentation is excluded. No new runtime dependency is used.

## Comparable advanced REWORK measurement

Reproduce the four advanced cases only:

```sh
./dev test -q -s \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-False]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-True]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-net-zero]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-resolved]' \
  --tb=short
```

The actual small two-execution reviewed fixture from the formation cut is reused.
Its source H is one aggregate, not two commits. Worker outcomes are supplied at
the supervisor seam; Git, SQLite, publication, lifecycle and the real conflict /
source confirmation / installation are exercised. The resolved measurement uses
owner operator admission; separate real-socket/process regressions cover CLI/IPC
and lost confirmation. The fixture prints argument/count pairs, metadata deltas,
SQL verbs, phase counters and separate startup/background samples. Native Git
children and Git/SQLite-internal fsync syscalls are excluded. Test setup worker
Git calls are excluded; test identity observations within the measured route are
included and labelled. Remotes are disposable local repositories.

One serial Linux / Git 2.56.1 / Python 3.14.10 sample, with phase instrumentation:

| Whole advanced route | Unchanged | Changed | Net-zero worker result | Real resolution |
| --- | ---: | ---: | ---: | ---: |
| Git commands | 870 | 870 | 830 | 1111 |
| Local read / mutation | 793 / 36 | 793 / 36 | 757 / 34 | 1016 / 47 |
| Remote read / write | 38 / 3 | 38 / 3 | 37 / 2 | 45 / 3 |
| SQLite read-only / writable connections | 482 / 27 | 482 / 27 | 449 / 24 | 633 / 33 |
| Schema validations | 482 | 482 | 446 | 631 |
| Changed rows including triggers | 49 | 49 | 42 | 56 |
| Python fsyncs | 52 | 52 | 52 | 52 |
| Elapsed seconds | 7.015 | 6.850 | 6.581 | 7.150 |

The retained TASK-262/schema-17 comparable unchanged/changed historical sample
was 872/872 Git, local reads 798, mutations 33, remote reads/writes 38/3,
472/26 SQLite connections, 471 schema validations, 48 changed rows, 55 Python
fsyncs and 5.919/5.597 seconds. Historical advanced net-zero was 832 Git,
762/31 local reads/mutations, 37/2 remote reads/writes, 439/23 connections,
435 validations, 41 changed rows, 55 fsyncs and 5.876 seconds. These are reused
published measurements in `aggregate-candidate-work.md`, not a rerun of an old
runtime. The new phase/SQL instrumentation adds overhead; elapsed differences
do not establish a speedup or slowdown. No old conflict timing is available.
There is no overall savings claim: new explicit tree/object/HEAD effects and SQL
outcome custody increase modifying commands, connections and schema checks.

A second serial sample reproduced all four Git/SQL/fsync counts above, with
whole-route elapsed times of 6.330 / 5.984 / 6.111 / 7.662 seconds respectively.
Its clean computation Git time was .408–.460 seconds and resolved .775 seconds;
startup was .019–.024 seconds and background .146–.261 seconds. These repeated
timings illustrate sample variability, not an additional performance claim.

The three clean advanced samples have identical computation/installation phases;
net-zero describes the subsequent worker result, not an empty input H. Phase
classification is by the actual calling boundary, so installation includes its
candidate-current callbacks and release includes its final native reobservation:

| Boundary, clean / resolved | Local reads | Local mutations | Remote read / write | SQL RO / W | Schema checks | Row changes | Python fsync | Git elapsed s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Computation + independent source proof | 74 / 205 | 6 / 11 | 2:0 / 6:0 | 32:1 / 107:2 | 33 / 109 | 1 / 4 | 11 / 11 | .421–.441 / .701 |
| Handoff + exact local import | 69 / 103 | 5 / 7 | 8:0 / 11:0 | 36:1 / 55:2 | 29 / 45 | 1 / 2 | 0 / 0 | .279–.288 / .313 |
| Independent retention/pin | 37 / 37 | 2 / 2 | 2:1 / 2:1 | 5:0 / 5:0 | 5 / 5 | 0 / 0 | 20 / 20 | .134–.143 / .115 |
| Existing installation boundary | 305 / 315 | 9 / 9 | 19:0 / 19:0 | 132:3 / 137:3 | 125 / 130 | 3 / 3 | 0 / 0 | .945–.966 / .711 |
| Exact storage release | 43 / 47 | 0 / 0 | 0:0 / 0:0 | 6:0 / 8:0 | 6 / 8 | 0 / 0 | 5 / 5 | .108–.114 / .083 |

Clean native computation itself performs precisely one init, checkout, pick,
write-tree, `hash-object -w -t commit`, and `update-ref --no-deref HEAD C B`.
Resolved computation has one init/checkout/pick, one source `add -A`, five
write-tree checks bracketing staging/authorization/object/HEAD effects, one object
write and one HEAD update; later hash-only observations do not write objects.
There is one outcome row; the real add/add conflict adds two native unmerged
entries and one resolution row. All cases retain the existing single local C
fetch and independent source evidence push. Computation publishes no candidate.
The clean private outcome file publication (three Python fsyncs) is gone. Released
scratch disappears; retained attempt/release files and independently attributable
pin/worker/report/review evidence remain. Unknown scratch keeps its entire pool.

Remaining clean lifecycle/test observation contributes 265 local reads, 14 local
mutations, 7 remote reads, 2 writes, 271/22 connections, 284 schema checks and 44
row changes; resolved contributes 309/18 local reads/mutations, 7/2 remote,
321/26 connections, 334 checks and 47 row changes. These include ordinary fresh
validation/formation/control publication and test identity reads, not extra native
reconciliation applications. There is no test-only replay engine.

Clean SQL execute verbs are PRAGMA 1573, SELECT 2500, BEGIN 230, INSERT 18,
DELETE 2, WITH 5, UPDATE 28; trace verbs are PRAGMA 501, SELECT 2500, BEGIN 230,
COMMIT 42, INSERT 26, DELETE 2, WITH 5, UPDATE 41, ROLLBACK 11. Resolved execute
verbs are PRAGMA 2052, SELECT 3248, BEGIN 291, INSERT 21, DELETE 2, WITH 6,
UPDATE 32; trace adds COMMIT 53, INSERT 29, UPDATE 45, ROLLBACK 14 with PRAGMA
654 and the corresponding other execute counts. Full per-phase verbs are printed
by the fixture; these are Python/trace calls, not independent transaction counts.

Warm startup remains separate: two local reads, 2/1 SQL connections, three
schema checks, no changed rows/fsyncs, .021–.023 seconds. One background pass is
28 local and two remote reads, no Git mutation, 5/1 connections, three checks,
one changed row and no Python fsync, .145–.250 seconds. Neither launches a worker.
