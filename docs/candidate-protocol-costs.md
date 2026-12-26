# Candidate protocol — disposable owner comparison

## Boundary and reproduction

These are actual owner/Git/SQLite measurements, not pytest elapsed times or hosted
validation. The baseline source is the admitted pre-candidate BASE, exported from
the public repository history; the replacement is the editable candidate
implementation. Both use the same `ticket-control` prepared fixture shape, local
bare remote, supplied completed worker result, ordinary owner iteration, exact
review move and G3 delivery. Vendor sources are materialized at their pinned
checkout. There is no baseline protocol emulation in the replacement runtime.

Reproduce from a development checkout with Python 3.12+ and existing pytest:

```sh
python3 tools/measure_candidate_protocol.py --source "$BASE_SOURCE" \
  --fixtures build/cost-base --output build/cost-base.json
python3 tools/measure_candidate_protocol.py --source . \
  --fixtures build/cost-replacement --output build/cost-replacement.json
python3 tools/measure_candidate_protocol.py --summarize \
  build/cost-base.json build/cost-replacement.json
```

`BASE_SOURCE` is an independently materialized admitted BASE source tree, including
its pinned vendor. Fixture paths must be new. `--scenarios` selects a subset,
including `lost-delete`, without repeating other measurements. The utility imports
the selected tree's own fixture and production modules in a fresh process.
Setup, independent review/product commits, before/after inventories and summary
rendering are outside measured intervals. The output retains exact local/remote
refs, metadata digests, per-table row inventories and SQLite counters. Disposable
paths and execution IDs vary and are not protocol identities shared between runs.

Instrumentation covers all Python `subprocess.Popen` Git launches, including
indirect helpers, rather than one monkeypatched owner method. Remote-class calls
are `fetch`, `ls-remote`, `push` and `pull`, with Git global options stripped before
classification. Git trace2 additionally records descendant Git process starts and
child starts (which include shells/transport helpers, **not** only Git). They are
separate counters, not added to Popen counts. Some explicitly sanitized child
environments do not inherit trace2; trace2 alone is not a complete OS process count.
No `strace` or kernel-level child census was performed.

Each actual SQLite connection gets a trace callback. Reads include SELECT, WITH
and PRAGMA, including schema checks. B/C/R below count traced BEGIN/COMMIT/ROLLBACK
statements, including read transactions and rolled-back probes; they are not all
write transactions. `total_changes` at connection close counts actual row effects,
including trigger effects, independently of repeated trigger SQL trace text.
Row-count deltas separately identify retained identities. This does not measure
SQLite pages, WAL bytes, lock occupancy or disk IO.

## Paired observations

### Additional forward-product and refusal workloads

`--scenarios forward` measures H=A publication followed by an independently
advanced canonical product before acceptance. The utility asserts exact H
ancestry, DONE, unchanged forward product tip and retired work/candidate refs;
it allows the baseline's retained ACK refs and records them honestly. Run the
same command against both source trees, using fresh fixture/output paths. The
completed forward-product samples were:

| Interval | Seconds BASE / replacement | Git | Remote calls | Connections / reads BASE → replacement | B/C/R BASE → replacement | Row effects |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Publication | 6.039 / 2.772 | 381 / 303 | 17 / 15 | 194/1543 → 191/1536 | 100/20/1 → 105/22/1 | 34 / 37 |
| Forward-product delivery + retirement | 2.645 / 1.850 | 338 / 287 | 19 / 12 | 102/846 → 115/953 | 64/22/0 → 69/21/0 | 26 / 26 |
| Settled replay | .245 / .165 | 31 / 31 | 2 / 2 | 7/60 → 8/67 | 7/4/0 → 7/4/0 | 6 / 6 |

