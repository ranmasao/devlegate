# Scratch custody after native installation and pins

Fresh schema 22 removes the two remaining scratch intent/release JSON families.
This inventory rechecks the schema-21 production path, rather than treating the
older aggregate audit as proof of redundancy. There is no migration or old-file
reader. Settle incompatible live attempts with their admitting runtime at the
quiescent boundary in `DEVELOPMENT.md`; preserve WIP, SQLite/WAL and native roots.

## Facts first

`ImplementationTransfer` has one production constructor, `TransferTransaction`.
Active update-base, advanced reviewed REWORK and zero-delta retry share it through
`ActiveTransfer`, `ReworkTransfer` and `ZeroDeltaTransfer`. Same-base REWORK does
not enter scratch computation. `prepare`, `observe`, source-resolution staging
and authorization, and `release` are the actual scratch readers/writers. Stale
target supersession observes the same reservation/outcome; it never discovers
candidate authority by scanning directories.

| Former stored fact | Current source and actual consumer |
| --- | --- |
| Attempt, owner, ticket, generation, A/H/B and source path in intent binding | Installation attempt and source/target execution/resource/cycle relations plus current owner configuration. `TransferTransaction.__init__`, `require_assignment`, source retirement and current local/pin proof already bind them before computation. No duplicate binding document survives. |
| Canonical objects path in intent binding | Current canonical common directory, independently checked candidate alternate and private `.git/objects` symlink. Exact input availability is still reobserved. A copied pathname is not a native object-store proof. |
| A in `transfer_aggregate.base` | Source execution's immutable admitted base, already enforced by the existing outcome writer. The projection joins this relation; the redundant column is removed. |
| C/head/tree/effect/resolution and repeated identity in release claim | Exact immutable aggregate/decision, deterministic resolution object, and the installation's admitted C, `applied` and `settled`. `release` consumes current installation/native checkout proof; `require_unlaunched_install` consumes exact installation lineage and durable absence of worker admission. Scratch deletion is not historical source authority. |
| Expected top-level release entries | `objects` plus the immutable aggregate checkout name. Derive when reobserving; do not persist another list. |
| Random private volume name | **Unique required fact.** It cannot be recovered from installation or outcome (which stores only its checkout basename). Prefix search would adopt unknown pools after interrupted creation. Retain one nullable scalar, FK-bound to the existing attempt. NULL is the genuine no-scratch route. |
| Release's choice to retain unknown contents, and deletion progress | **Unique required transition.** A clean later observation cannot override a prior unknown-content HOLD. Partial native grave removal needs prior deletion admission; disappearance after completed cleanup must not authorize deletion of a later occupant. Neither installed C nor native absence records those decisions. |

The smallest retained relation is `transfer_scratch(attempt, storage, disposition)`.
Its attempt is a PK/FK to `workspace_installation`, storage is nullable with an
attempt-prefix/safe-basename check, and disposition is the finite checked set
`open`, `retain`, `remove`, `removed`. There is no payload/blob, source/target copy,
historical owner revision, second candidate authority or generic operation journal.
The existing coordinator `transfer_progress` remains its coupled pending
decision/handoff contract, not a new scratch authority; replacing that aggregate
piecemeal is outside this cut. Its installed projection still drives phase and
origin-specific policy.

SQL refuses deletion, storage/attempt rewriting, skipped/backward state changes
and initial non-open rows. Initial reservation requires an untouched installation;
cleanup transitions require settled installation. The existing owner transaction
checks current revision, open cycle/current custody/latest installation and exact
source/target execution permission. Aggregate outcome/decision writes additionally
require open scratch. Identical replay is inert. No SQL write transaction spans a
native filesystem or Git effect. The retained row has the installation's lifetime;
no new automatic history/root garbage collection is introduced.

## Independent witnesses and external cuts

* Before admission, the caller proves current assignment/eligible B, retired
  source worker or exact unlaunched source, and current cycle custody. Independent
  local/remote H pins precede in-place application. Pin/worker/formation protocols
  are unchanged.
* A random pool and its alternate are synchronized before SQL reservation. A loss
  before publication leaves unknown storage; replay never scans or adopts it.
  A reserved pool with no outcome may acquire a fresh random checkout. Unpublished
  checkouts remain untouched and force whole-pool retention at release.
