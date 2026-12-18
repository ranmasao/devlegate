# In-place cycle installation: implementation WIP

This is the current schema-19 application boundary. It is **not the completed
G5c.2 milestone**. Changed initialized and safely removable gitlinks now have
attempt-scoped native effects and recovery. Additions and path/admin-name renames
remain gated before application; their initialization contract is unfinished.
Changed attributes expand the native raw-conversion scope. The implemented
boundaries and real process/IPC proof are described below.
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
raw equality. Targeted restore uses global `--literal-pathspecs`: NUL framing
alone does not stop bracket/glob/magic-prefix paths selecting unrelated files.
Scope/index diffs explicitly use `--ignore-submodules=none`; local ignore settings
cannot hide affected gitlinks. An external affected filter or executable post-index-change hook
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
or attempt to restore lost material after a partial native failure. The bounded
dependency extension below admits changed/removal effects under the same argument;
addition/rename initialization is still unfinished.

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
and removal dependency disposition now uses the typed contract below; addition/
rename initialization remains unfinished.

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
That sample predates the changed-attribute implementation and measurement below.
Changed-dependency measurements remain unavailable because those effects are
still refused, not implemented.

The changed-attribute continuation above uses the existing Git client and
supported-minimum interfaces rather than introducing an attr-source fallback.
Real native tests cover changed conversion scope, inactive/nested overrides,
relative external filter refusal, hidden/raw overlap, loss after unpack/cache
invalidation/conversion and actual partial conversion I/O failure. Advanced REWORK
also exercises these effects through the actual SQLite installation/worker path,
with original checkout administration, ignored environment bytes and historical
source retained. The real-owner exit and IPC disposition cuts below extend this
proof beyond Python exception injection.

### Attribute effect ownership, interruption and compatible Git proof

`ResourceBinding.install_transfer` now enters `observe_policies` for its
uninterrupted application region. Immutable H/C attribute files and private empty
indexes are created once for that region; live config/info/global attributes are
still observed at each policy boundary. This scope ends before worker authority
is returned. It is observation scratch, not a durable witness or raw backup.
Native unpack and targeted restore explicitly disable submodule recursion; a
repository's `submodule.recurse=true` cannot enlarge those admitted effects.

`test_attribute_installation_real_owner_exit_reopens_exact_native_cut` forks the
owner and uses `os._exit` immediately after real native unpack, index stat-cache
invalidation, raw conversion, or SQL settlement. There is no Python unwinding,
scratch cleanup or synthetic SQL rollback. A new owner acquires custody and
continues that exact attempt without another unpack, performs only still-needed
raw conversion, settles C, and launches the exact admitted execution once. The
test checks the original registration/admin/path identities, ignored environment
bytes, independent historical H, and untouched operator index.

Its overlap case adds unapproved raw bytes after the lost unpack acknowledgement.
Replay holds without changing those bytes/index or admitting a worker. Actual
Unix-socket RESET admission runs on the serialized owner, names the exact pending
attempt and leaves the material in place until explicit disposition. A reopened
owner then retires only that admitted slot and independently pins H and C; the
unsettled application remains unsettled evidence. Existing native tests also
exercise a genuine partial conversion I/O failure and exact per-path resumption.

The renewed-target RESET regression separately covers an unlaunched installed
source H followed by a second candidate C != H, including loss after the second
ref CAS and retirement worktree/local-ref acknowledgements. Source launch absence
remains bound to `pending.checkpoint` H, while the journal samples physical C for
conditional deletion. It also checks the SQL-settled/progress-not-recorded cut:
that is not `pending_application`; RESET instructs the caller to continue the
exact transfer to record release rather than inventing unsettled application
authority.

Supported-minimum native proof used upstream Git **2.31.8** from
`https://www.kernel.org/pub/software/scm/git/git-2.31.8.tar.xz`, archive SHA-256
`c7a0c77fa63de669494b10a6b2a7f85d1e9ba69add501c89e035a36ded14d1d5`.
In an external temporary build directory, build `git`, `git-submodule`,
`git-sh-setup`, `git-sh-i18n`, `git-submodule--helper`, `git-upload-pack` and
`git-receive-pack` with:

```sh
make -j4 CFLAGS='-O2 -std=gnu99' NO_TCLTK=YesPlease NO_GETTEXT=YesPlease \
  NO_CURL=YesPlease NO_EXPAT=YesPlease NO_OPENSSL=YesPlease \
  git git-submodule git-sh-setup git-sh-i18n git-submodule--helper \
  git-upload-pack git-receive-pack
env PATH="$GIT_231_BUILD:$PATH" GIT_EXEC_PATH="$GIT_231_BUILD" \
  ./dev test -q tests/test_workspace_application.py --tb=short
```

All 34 native application regressions passed with that binary, including
attributes, partial conversion, initialized unchanged dependency/raw index
preservation with recursion configured, and the explicit nonrecursive commands.
The old source needs `-std=gnu99` with this host's newer C compiler; its default
C dialect rejects Git's historical `struct thread_local` identifier. This is a
test-tool build setting, not a product compatibility path. The native application
proof does not claim whole-service Git-2.31 coverage or changed-gitlink support.

### Refreshed equivalent route and attribute-effect sample

Use the four-route command above plus
`test_reviewed_route_effect_measurement[advanced-base-attributes]`. Serial
Git 2.56.1 / Python 3.14.10 samples after the owner policy scope and explicit
nonrecursive commands (attribute row refreshed after sharing its initial policy
and conversion-scope scratch):

| Metric | Unchanged | Changed | Net-zero | Resolved | Changed attributes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whole-route Git commands | 601 | 601 | 561 | 835 | 699 |
| Local reads / mutations | 548 / 30 | 548 / 30 | 512 / 28 | 764 / 41 | 640 / 36 |
| Remote reads / writes | 20 / 3 | 20 / 3 | 19 / 2 | 27 / 3 | 20 / 3 |
| Whole-route elapsed seconds | 5.169 | 5.750 | 5.264 | 6.895 | 5.603 |
| Installation local reads / mutations / remote reads | 120 / 4 / 5 | 120 / 4 / 5 | 120 / 4 / 5 | 125 / 4 / 5 | 212 / 10 / 5 |
| Installation Git elapsed seconds | .299 | .343 | .316 | .362 | .484 |

Ordinary application counts and all prior phase SQL/row/fsync counts remain
unchanged. The changed-attribute fixture changes root policy for unchanged worker
blobs. Its additional 92 local reads and six mutations are confined to
installation: enumeration/conversion of immutable attribute scope, four scratch
empty-index creations, one targeted stat-cache invalidation and one targeted
restore. The ordinary two-tree unpack and expected-old cycle-ref CAS remain;
there is no worktree removal/addition, dependency initialization or full copy.
The four scratch creations comprise shared H/C policy enumeration/conversion-scope
comparison and the owner-region H/C policy storage. Repeated current conversion
observations still have concrete preservation/postcondition consumers; no generic
cache suppresses them across effects or restarts.

Attribute installation has the same 30 read-only / three writable SQL connections,
29 schema checks, three changed rows, zero Python fsyncs and statement counts as
ordinary installation (execute: PRAGMA 101, SELECT 174, BEGIN 19, UPDATE 3;
trace: PRAGMA 29, SELECT 174, BEGIN 19, COMMIT 5, UPDATE 6, ROLLBACK 2).
Its whole-route SQL matches the ordinary unchanged case: 354/27 connections,
362 validations, 49 changed rows and 52 Python fsyncs. Computation/import,
retention/release, lifecycle and test-observation phases match the ordinary
case above. Warm startup remains two local reads, SQL 2/1, three validations,
no changed rows/fsyncs (.014–.024 seconds); background remains 28 local/two remote
reads, SQL 5/1, three validations, one row and no Python fsyncs (.141–.179 seconds).
These are equivalent effect counts, not a latency or changed-dependency claim.
Cumulative source delta against the admitted base at this sample is production
+761/-92 (net +669), tests +1095/-37 (net +1058), excluding documentation.
The additional native proof obligations increase code; no source-size
simplification is claimed.