Publication created 11 metadata files on BASE and five on the replacement;
later intervals created/changed/removed none. Trace2 Git/child starts were
414/39 → 329/32, 344/30 → 290/22 and 33/6 on both sides. Remote command
counts (fetch/ls-remote/push) were 4/11/2 → 4/10/1, 2/15/2 → 2/9/1 and
2/0/0 on both sides. BASE retained its local and remote publication ACK after
DONE; replacement retained neither candidate nor ACK. Both retained canonical
product/control refs, with H available through forward product ancestry.
Fixture setup and independent forward-product commit are outside these intervals.

`--scenarios foreign unknown` are **replacement-only** reset/refusal workloads.
Each starts from a real published candidate and dirty local worktree, admits
RESET, attempts advancement three times, then restores exact availability and
finishes RESET. Every attempt asserts unchanged candidate identity, open cycle,
preserved WIP and a durable blocker; release asserts settled absence and queued
reset. UNKNOWN is injected at the remote observation API, not an actual transport
outage, so its counts omit a failed `ls-remote` launch. These are not equivalent
baseline guarantees and no baseline result is fabricated.

| Interval | Seconds foreign / UNKNOWN | Git | Remote calls | Connections/reads | B/C/R | Row effects |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Admission + first refusal | .389 / .358 | 45 / 44 | 3 / 2 | 30/249 | 18/5/0 | 3 |
| Second refusal | .153 / .119 | 16 / 15 | 1 / 0 | 14/113 | 7/1/0 | 1 |
| Third refusal | .162 / .141 | 16 / 15 | 1 / 0 | 14/113 | 7/1/0 | 1 |
| Release after exact availability restored | 2.204 / 1.996 | 290 / 290 | 22 / 22 | 122/1006 | 63/16/0 | 20 |

These intervals include assertion reads (one Git status plus native candidate
and cycle reads; release also reads exact remote absence). Repeated foreign
attempts therefore perform one actual remote observation apiece, rather than
being relabeled retained or skipped as settled. Each refusal writes one blocker
row effect; no metadata file changes and no Git mutation occur. Release creates
two independent local reset pin files, retains exact disposition evidence, and
removes the candidate with a lease; local/remote work refs and remote ACKs are
absent afterward. The output's complete inventories and trace2 vectors retain
the indirect calls. Restoring the remote ref in the foreign scenario is a fixture
operator action outside measurement, not an automatic production repair.

These observations reinforce the residual-cost conclusion below: fewer local
Git launches/files do not establish a general remote-call or latency reduction.
The protocol deliberately retains fresh failure-path observations and extra
native reads. This slice does not redesign persistent connections.

`--scenarios held-transfer` now exercises an actual admitted REWORK conflict,
operation-held source selection, authorized RESET, restart into a fresh cycle,
then ACCEPT/DONE and settled replay. It asserts the conflict really exists,
keeps unapproved manual WIP through RESET/reopening, verifies distinct cycle
attribution and final product ancestry/DONE/ref inventories. These paired owner
measurements cover real operation-held roots and sequential RESET/DONE
dispositions; they do **not** prove a candidate shared by simultaneous consumer
cycles with mixed dispositions.

| Interval | Seconds BASE / replacement | Git | Remote calls | Connections/reads BASE → replacement | B/C/R BASE → replacement | Row effects |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Initial publication | 2.617 / 3.407 | 382 / 342 | 17 / 17 | 194/1543 → 223/1777 | 100/20/1 → 113/23/1 | 34 / 40 |
| Actual REWORK conflict | 1.099 / 1.274 | 141 / 146 | 7 / 7 | 53/437 → 73/587 | 30/8/1 → 35/8/1 | 15 / 15 |
| Held selection (replacement only) | .003 | 0 | 0 | 3/21 | 0/0/0 | 0 |
| RESET held transfer | 1.766 / 1.933 | 319 / 319 | 15 / 24 | 137/1188 → 170/1425 | 95/21/0 → 100/21/0 | 16 / 21 |
| Reopened publication | 2.515 / 3.211 | 384 / 344 | 17 / 17 | 194/1543 → 223/1777 | 99/20/1 → 112/23/1 | 25 / 31 |
| Exact delivery + retirement | 1.815 / 1.972 | 343 / 304 | 23 / 22 | 107/893 → 144/1186 | 68/23/0 → 80/24/0 | 28 / 32 |
| Settled replay | .169 / .166 | 31 / 31 | 2 / 2 | 7/60 → 8/67 | 7/4/0 → 7/4/0 | 6 / 6 |

