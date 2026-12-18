# In-place cycle installation: implementation WIP

This is the current schema-19 application boundary. It is **not the completed
G5c.2 milestone**. Changed gitlinks currently refuse before application.
Attempt-scoped dependency application/recovery and dependency-specific disposition
remain necessary. Changed attributes now expand the native raw-conversion scope;
the implemented boundary and remaining process/IPC proof are described below.
Do not treat these refusals as authorization to reconstruct the cycle checkout.
There is no production migration or compatibility reader for schema 18.

## Native application and authority

The existing `TransferTransaction` still computes/imports exact C and independently
retains H. Active update-base, advanced reviewed REWORK, report-only/zero-delta
and renewed targets share `ResourceBinding.install_transfer`. Same-base
continuation and independent candidate delivery retain their existing paths.
The source execution, worker retirement, cycle custody, assignment/target and
exact candidate authority remain separate obligations.

Installation does not retire custody, remove/add the checkout, initialize all
submodules, reset, clean, or copy the workspace. It uses
`git read-tree -m -u H C` followed by an expected-old direct cycle-ref update.
Native files/index are already C before the ref transaction. The original path,
registration and administrative directory remain in place. H=C and different
commits with equal trees skip read-tree; H=C also skips the ref update.

`NativeApplication` derives the affected set from the actual H-to-C raw tree
change, without rename inference. It checks affected index flags, actual native
raw preimages, modes and symlinks, and the affected hierarchy, including ignored
occupants inside a directory that would be replaced. Unchanged paths are not
copied or hashed for extra witnesses. Native index validation is read-only.
Unchanged initialized dependencies use the existing recursive verification;
installation does not reinitialize them.

Native `cat-file --filters` supplies exact affected regular-file bytes, including
CRLF/encoding/ident policy. Binary output stays binary through the existing Git
runner and owner/shutdown wrapper. Normalized tree equality cannot substitute for
raw equality. An external affected filter or executable post-index-change hook
refuses before application rather than admitting unbounded external effects.
Affected hardlinked regular files also refuse. `core.ignoreStat` refuses before
effects because it can hide affected index entries. Sparse-checkout application refuses
because a read-tree may apply sparse patterns outside the H-to-C change scope.
Meaningful unaffected index flags
and surviving raw/ignored files remain untouched by the two-tree operation.
The existing clean-source and forced-preservation admission policies are not
broadened to accept dirty sources.

No independent copy is required for this bounded supported cut: affected raw
preimages must equal deterministic native materialization of immutable retained
H, and unknown raw edits cannot be overwritten. There is no automatic rollback
or attempt to restore lost material after a partial native failure. Wider
dependency cases have not been admitted under this argument.

### Changed attribute scope

For changed `.gitattributes`, H/C tree metadata identifies the potentially
affected subtrees and attribute ancestors. Git observes each immutable policy
using only those ancestor attribute blobs in temporary observation storage and
an empty private index. The child runs from that storage with the original Git
administration and repository configuration, including info/global attributes;
relative `core.attributesFile` retains its original meaning. Merely changing
`--work-tree` while leaving Git's cwd in the live checkout is insufficient:
`cat-file --filters` can still read live attributes there. No newer `attr.tree`
or `--attr-source` interface is used. These mechanisms (`read-tree`, `check-attr`,
`cat-file --filters`, `update-index --index-info`, pathspec-file `restore`) are
available at the Git 2.31 minimum; this sample was exercised with Git 2.56.1,
not an independently supplied 2.31 binary.

Only regular entries whose native C blob conversion actually differs between
H/C policies expand the raw effect set. Attribute tuple differences alone can
overstate that set, e.g. an inactive EOL rule or an unchanged nested override.
Unchanged gitlinks/symlinks do not acquire a conversion effect. There is no raw
workspace scan or copy: tree metadata and immutable blobs establish scope.
External filters refuse before conversion execution. Effective `text`, legacy
`crlf`, `eol`, `ident` and `working-tree-encoding` are observed along with filter
policy. Live affected attributes must match the applicable immutable policy.
FSMonitor/untracked-cache optimizations are disabled for native proof/effects.