* Native init, detached B checkout, exact aggregate pick, configuration witness,
  HEAD/tree/conflict checks and outcome publication retain their existing cuts.
  The immutable unmerged entries and exact resolution tree/source digest/reason
  remain necessary for editor consent and deterministic result formation.
* The private detached HEAD roots C before import; import plus admitted C and
  exact native application/ref settlement put it in cycle custody. This does not
  replace independent H retention or recursive gitlink roots in the outer object
  database. A scratch alternate is never a GC pin or nested-object backup.
* Release first observes exact downstream C custody. While `open`, it independently
  reobserves the ready scratch/native result and its top-level entries. Unknown
  siblings choose terminal `retain`; the entire pool and its alternate dependency
  remain. Dirty/foreign results HOLD before sealing. No resolver edit is deleted.
* `open -> remove` is committed before rename. A still-visible directory must
  again match exact outcome/native checks and expected entries, with no grave
  occupant. Rename into the private `.released` namespace is synchronized before
  recursive removal; partial grave removal reopens without reconstructing the
  candidate or repeating installation. The grave is sealed cleanup storage, not
  an editor workspace or a discoverable authority source.
* After removal and directory sync, `remove -> removed` acknowledges completion.
  Loss before that commit observes absence and acknowledges without repeating a
  deletion. A reappearing original or grave name after acknowledgement HOLDs.
  `retain` never becomes removable merely because unknown siblings later vanish.
* Settled installation before first worker admission still resumes unfinished
  release on reopen. A previously admitted/closed launch retains its existing
  installed-checkout retry route. No worker admission or launch receipt is changed.

RESET of a waiting conflict does not approve or erase scratch edits. Pending
native application still requires its exact independent RESET disposition and
both H/C roots; DROP and cleanup retain their own worker, report, custody and
conditional native proofs. Historical unlaunched source attribution now needs no
release JSON. Source export and inspection retain installation/report/candidate
and recursive dependency-root proof rather than scratch-file discovery.

`test_scratch_real_owner_exit_reopens_exact_cleanup` exits the real owner using
`os._exit`, without Python unwinding, before/after reservation, release admission,
rename and cleanup acknowledgement, during partial removal, after removal, and
inside each SQL transaction before commit. The reopened owner retains the same
cycle checkout and source root, admits one worker, and does not repeat completed
native application. Separate regressions cover unknown pools, later occupants,
actual SQL rows/constraints, source resolution, renewed-target RESET, active
transfer, dependency roots, historical source/inspection and DROP.

## Historical equivalent-route measurement