The held-selection interval invokes the real owner's operation-ticket extraction
and native pre-bound query, not an idle iteration or a 101-disposition fixture.
It adds no Git, transaction or row effect. Conflict intervals include assertion
reads of source availability. Both sides retain the actual source work ref and
remote review source while the transfer is pending. RESET creates two local pin
metadata files on both sides, removes the review source/work refs, and retains
the independent execution pin plus manual conflict scratch. Reopening creates
11 BASE / five replacement metadata files, and a distinct replacement candidate.
DONE removes that candidate; the old RESET execution pin and scratch WIP survive.
Remote work/ACK refs are absent in the replacement throughout. BASE retains its
ordinary ACKs. No metadata file is changed/removed in these measured intervals.

The inventory calls all retained non-work/control/abandonment files “metadata”;
the 18 files created by the conflict include disposable clone index/object files,
not 18 operational receipts. Trace2 Git/child starts for conflict, RESET,
reopened publication, delivery and replay are respectively 150/13 → 155/13,
250/19 → 280/31, 418/40 → 378/40, 361/42 → 326/41 and 33/6 on both sides.
RESET's remote commands are 3/10/2 → 3/19/2 (fetch/ls-remote/push): the extra
fresh candidate proofs are visible residual cost, not hidden by an asserted
general performance improvement.

Local paired fixture samples; the replacement candidate-bearing scenarios were
repeated after adding the native DONE eligibility filter. Times include
instrumentation and concurrent host load and are from those final observations.
Numbers are **BASE / replacement**. No latency guarantee or speedup is inferred.
The paired runs used the same worker file contents and scenario transitions;
execution IDs, timestamps and therefore commits differ across disposable runs.
The exact SHA is preserved within each run. Both sides completed their ordinary,
zero-delta, same-base and advanced-base transitions without transforming an
accepted checkpoint.

| Owner interval | Seconds | Python Git launches | Remote-class calls | SQLite connections | Read statements | B/C/R | Row effects |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| Ordinary admission → review publication | 3.354 / 4.622 | 382 / 342 | 17 / 17 | 194 / 223 | 1543 / 1777 | 100/20/1 · 113/23/1 | 34 / 40 |
| Ordinary exact delivery + retirement | 1.922 / 2.324 | 343 / 304 | 23 / 22 | 107 / 144 | 893 / 1186 | 68/23/0 · 80/24/0 | 28 / 32 |
| Ordinary settled idle replay | .199 / .207 | 31 / 31 | 2 / 2 | 7 / 8 | 60 / 67 | 7/4/0 · 7/4/0 | 6 / 6 |
| H=A admission → review publication | 3.619 / 2.899 | 381 / 303 | 17 / 15 | 194 / 191 | 1543 / 1536 | 100/20/1 · 105/22/1 | 34 / 37 |
| H=A exact delivery + retirement | 2.071 / 1.997 | 333 / 282 | 19 / 12 | 102 / 115 | 846 / 953 | 64/22/0 · 69/21/0 | 26 / 26 |
| H=A settled idle replay | .171 / .156 | 31 / 31 | 2 / 2 | 7 / 8 | 60 / 67 | 7/4/0 · 7/4/0 | 6 / 6 |
| Same-base unchanged REWORK → new review | 4.908 / 5.459 | 824 / 786 | 46 / 50 | 387 / 464 | 3122 / 3709 | 223/32/10 · 245/34/10 | 35 / 38 |
| Same-base exact delivery + retirement | 2.464 / 2.390 | 343 / 304 | 23 / 22 | 131 / 166 | 1107 / 1382 | 91/23/0 · 101/24/0 | 28 / 32 |
| Same-base settled idle replay | .262 / .236 | 31 / 31 | 2 / 2 | 9 / 10 | 78 / 85 | 9/4/0 · 9/4/0 | 6 / 6 |
| Advanced-base transfer → new review | 7.144 / 6.671 | 1054 / 964 | 57 / 56 | 421 / 496 | 3388 / 3960 | 241/34/12 · 260/36/11 | 35 / 41 |
| Advanced-base exact delivery + retirement | 1.996 / 2.321 | 343 / 314 | 23 / 28 | 131 / 176 | 1107 / 1466 | 91/23/0 · 106/26/0 | 28 / 36 |
| Advanced-base settled idle replay | .187 / .228 | 31 / 31 | 2 / 2 | 9 / 10 | 78 / 85 | 9/4/0 · 9/4/0 | 6 / 6 |