Native unpack may use H attributes for a changed C blob and leaves equal entries
alone. After an exact C index is observed, only exact C-blob bytes under H or C
policy are a resumable conversion cut. A third raw value, missing entry, unsafe
hierarchy or incomplete changed-blob unpack holds. For entries still requiring
conversion, targeted `update-index --index-info` keeps C's mode/object while
invalidating their stat cache; ordinary `restore --worktree --source C` receives
only those NUL-delimited paths, without a force flag. `restore` alone can trust
the unchanged entry's stat cache and leave H's raw bytes. Reopen reobserves
every relevant entry and rematerializes only the remaining exact known conversion;
completed entries, unaffected index flags and unrelated raw/ignored bytes survive.

The existing attempt/C/policy intent admits these deterministic native effects;
`applied` still requires the complete C raw/index postcondition. A separate
per-file durable progress counter would not improve the raw observation proof.
No preimage copy is needed: exact affected preimages and intermediate conversions
are reproducible from independently retained H/C blobs and witnessed policy.
Temporary observation files contain only attribute blobs and an empty index, not
operator preimages, another registered checkout or ownership evidence. Unknown
temporary observation remnants grant no settlement or deletion authority.

## Relational intent and observable cuts

The existing `workspace_installation` row still binds attempt, cycle workspace,
source execution/checkpoint, target execution/base, assignment and origin.
`source_removed` and its source-removal/recreation constraints are removed.
The additional scalar columns are:

| Fact | Writer, readers and meaning |
| --- | --- |
| `candidate` | Exact imported C, admitted before native mutation; existing installation/worker/source-attribution readers consume it. |
| `application_policy` | SHA-256 witness of relevant native materialization configuration and effective affected conversion attributes; not unrelated configuration, relocation-dependent paths, serialized operational state or candidate authority. Recomputed before effects and settlement. |
| `applied` | Owner observed exact C normalized index and affected raw material. It is not a source-removal or worker-completion observation. |
| `settled` | Correct cycle ref, native index/material and existing dependency postconditions were observed. Actual execution admission remains separate. |

Candidate and application identity publish together under the existing owner
revision/current-permission transaction. SQL checks require complete application
identity with C, C before `applied`, and `applied` before settlement. Immutable
identity and monotonic/no-delete triggers retain these facts. A different
installation cannot supersede an admitted unsettled application. Untouched
attempt supersession retains the existing permission rules.

Reopen observes first. Exact H index/raw material may finish its admitted native
application. Exact C index/raw material skips read-tree and may finish the H-to-C
ref CAS or settle its lost acknowledgement. A mixture, unknown index, foreign
ref, unsafe current registration/topology or changed materialization policy holds, preserving actual files,
index and independent roots. Neither a clean HEAD nor C's tree alone settles an
application. An `applied` result whose actual material changes cannot be reapplied.

Custody is logical, not durable device/inode continuity. A coherent stopped copy
with repaired registration and exact admitted H or C material can reopen the same
attempt. Current registration, reverse registration, common directory, direct
ref, locks, index and raw material are still observed. Uninterrupted preservation
tests assert unchanged inodes as evidence of absent replacement effects, not as
authority after restart. Affected hardlink aliasing still refuses operation-locally.

`require_unlaunched_install` consumes `applied`/settled evidence plus the exact
existing release claim and durable absence of worker admission. Historical source,
worker START, effective base and review attribution stay distinct. The next
unlaunched installation can become a source without nonexistent removal evidence.

For a subsequent pending installation sourced from that settled, unlaunched
execution, explicit RESET keeps launch-absence proof bound to pending H. The
retirement journal separately samples physical occupancy, possibly C after the
subsequent ref CAS; its exact ref/registration lease is not weakened. Both H/C
remain independently pinned through worktree/ref retirement acknowledgement loss.
SQL-settled installation with transfer progress/release not yet recorded is not
an unsettled application. RESET diagnoses that cut and asks for continuation of
the exact current transfer to finish custody release; normal observe-first replay
does so without another application or worker launch against a renewed target.

