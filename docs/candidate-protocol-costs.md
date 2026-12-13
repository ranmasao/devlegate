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

Ordinary and H=A publication create 11 → 5 operation/pin metadata files. The five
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

## Limits still requiring evidence

This comparison covers normal publication, H=A, reuse, advanced-base transfer,
delivery, retirement and a real lost-delete restart. It does **not** yet measure
mixed-disposition owner cohorts, a 101-retained-source owner idle workload,
operation-held deferred consumers, or repeated foreign/UNKNOWN cleanup attempts.
The SQL pre-bound filtering regression is not substituted for those owner costs.
Nor does this sample measure canonical-forward H no-op separately from H=A,
real worker process cost, hosted CI, network/provider latency, GC or packing cost.
The script is retained to reproduce and extend these same proof boundaries;
remaining cases and final whole-assignment validation are still required.