The same-base and transfer scenarios each include their own initial publication;
its counts equal ordinary publication on each side (times BASE/replacement were
3.298/4.144 and 3.715/3.534 seconds, respectively). Thus the table plus that common
interval covers their whole measured owner lifecycle, not only the cheaper stage.

| Interval | fetch | ls-remote | push |
| --- | ---: | ---: | ---: |
| Ordinary publication | 4 / 4 | 11 / 11 | 2 / 2 |
| H=A publication | 4 / 4 | 11 / 10 | 2 / 1 |
| Same-base REWORK | 13 / 13 | 30 / 35 | 3 / 2 |
| Advanced-base transfer | 16 / 15 | 37 / 38 | 4 / 3 |
| Ordinary/same-base delivery + retirement | 3 / 3 | 17 / 16 | 3 / 3 |
| H=A delivery + retirement | 2 / 2 | 15 / 9 | 2 / 1 |
| Advanced-base delivery + retirement | 3 / 3 | 17 / 21 | 3 / 4 |
| Each settled idle replay | 2 / 2 | 0 / 0 | 0 / 0 |

The changed costs have changed effects: H=A no longer pushes a redundant review
source; unchanged REWORK reuses one candidate; advanced-base transfer retains two
immutable candidates and conditionally deletes both after DONE. It cannot be
compared to deleting just one mutable slot as an equal-effect speedup. More native
source/settlement checks increase SQLite work. In all four settled idle cases the
new eligible-discard selection adds one connection and seven read statements,
with no transaction, row effect, Git launch or remote observation of its own.

Trace2 Git starts / child starts, BASE → replacement: ordinary publication
416/40 → 376/40; ordinary delivery 361/42 → 326/41; zero publication
414/39 → 329/32; zero delivery 339/30 → 285/22; same-base REWORK
907/91 → 868/90; advanced-base transfer 1160/115 → 1062/107;
advanced-base delivery 361/42 → 343/48. Settled idle is 33/6 on both sides.

## Lost-delete restart (separate paired sample)

The cut raises after the real successful remote branch deletion returns, before
its local acknowledgement. Restart includes construction of the new owner and
re-entry through exact report + DONE cleanup authority. Both settle without a
second push. This is observe-first recovery, not a synthetic success callback.

| Interval | Seconds | Git | Remote calls | Connections | Reads | B/C/R | Row effects |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| Publication | 4.701 / 2.913 | 382 / 342 | 17 / 17 | 194 / 223 | 1543 / 1777 | 100/20/1 · 113/23/1 | 34 / 40 |
| Delivery → lost delete result | 2.471 / 1.682 | 342 / 231 | 22 / 18 | 102 / 108 | 847 / 891 | 64/21/0 · 60/17/0 | 26 / 25 |
| Restart + exact retirement replay | .203 / .573 | 31 / 101 | 1 / 5 | 12 / 42 | 104 / 338 | 9/3/0 · 22/7/0 | 1 / 6 |
| Next ordinary idle iteration | .345 / .279 | 40 / 40 | 4 / 4 | 10 / 11 | 86 / 93 | 9/5/0 · 9/5/0 | 7 / 7 |