### Current changed/removal dependency boundary

`workspace_dependency` is an immutable installation child relation, keyed by
`(attempt, path)`. Scalar source commit, target object, native policy and checked
`effect` (`change` or `remove`) publish atomically with C under the existing
revision/current-custody transaction. Removal's target is constrained to Git's
empty tree, not represented as a fictitious commit. Inserts require admitted C
and unapplied installation; update/delete triggers preserve the evidence.
Replay cannot add, drop or rewrite dependency identities. The parent `applied`
result requires every dependency's complete native postcondition too.

Affected initialized modules require detached H/C HEAD, exact safe administration
derived from immutable `.gitmodules`, and native H/C index/raw state. Outer unpack
disables recursion; changed modules recursively use bounded native application
and a detached-HEAD expected-old CAS. Outer-C-index/nested-H, nested-C-index/
nested-H and nested-C/outer-H-ref cuts reopen without repeated completed unpack.
Unchanged dependencies retain normal verification and are never initialized again.
A genuine partial nested unpack with third raw bytes holds in place.

Removal proves all affected tracked preimages and absence of untracked/ignored
occupants within that removed module. It natively unpacks H to the empty tree,
recursively handles required removals, and detaches only the now-empty Gitfile
and directory. Module administration remains until actual cycle retirement.
An interrupted empty attachment requires exact source-derived admin, detached H
and empty index; foreign repositories/unknown occupants refuse. Cycle path,
registration/admin and surviving ignored outer material remain intact. No copy
is needed: overwritten/removed preimages are deterministic retained-H material;
independent raw occupants refuse.

Direct `refs/devlegate/dependencies/<commit>` roots in the **outer** object database
retain nested H/C commits and recursive gitlink closures. Native object-only fetch
and expected-absent root creation use no alternates, hardlinks or working-byte
backup. Existing source/START pin creation extends retention to unchanged
dependencies as well. These local refs retain objects without granting candidate,
execution, worker or deletion authority; they remain for historical consumers.
No new root-GC policy or remote nested-ref replication is claimed.
If the exact admitted nested object is absent locally, acquisition may fetch that
object from an existing module's configured origin, with no tag, FETCH_HEAD,
recursive checkout or branch/ref update. Attempts are bounded by distinct existing
origin URLs; unavailable exact objects hold before workspace application. The
native regression checks that acquisition alone leaves module HEAD, refs and raw
files unchanged before independently rooting the imported commit.

Pending `ResourceBinding` replay substitutes exact affected native observations
for physical-HEAD recursive verification, retaining normal proof elsewhere.
Explicit RESET derives expected admin slots from admitted source mappings,
including removed modules, and requires exact detached-H/empty-index evidence for
an empty attachment. The existing discard scan, worker retirement/launch absence,
sampled slot and owner revision/ref leases still govern disposal.
`tools.ticket_source.prepare_submodules` reads independent nested roots after
actual worktree/admin retirement and recursively keeps the outer retention source.
Change Explorer remains structural for gitlinks; it never saves nested WIP in an
outer checkpoint. Settled effects use normal retirement; pending ambiguity grants
no DROP/ABANDONMENT or successor launch by inference.

Native tests cover nested recursion, independent roots after actual Git worktree
retirement and GC, historical packaging, dirty/ignored/untracked refusal, literal
restore/replay, and genuine partial nested I/O. Service tests cover actual owner
exit after nested index/HEAD and removal, plus real-socket RESET after overlap
and independently authorized retirement. The CAS replay regression keeps normal
replay and a separate `cas-reset` case for authorized pending-C RESET without
target worker admission or publication.