Partial-effect HOLD itself grants no RESET/DROP/cleanup permission. Explicit
ticket RESET now samples the exact admitted installation attempt into its
immutable, revision-CAS-bound intent. It uses the independently retired source
execution, proves target worker admission/journal absence and current registered
H/C direct-ref occupancy, and keeps the existing dirty-discard scan for unknown
repositories, special files, mounts, unsafe module administration and locks.
The existing reset WAL samples the observed registration/head before retirement,
then reobserves that slot before each effect. Stale/foreign slots refuse. Before
removal it roots both exact H and imported C separately through existing pin
receipts; C does not replace the source execution's H pin. A lost removal/ref
acknowledgement reopens that same reset journal. No successful application or
worker completion is synthesized: the application row remains unsettled, while
the independently released custody records terminal disposition. Source packaging
does not mistake that retired generation for a live pending application. Changed
dependency transitions and their disposal still require the unfinished dependency
contract below.

## Removed and retained costs

Removed installation mechanisms are source retirement, absence reobservations,
worktree registration/rematerialization, blanket dependency initialization and
their source-removal SQL observation. Candidate-current callbacks no longer
reopen the same immutable computation at every nested native boundary. Imported
C/tree and its exact authorization are carried along the uninterrupted owner
path. Storage release consumes the just-proved checkout and committed application
settlement instead of repeating all checkout/source/dependency proofs.

Retained observations have concrete consumers: assignment/remote freshness at
application/ref boundaries and returned authority; independent local/remote H
pin observations; source/worker provenance; direct-ref CAS; current registered
checkout identity; native H/C index/material checks; recursive unchanged
dependency validation; and exact scratch release validation. Raw checks currently
repeat within the bounded application path, and regular-file mode policy is read
per checked entry in that historical sample; current code reads it once with the
other materialization policy. These are local cost follow-ups, not a generic proof cache or
new Git client. The existing four-route measurement in
`tests/test_rework_handoff.py::test_reviewed_route_effect_measurement` remains the
reproducible comparison; historical schema-18 results are in
[aggregate computation work](aggregate-transfer-work.md).

## Comparable four-route observation

Reproduce the existing fixture without unrelated routes:

```sh
./dev test -q -s \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-False]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-True]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-net-zero]' \
  'tests/test_rework_handoff.py::test_reviewed_route_effect_measurement[advanced-base-resolved]' \
  --tb=short
```

One serial Linux / Git 2.56.1 / Python 3.14.10 sample of this WIP:

| Whole advanced route | Unchanged | Changed | Net-zero worker result | Real resolution |
| --- | ---: | ---: | ---: | ---: |
| Git commands, schema 18 reference → current | 870 → 603 | 870 → 603 | 830 → 563 | 1111 → 842 |
| Local read / mutation | 550 / 30 | 550 / 30 | 514 / 28 | 771 / 41 |
| Remote read / write | 20 / 3 | 20 / 3 | 19 / 2 | 27 / 3 |
| SQLite read-only / writable connections | 354 / 27 | 354 / 27 | 321 / 24 | 499 / 33 |
| Schema validations | 362 | 362 | 326 | 505 |
| Changed rows including triggers | 49 | 49 | 42 | 56 |
| Python fsyncs | 52 | 52 | 52 | 52 |
| Elapsed seconds | 6.740 | 6.406 | 5.116 | 7.720 |

The fixture instrumentation is unchanged. The schema-18 reference is retained
historical evidence, not a rerun of an old runtime. Native Git children and
Git/SQLite-internal fsyncs remain excluded. Local remotes are disposable; worker
outcomes are supplied at the supervisor seam. Measurements include fixture
identity observations and owner resolution admission, not real hosted transport
latency. These counts establish removed work; the elapsed samples do not establish
an end-to-end speedup. This fixture has no changed dependency or changed attributes
and does not establish support for those refused cases.