Restart remote calls are one/five `ls-remote`, zero pushes/fetches. Trace2
starts/child-starts for the cut are 359/41 → 254/37, restart 27/1 → 96/5,
and following idle 44/8 on both sides. The cut is deliberately at unequal local
cleanup progress: BASE already removed the local worktree/ref before deleting its
mutable upstream; replacement deletes the candidate first and still needs local
retirement. The larger replacement restart cost includes those remaining effects.

An initial experiment used only rediscovered cleanup targets after restart. BASE
had no discoverable resource after its worktree/ref deletion, so the resulting
empty cohort was **not** treated as completed replay. The recorded paired replay
instead uses the same exact admitted report/DONE endpoint on both sides. The
replacement's separate regression also exercises actual persisted cohort replay.

## Ref, metadata and row effects

Both sides begin with local `main`, control and their tracking refs, and only the
ordinary remote product/control branches. Names below omit per-fixture IDs.

| State | BASE additional remote refs | Replacement additional remote refs |
| --- | --- | --- |
| Ordinary review | mutable `devlegate/work/T-1`; generation ACK `refs/devlegate/publication/T-1/<execution>` | one ordinary `devlegate/candidate/T-1/<creator>` branch |
| H=A review | same mutable branch + ACK | none; report locates canonical product |
| Same-base second review | mutable branch; two ACK refs; independent recovery/workspace pin | one reused candidate; same independent recovery/workspace pin |
| Advanced-base second review | mutable branch; two ACK refs; recovery/workspace pin | two immutable candidates; recovery/workspace pin |
| DONE, ordinary or H=A | ACK remains | no candidate/work/ACK ref |
| DONE after REWORK/transfer | two ACK refs and recovery/workspace pin remain | independent recovery/workspace pin remains; no candidate/work/ACK ref |

Local review refs likewise contain the local work address on both sides. BASE
also creates the local ACK and remote work tracking ref; replacement creates only
candidate tracking refs as a normal Git push consequence. DONE removes local
work/tracking refs on both sides. Replacement's leased candidate deletion also
removes its tracking refs; BASE ACK refs persist locally and remotely. Technical
recovery/workspace pins persist locally/remotely on both sides: they prove retained
transfer source and restart/export availability independently of review publication.
They are not candidate aliases or generic retention counters.

The following is the historical file inventory of this candidate-cut sample;
schema 21's [pin replacement](native-pin-work.md) retires the remaining pin family.
Ordinary and H=A publication created 11 → 5 operation/pin metadata files. The five
retained files are worker intent/result/retirement and checkpoint intent/result.
Removed files are publication intent/result and the ACK pin's four files
(`intent.json`, `local.json`, `remote-intent.json`, `remote.json`). Same-base REWORK
creates 17 → 11 files: the independent source pin's four files, five worker and
checkpoint files, and two transfer/release records remain; the new generation's
six publication/ACK files disappear. Advanced-base creates 19 → 11: it additionally
eliminates predecessor-publication intent/result. None of these measured delivery,
retirement, replay intervals changes or removes an operation/pin metadata file.
Metadata retention is distinct from ref retirement.

Both ordinary initial publications add one cycle, execution, resource intent,
resource admission, custody and report publication, plus current workflow index
rows. Replacement adds one candidate and one execution-source row; H=A adds only
execution-source. A second same-base execution adds the same independent
execution/resource/publication and review disposition/transition rows on both
sides, plus one replacement source association without another candidate. Advanced
transfer also adds another candidate. Each delivery adds one delivery row and
one ACCEPT disposition on both sides; no candidate/source identity is removed.
Retirement monotonically updates its retained authorization/absence facts instead.
The table's row-effect counts include those updates and coordinator/index effects,
not just INSERT row-count deltas.

## Retained dispositions and actual owner selection