Minimum-Git service testing exposed an older `ls-tree --format` use in
`git.path_object`; it now parses ordinary NUL-delimited literal `ls-tree` output.
The source build needs `GIT_TEMPLATE_DIR=/usr/share/git-core/templates` for service
fixtures expecting standard `info/exclude`. This is a test environment setting,
not a product fallback. Exact validation scope/results belong in the worker report.

### Refreshed dependency cost sample

Use the four advanced measurement nodes above plus suffixes
`[advanced-base-dependency]` and `[advanced-base-removed-dependency]`. These latter
fixtures initialize an old dependency before measurement, then advance/remove its
product gitlink. Linux / Git 2.56.1 / Python 3.14.10, serial sample:

| Metric | Unchanged | Changed | Net-zero | Resolved | Changed dependency | Removed dependency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Whole-route Git | 603 | 603 | 563 | 837 | 753 | 729 |
| Local reads / mutations | 550/30 | 550/30 | 514/28 | 766/41 | 693/37 | 671/35 |
| Remote reads / writes | 20/3 | 20/3 | 19/2 | 27/3 | 20/3 | 20/3 |
| Elapsed seconds | 5.029 | 6.150 | 4.698 | 6.816 | 6.210 | 5.263 |
| Installation local reads / mutations / remote reads | 120/4/5 | 120/4/5 | 120/4/5 | 125/4/5 | 198/9/5 | 228/7/5 |
| Installation Git seconds | .257 | .319 | .300 | .326 | .558 | .487 |

Ordinary installation remains 129 calls versus reference 333. The two added
ordinary whole-route reads enumerate immutable gitlinks for source/START pin
retention. SQL connections/schema/statement/row/fsync counts remain those in the
prior sample for the first four routes. Dependency routes use ordinary 354/27
connections, 362 validations and 52 Python fsyncs, adding one dependency row:
50 changed rows; installation 30/3, 29 validations, four changed rows. Execute
counts add one SELECT and INSERT (whole SELECT 1890, INSERT 19; installation SELECT
175, INSERT 1); trace adds one SELECT/two INSERT observations (whole INSERT 28).
Other verbs match the ordinary sample. No additional SQL connection is opened.

Changed dependency phases are computation/source 55/6 local reads/mutations,
handoff/import 52/4, retention 47/4, application 198/9, release 31/0 and remaining
lifecycle 310/14. Removal is respectively 55/6, 52/4, 40/4, 228/7, 31/0 and 265/14.
Remote/SQL phase counts stay ordinary; the child row belongs to application.
Test-only observation remains two SQL read connections, no Git/effect. Startup
remains two local reads, SQL 2/1, three validations, no rows/fsync (.019–.023 s);
background remains 28 local/two remote reads, SQL 5/1, three validations, one row,
no fsync (.152–.170 s).

Changed application adds exact C object import/root creation, import into the
existing module, bounded nested unpack and nested HEAD CAS. Source H retention
adds object import/root creation in retention, not checkout recreation. Removal
adds two scoped policy empty indexes and the bounded nested empty unpack; Gitfile
unlink/empty-directory removal are explicit filesystem effects, not hidden Git
calls. No main-worktree remove/add, blanket submodule update, operator checkout/
index modification or full copy occurs. Repeated module policy/raw/index reads
prove preimages, resumable cuts and final postconditions; initialized-module
verification in other consumers remains visible in lifecycle. No latency speedup
is inferred.

Current cumulative delta: `src` +1327/-99, tooling +9/-2, tests +1830/-47,
including the new dependency regression file and excluding documentation. The
previous +861 production count was incorrect; that historical sample was +761/-92.
These are implementation/proof costs, not a source-size reduction claim.

### Remaining principal unit

Additions and path/admin-name renames still refuse before native application.
Complete their exact absent-to-initialized intent/result and bounded native
initialization/replay/disposition using independent C roots before enabling them.
Do not use a matching initialized SHA as new workspace/worker authority or erase
unknown new-slot occupancy. No experiment here proves those required transitions
infeasible; their gate is unfinished implementation, not an approved scope cut.
Add their process/IPC/collision/retention regressions and measurements, then finish
assignment-wide focused validation.