The three clean advanced routes share these transfer phases. Here SQL is RO/W,
remote is read/write, and row changes include triggers:

| Boundary, clean / resolved | Local reads | Local mutations | Remote | SQL | Schema checks | Row changes | Python fsync | Git elapsed seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Computation + source proof | 50 / 179 | 6 / 11 | 1:0 / 5:0 | 18:1 / 92:2 | 19 / 94 | 1 / 4 | 11 / 11 | .414–.418 / .850 |
| Handoff + exact import | 52 / 86 | 4 / 6 | 5:0 / 8:0 | 28:1 / 47:2 | 23 / 39 | 1 / 2 | 0 / 0 | .182–.222 / .317 |
| Retention/pin | 30 / 30 | 2 / 2 | 2:1 / 2:1 | 4:0 / 4:0 | 4 / 4 | 0 / 0 | 20 / 20 | .120–.138 / .122 |
| Installation | 122 / 132 | 4 / 4 | 5:0 / 5:0 | 30:3 / 30:3 | 29 / 29 | 3 / 3 | 0 / 0 | .259–.359 / .329 |
| Exact storage release | 31 / 35 | 0 / 0 | 0:0 / 0:0 | 3:0 / 5:0 | 3 / 5 | 0 / 0 | 5 / 5 | .082–.100 / .088 |

Installation is 131 clean Git calls versus the reference 333: the old 305 local
reads / 9 local mutations / 19 remote reads become 122 / 4 / 5. SQL connections
become 30/3 versus 132/3 and schema checks 29 versus 125. The four modifying
commands are two fresh product fetches in assignment checks, the native two-tree
application and the expected-old cycle-ref transition. There is no checkout
removal/addition, dependency initialization, installation write-tree or full
workspace copy. Five repeated hook/policy checks and the bounded repeated raw/index
checks are included, rather than omitted as testing overhead. These historical
WIP counts precede the policy-only replay correction below.

Computation retains one isolated init, detached B checkout, aggregate no-commit
pick, tree/object/HEAD formation and one exact local import. The actual resolution
adds its existing source stage and exact authorization checks. Source retention
still creates the independent local pin and leased remote pin; later worker
formation independently roots C through START's last consumer. Metadata retains
attempt/release files, pin evidence, worker/checkpoint/report/review records and
the new scalar installation row; no backup/preimage file is created. Scratch
release remains independent and does not erase unknown resolver storage.

Remaining clean lifecycle contributes 265 local reads, 14 mutations, 7/2 remote
reads/writes, 269/22 SQL connections, 282 validations, 44 changed rows and 16 Python
fsyncs. Net-zero lifecycle contributes 229/12 local reads/mutations, 6/1 remote,
236/19 connections, 246 checks and 37 rows; resolved contributes 309/18, 7/2,
319/26, 332 checks and 47 rows. Separate test identity observation contributes
two read-only SQL connections, two checks, no Git and no row changes in every case.

Whole clean SQL execute verbs are PRAGMA 1197, SELECT 1889, BEGIN 184, INSERT 18,
DELETE 2, WITH 5, UPDATE 28; trace verbs are PRAGMA 381, SELECT 1889, BEGIN 184,
COMMIT 38, INSERT 26, DELETE 2, WITH 5, UPDATE 41, ROLLBACK 7. Net-zero execute
verbs are PRAGMA 1080, SELECT 1715, BEGIN 172, INSERT 17, DELETE 2, WITH 5, UPDATE
22; trace adds COMMIT 35, INSERT 24, UPDATE 29, ROLLBACK 7 with PRAGMA 342 and
the corresponding other counts. Resolved execute verbs are PRAGMA 1658, SELECT
2613, BEGIN 245, INSERT 21, DELETE 2, WITH 6, UPDATE 32; trace adds COMMIT 49,
INSERT 29, UPDATE 45, ROLLBACK 10 with PRAGMA 528. These are Python/trace calls,
not counts of independent transactions. The fixture prints per-phase verbs too.
Installation itself uses 101 execute PRAGMAs, 174 SELECTs, 19 BEGINs and three
UPDATEs; trace records 29 PRAGMAs, 174 SELECTs, 19 BEGINs, five COMMITs, six UPDATEs
and two ROLLBACKs, unchanged between clean and resolved.