These samples used the former unchanged-H and resolved advanced measurement
rows with identical instrumentation on schema 21 and schema 22. P1-C2 retired
those redundant rows; they are not current reproduction commands. The surviving
net-zero measurement route is documented in
[formation work](aggregate-candidate-work.md#net-zero-observations).

Both runs use disposable real Git repositories/SQLite and inert supervisor
outcomes; resolved includes the real source-edit/confirmation path. Owner-launched
Git calls, Python SQL/trace calls, Python fsync/scandir and atomic file publications
are counted. Git/SQLite-internal subprocesses/fsyncs are excluded. Metadata census
after the route is excluded from scandir totals. Atomic publications below mean
actual Python `os.link` publication under the workspace root, not every content
write. Legacy worker-attempt files are absent on both routes; scratch publications
are distinguished from the retained immutable execution handoff file.

Serial Linux / Git 2.98.0 / Python 3.14.10 sample; pairs are schema 21 -> 22:

| Whole route | Clean advanced REWORK | Externally resolved |
| --- | ---: | ---: |
| Git commands | 596 -> 597 | 830 -> 831 |
| Local read / mutation | 543/30 -> 544/30 | 759/41 -> 760/41 |
| Remote read / write | 20/3 -> 20/3 | 27/3 -> 27/3 |
| SQL read-only / writable connections | 371/31 -> 377/34 | 527/37 -> 537/40 |
| Schema validations | 383 -> 392 | 537 -> 550 |
| Changed rows including triggers | 56 -> 59 | 63 -> 66 |
| Python fsync | 25 -> 19 | 25 -> 19 |
| Python scandir | 85 -> 83 | 126 -> 124 |
| Scratch atomic file publications | 2 -> 0 | 2 -> 0 |
| Retained execution handoff publications | 1 -> 1 | 1 -> 1 |
| Owner elapsed seconds | 5.376 -> 5.773 | 6.357 -> 7.572 |

The one extra Git read is current canonical common-directory proof during release,
replacing a path copied from JSON. Computation plus independent source proof keeps
50/179 local reads, 6/11 mutations and 1/5 remote reads (clean/resolved). Its SQL
RO/W becomes 22/2 and 108/3 from 20/1 and 102/2; fsync 11 -> 8 and scandir 1 -> 0
(clean), 9 -> 8 (resolved). Release keeps zero Git mutations/remotes, with local
reads 31 -> 32 / 35 -> 36, SQL RO/W 3/0 -> 7/2 / 5/0 -> 9/2, and row changes
0 -> 2. Release fsync is 5 -> 2, scandir 16 -> 15 / 23 -> 22. These reads reprove
native candidate/registration/alternate and downstream custody across the deletion
boundary; they are not redundant source publications or a second installation.
The three new changed rows are reservation, deletion admission and acknowledgement.
Native computation, local C import, independent H pin publication and native
application mutations are unchanged. Lower file/fsync counts trade for explicit
SQL integrity and completion acknowledgement; no total-cost or latency win is
claimed. Full per-phase SQL execute/trace verbs are printed by the same fixture.

Startup is separate and unchanged: two local Git reads, SQL 2/1 connections,
three validations, zero changed rows/fsync/scandir/publications. One background
pass is also unchanged: 28 local plus two remote Git reads, SQL 5/1, three
validations, one changed row, zero fsync/publications and 22 scandir. Neither starts
a worker. These route counts do not claim remote/network latency, full syscall
accounting or whole-service supported-minimum Git coverage.

## Remaining families for TASK-258 closure

Rechecked source producers and readers leave these distinct families; they are
not replacement scratch authority:

| Family | Actual owner/consumer and retention purpose |
| --- | --- |
| Private prompt JSON | `worker_prompt` constructs/sends exact content; `prompt_journal` validates bounded historical inspection. Execution-scoped content and delivery diagnostics, not launch/retirement authority. |
| Worker tool/config and evidence manifests/sockets | Supervisor and `evidence_worker` publish exact worker/channel payloads; authenticated evidence/change/blackboard readers consume them for that channel's lifetime. Analysis keeps its separate one-shot handoff contract. |
| Kernel cgroup files | Containment/supervisor observe membership/events/kill at their native process boundary. They cannot be replaced by a SQL liveness bit. |
| Test monitor identity/exit/membership/ack files | Deterministic containment/provider fixtures cross actual process loss. Test handoff, not production persistence. The measurement tool now counts actual worker-file opens rather than retaining dead resource JSON helpers. |
| Exact host lifecycle receipt and latest view | `lifecycle_receipt`, daemon and CLI stop/restart/native-install consumers cross owner retirement/exec. Separate host handoff; possible latest-view deduplication remains a separate bounded question. |
| Diagnostic, host-installation and alias-registry JSON | `service_diagnostics`, `host_installation`, `project_registry` retain host/user configuration and diagnostic lifetimes. No scratch/worker effect authority. |
| Generated source manifest | `agent_protocol` source/template install/upgrade compares exact generated content. Configuration/content exception. |
| Reports/reviews/reset audit/abandonment/drop artifacts and Git refs | Published immutable evidence and preservation content, consumed by lifecycle, exact inspection and source packaging after operational retirement. |
| Logs and SQLite WAL/SHM | Diagnostic content and native database durability. Keep. Coordinator/reconciliation/analysis JSON belongs to its existing coherent effect owner, not a new file protocol. |

The former worker operation files, pin files, scratch intent/release files and
their resource JSON helper serializers have no current producer or reader.
Retained unknown scratch volumes are WIP/content, not operational journal records.
The current [TASK-258 conformance inventory](filesystem-persistence-conformance.md)
rechecks host/content exceptions and records the separately admitted complete
Blackboard note/budget file replacement omitted above. This slice introduces no
generic framework or production repair.