`--scenarios retained-101` is a replacement-only workload. It uses the regression's
lower-boundary native owner admission helper for independently attributed exact
source consumers. These are not parallel scheduler admissions: the actual serial
review barrier refuses their lifecycle publication while the creator is in review.
Each then runs real owner DROP, including immutable disposition/report evidence,
worker/custody/source/pin checks, local retirement and native cycle closure. No
SQL row, trigger, custody release, terminal result or remote observation is faked.
Supplied worker/checkpoint evidence belongs to fixture setup at the same native
boundary as the owner regressions; this is not a measurement of worker process
execution or ordinary workspace formation for 101 workers.

The original review holds the candidate used by 101 closed DROP consumer cycles.
An independently created same-H candidate is dropped with a real cut after native
closure and before candidate release. Restart's ordinary owner iteration must
select and remove only that eligible candidate, past the 101 retained dispositions.
The utility asserts the native pending selection, both candidate outcomes and
exact remote absence. Actual ACCEPT/DONE of the original creator then releases
the last shared candidate. No candidate/work/ACK refs remain remotely; ordinary
product/control ancestry and the independent DROP pins/dispositions remain.

| Interval | Seconds | Git | Remote calls | Connections/reads | B/C/R | Row effects |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Original publication | 3.143 | 342 | 17 | 223/1777 | 113/23/1 | 40 |
| Populate 101 real retained DROP dispositions | 266.596 | 24848 | 1818 | 15556/123539 | 7272/1111/101 | 1920 |
| Eligible source and DROP closure cut | 2.740 | 300 | 21 | 196/1552 | 90/13/1 | 23 |
| Restart owner selects eligible effect | .313 | 51 | 5 | 20/158 | 9/2/0 | 4 |
| Creator exact delivery + final release | 2.696 | 357 | 24 | 127/1007 | 73/28/0 | 37 |

Remote fetch/ls-remote/push counts respectively are 4/11/2, 404/1313/101,
4/15/2, 0/4/1 and 3/18/3. Trace2 Git/child starts are 376/40, 28397/3044,
349/44, 57/6 and 358/43. The population interval includes the lower-boundary
fixture's control push launches and deliberate failed lifecycle attempts; its
101 rollback statements are not 101 failed terminal effects. It inserts 101
each of cycle, execution, execution-source, resource intent/admission/custody and
cycle-discard, creates 707 independent worker/checkpoint/pin metadata files and
202 local disposition/inspection refs. Eligible preparation creates seven more
files and two local refs. Selection and delivery create/change/remove no metadata
files. After final delivery there are 102 DROP disposition refs and 102 exact
inspection pins, with neither disposable work ref; these have independent readers
and are not remote publication ACKs. Full before/after inventories remain in JSON.
Selection includes its explicit outcome/assertion reads; it is a complete owner
iteration with an eligible effect, not the SQL-only filter's isolated cost.

There is no equivalent BASE independent candidate-consumer guarantee, so this
workload does not claim a baseline latency/remote-call comparison. The mixed owner
regressions additionally cover RESET/DONE with committed-absence restart,
ABANDONMENT retained by a real failed consumer then released by that consumer's
RESET, and DROP/DONE with independently readable pin retention. The abandonment
case settles candidate absence through RESET, restarts with no candidate pending
work, and verifies that the retained local cleanup projection still becomes retired.

### Fixture choice and limits

An earlier attempted ordinary-loop 101-source workload fast-forwarded a worker's local
work ref to old H after RESET. The owner correctly refused it at post-worker
`require_local`: the ref differed from its independent generation receipt. This
was not a successful measurement. Fresh RESET workspaces start at the
product base; ordinary owner checkpoint formation also attributes newly created
commits to their execution. Neither changing that formation nor forging resource
receipts is an acceptable way to manufacture equal-H retained cycles for a cost
fixture. That unsupported fixture was replaced by the explicit lower-boundary
source-admission / actual DROP / ordinary owner-selection workload above.
These samples do not measure real worker process cost, hosted CI,
network/provider latency, GC or packing cost.
The script is retained to reproduce these same proof boundaries. Hosted validation
on the actual published checkpoint remains independently reviewer-owned.