Warm startup is separate: two local reads, 2/1 SQL connections, three validations,
no changed rows/fsyncs, .022–.024 seconds. Background is 28 local/two remote reads,
no Git mutation, 5/1 connections, three validations, one row and no Python fsyncs,
.118–.188 seconds. These do not launch a worker. Source/test delta at this WIP
boundary, including new files and excluding documentation, is production
364 added / 70 removed (net +294) and tests 313 added / 29 removed (net +284).
The extra code supplies native proof/refusal and SQL constraints; this is a
mechanism/cost reduction, not a code-size reduction or complete G5 acceptance.

## Remaining proof and implementation

### Policy-only replay / explicit RESET continuation sample

The same four-route command above was rerun after removing durable physical
witnesses and binding only relevant materialization policy. The fixture and
effect classification are unchanged; these routes do not execute RESET.

| Metric | Unchanged | Changed | Net-zero | Resolved |
| --- | ---: | ---: | ---: | ---: |
| Whole-route Git commands | 601 | 601 | 561 | 835 |
| Local reads / mutations | 548 / 30 | 548 / 30 | 512 / 28 | 764 / 41 |
| Remote reads / writes | 20 / 3 | 20 / 3 | 19 / 2 | 27 / 3 |
| Whole-route elapsed seconds | 5.367 | 5.399 | 5.296 | 7.064 |
| Installation local reads / mutations / remote reads | 120 / 4 / 5 | 120 / 4 / 5 | 120 / 4 / 5 | 125 / 4 / 5 |
| Installation Git elapsed seconds | .267 | .327 | .352 | .339 |

Installation is now 129 clean / 134 resolved Git calls. Reading file-mode policy
once instead of per affected regular entry removes two clean / seven resolved
reads compared with the earlier WIP sample. All SQL connection, schema-validation,
statement/trace/row and Python-fsync counts in that sample remain identical.
Computation/import, retention, storage release and remaining lifecycle phase
counts are unchanged; the difference is entirely in installation local reads.
Warm startup remains two local reads, SQL 2/1, three validations and no changed
rows/fsyncs (.011–.024 seconds). Background remains 28 local/two remote reads,
SQL 5/1, three validations, one row and no Python fsyncs (.122–.182 seconds).
No new application copy, checkout reconstruction or dependency effect is present.
As before these are structural counts, not an end-to-end latency claim.
Cumulative production delta at this continuation is +497/-90 (net +407), tests
+532/-34 (net +498), including retained task changes and excluding documentation.
Representative changed-dependency/attribute measurements remain unavailable
because those effects are still refused, not implemented.

The changed-attribute continuation above uses the existing Git client and
supported-minimum interfaces rather than introducing an attr-source fallback.
Real native tests cover changed conversion scope, inactive/nested overrides,
relative external filter refusal, hidden/raw overlap, loss after unpack/cache
invalidation/conversion and actual partial conversion I/O failure. Advanced REWORK
also exercises these effects through the actual SQLite installation/worker path,
with original checkout administration, ignored environment bytes and historical
source retained. Process/IPC cuts for this new effect remain to be completed.

- Replace the changed-gitlink refusal with bounded changed/add/remove/rename
  dependency materialization, independent required roots and attempt-scoped
  typed recovery facts. Do not recursively replace dirty/occupied dependencies.
- Complete changed-attribute process/IPC interruption/disposition proof and
  independently exercise the supported-minimum Git binary where available.
- Extend the now bounded explicit RESET contract to changed-dependency effects
  when their application facts are implemented; complete other affected
  disposal/status/inspection/source-packaging consumers.
- Complete real process/IPC interruption and disposal coverage at these new cuts,
  including required dependency effects, before claiming the milestone.
