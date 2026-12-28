# Filesystem operational-fact conformance

## Current conclusion — 2026-12-28

**The filesystem operational-fact persistence subprogram is resolved in source.**
The worker, pin and scratch replacements are integrated and have no remaining
production file-format consumers. The separately admitted complete Blackboard
store now uses immutable ticket notes and an execution-bound SQLite reservation. Every
family below is removed/replaced or specifically justified. Exact-checkpoint
hosted validation remains the independent reviewer gate, not a local result.

This is the final conformance inventory for the filesystem operational-fact
subprogram, not closure of the A00–A11 audit. Admission was rebaselined on product
`0cfe330c4575cb4af7cfb5dff9f3cfa42282c5f8`, fresh schema **22** at conformance admission
(`SQLiteRuntimeStore.schema_version`). The admission's observed integrated product
was `9e21d9faada4771e1a08c030142b4bf6a1a39e7f`; the source inspected here includes
the worker/schema-20, pin/schema-21 and scratch/schema-22 cuts. The referenced
`architecture/deep-audit-program-2026-12-27.md` is not present in this checkout;
the explicit admission scope and the integrated inventories below bound this
conformance review. No external audit corpus or installed state was inspected.
The authorized residual replacement advances only fresh schema **23**; it does
not reopen the three integrated slices or broaden this subprogram to A00–A11.

The original umbrella obligations remain: remove unnecessary/duplicate local
facts, retain necessary facts in native owner relations, preserve independent
effect observations and WIP, switch ordinary/recovery/inspection/retirement
consumers together, and validate at real effect/transaction boundaries. Historical
pre-slice inventories are evidence of earlier mechanisms, not remaining debt or
authorization to redo them. There is no migration or historical-file adoption.

## Closure matrix

Paths below are relative to the owning state, configuration or workspace root.
“Keep” is a concrete exception for the stated consumer/lifetime, not permission to
use a file as an alternative operational authority or to delete old evidence.

| Durable family | Actual producer → reader / effect boundary | Authority and lifetime | Disposition |
| --- | --- | --- | --- |
| Former worker intent/numbered result/retirement/stall JSON under `bindings` | Former generic binding dispatcher; current `ResourceBinding.admit_worker`, `identify_worker`, `settle_worker`, `record_worker_stall` → supervisor/runtime recovery, formation, continuation, RESET/DROP/cleanup and historical source readers | `worker_attempt` / `worker_attempt_stall`, owner-CAS transactions; exact execution/launch attribution survives retirement. Current OS proof is separate. | **Removed / relational replacement**; old admission and aggregate identity/stall duplication also removed. No legacy discovery/decoder. |
| Former pin `intent.json`, `local.json`, `remote-intent.json`, `remote.json` | `abandonment_refs.create_pin` / `publish_pin` → `require_pin`, transfer, RESET/DROP, abandonment and historical source consumers | `preservation_pin` references execution or installation; retained immutable identity with monotonic local/remote settlement. Git refs are independently observed. | **Removed / deduplicated**; no hashed receipt directory or file-based ownership. |
| Former `transfers/<attempt>.json` and `<attempt>.released.json` | `TransferTransaction` → `ImplementationTransfer.prepare` / `observe` / `release`; active, reviewed and zero-delta callers, unlaunched-source and supersession readers | Existing installation/execution/aggregate/resolution lineage plus `transfer_scratch(attempt, storage, disposition)`; installation lifetime | **Removed / deduplicated**; only random storage identity and monotonic cleanup decision remain unique. No source/candidate copy. |
| Former checkpoint/formation/installation/publication/ACK metadata journals | `checkpoint_formation`, `workspace_application`, `CheckpointCandidate` → ordinary/restart formation/publication, delivery and retirement | Native formation/installation/candidate/source/discard relations; actual Git effects remain separate | **Already removed** by integrated cuts; not another implementation obligation here. |
| `lifecycle/<state-key>.<request-digest>.json` | `DaemonHost.run` via `lifecycle_receipt.write` → CLI exact stop/restart waiters and across-exec replacement | Host-process outcome keyed by old IPC instance/request, serialized under authority fd; retained after owner exit. Internal `handoff` may advance; other outcomes do not overwrite. | **Keep: bounded host handoff**. Worker retirement must first be independently proved; client additionally checks lock/process/manager outcome. Neither receipt nor socket absence alone proves retirement. |
| `lifecycle/<state-key>.json` latest view | Same writer, after exact receipt → `tools/native_install._completed_stop`, CLI uncertainty diagnostics | Latest host outcome for installation inventory, not exact request authority. Replaced on subsequent outcomes; exact and latest publication are separate writes. | **Keep for current independent consumer**. Possible latest-view deduplication needs separate host policy; not A10 command receipts or an authorized redesign here. |
| `diagnostics/<state-key>.json` | Daemon `record_failure` / `service_diagnostics.write` → CLI service observation; daemon clears after readiness | Latest terminal startup/runtime/restart failure, including when SQLite/startup is unavailable. Diagnostic only; replaced on failure, cleared at ready startup. | **Keep: independent host diagnostic**, not success/liveness/effect authority. |
| User `installation.json`, `projects.json`, their locks, environment and systemd unit files | `host_installation`, `ProjectRegistry`, CLI installation/registration and `systemd_supervisor` → alias resolution, host-mode selection, service/native-install inventory and systemd | Host/user configuration shared across project databases and available before project open; lasts until explicit replacement/unregister/uninstall. Manager state and live identity still observed. | **Keep: host configuration**. No project execution custody or present-process proof. |
| `prompts/<execution>.json` including constructed/sent diagnostics | `worker_prompt` saves/marks delivery → runtime prompt attribution, `prompt_journal` and explicit historical inspection | Exact prompt bytes, sections, digest and consumed review, by execution; retained content after worker exit. Sent status is delivery diagnostic, not launch or result settlement. | **Keep: exact content/evidence**; cannot regenerate from current templates. |
| Temporary worker tools/config/plugins, evidence `manifest.json`, change/blackboard/evidence sockets | Supervisor/`PreparedBlackboard` and `EvidenceWorkspace.prepare` → worker tool clients and authenticated bounded owner channels; manifest validated by identity/digest | Worker/channel or one-shot analysis handoff. Tool payloads confer no database capability; source/evidence access remains owner-mediated. Temporary config cleaned at supervisor completion; analysis directory can retain evidence content. | **Keep: payload/transport**. No enduring worker/pin/scratch operational authority. Trusted-agent model, not an OS sandbox. |
| Former Blackboard `<instance>/<ticket>/<note>.json` and `.pending` | `runtime.py` binds `BlackboardStore` to its existing project `SQLiteRuntimeStore`; authenticated `BlackboardChannel` → native `save_blackboard_note`, `list_blackboard_notes`, `blackboard_note` → bounded rendering in later attempts | `blackboard_note` immutable ticket-scoped content, creating execution FK, exact metadata/order/cursor key; retained across RESET, retirement and reopen for DB lifetime. Not workflow or validation authority. | **Removed / relational replacement** in coherent fresh schema 23. No note-file reader/writer, directory discovery/locking, temporary publication, legacy adoption or file deletion. |
| Former blackboard `<instance>/budgets/<execution-hash>` | `runtime.py` supplies owner reservation callback → authenticated `BlackboardChannel._blackboard_reply` → `SQLiteRuntimeStore.reserve_blackboard_budget` | `blackboard_budget(execution_id)` immutable PK/FK, retained for DB lifetime; current running execution/ticket/latest open cycle checked in owner transaction. Remaining bytes only in channel memory. | **Removed / relational replacement** in fresh schema 23; no marker creation/existence reader or legacy adoption. |
| Generated `.devlegate-defaults.json`, template manifests, generated instructions and backups | `agent_protocol` / `project_context` install/upgrade → generated-source comparison and worker project-context reads | Exact configuration/content provenance, including foreign-edit preservation; project installation/upgrade lifetime | **Keep: content/configuration**, not launch or custody authority. |
| Reports, checkpoint artifacts, reviews, reset audit, abandonment reports/manifests/proposals and DROP disposition blobs/refs | `ExecutionReportStore`, lifecycle/reset/abandonment/runtime writers → exact committed provenance, review, inspection, Change Explorer, packaging and disposal readers | Canonical control Git evidence or exact Git-rooted disposition; historical attribution retained after local operational retirement. Pending DROP ref can advance to final disposition; blobs remain exact evidence. | **Keep: Git evidence/content**. Local staging of future publication is not independent success authority. |
| Product/control/cycle/scratch worktrees, Git refs/objects/index/config/alternates, recursive dependency object pools and roots | Git plus workspace/formation/application/transfer code → native Git, source and conditional cleanup consumers | Native content, object reachability and independent current topology/effect witnesses. Source H, installed C and nested dependency roots have distinct consumers. | **Keep: native resources**, not substitutes for SQL intent. An alternate alone is not a GC pin or nested-object backup. |
| Unknown/unpublished or edited scratch pools; reserved `retain` pools and `.released` graves | Transfer computation/editor and interrupted creation/release → exact reservation/outcome/native checks in `ImplementationTransfer` | Unknown pools are never scanned/adopted into authority. Unknown siblings irreversibly choose retain; dirty/foreign results HOLD. Grave deletion requires precommitted `remove`; `removed` cannot delete a later occupant. | **Keep WIP / bounded admitted cleanup**, not a surviving intent/release journal. Absence of a record never licenses deletion. |
| Kernel cgroup membership/events/kill files; process `/proc` observations | Kernel / trusted joiner → containment, supervisor, watchdog, lifecycle and recovery | Current process birth, membership and exact device/inode observations through proved retirement; bounded owned-boundary destruction | **Keep: native observations**. SQL cannot prove current liveness/absence. Capability-probe marker is a disposable child-to-parent observation, removed after probe. |
| Runtime/service/worker/analysis/build/install logs | `OperationalLog`, CLI hosting, supervisor and build/native-install tools → operator/log readers and diagnostics | Actual append-only diagnostic/content bytes with their configured retention; not operational permission | **Keep: content**. Build provenance/manifests/checksums are artifact evidence, not execution journals. |
| SQLite database, WAL/SHM and lock/socket/temporary technical files | `SQLiteRuntimeStore` / SQLite, runtime/host locks and IPC servers → native durability, guarded reads and exclusive owner admission | Native database/OS lifetime. Lock ownership is the held fd, not persistent pathname/content. Temporary publication files have no independent authority. | **Keep: native durability/transport**. Residual coordinator/reconciliation/analysis/command JSON is inside its existing SQLite owner, outside this filesystem slice. |
| Deterministic provider `.pid`, `.exit`, `.members`, `.identity-ack` and monitor files | Explicit test containment/provider fixtures → real process-loss/reopen tests | Test-only cross-process handoff; production Linux uses native containment | **Test exception**; no production journal or grant of worker SQL access. |

## Reachable current paths and independent witnesses

The inventory follows writers and callers, not just filenames. In current source:

* `ResourceBinding` worker-specific methods call `SQLiteRuntimeStore` native
  queries/writes. `_require_settled`, `require_worker_retirement`,
  `require_unlaunched_install` and `_head_for_formation` select native facts,
  not a binding directory. Their callers retain the current Git/OS proof gates.
  Formation reads its native row; no generic operation dispatcher or resource
  JSON file serializer remains.
* `abandonment_refs` admits/settles pins through `pin_facts`; `require_pin` uses a
  read-only connection and local direct-ref observation. Runtime forced retry,
  reconciliation, DROP, `clean_reset`, transfer and abandonment call those APIs.
  Inventory enumerates actual Git refs, including unsupported operator roots for
  refusal; that is not a legacy metadata reader or authority to adopt a root.
* `TransferTransaction` is the production constructor of `ImplementationTransfer`.
  It supplies native scratch/aggregate/resolution callbacks. Active update-base,
  advanced reviewed REWORK and zero-delta retry share that path; same-base REWORK
  uses current custody. Release uses installation custody and current native
  checks; unlaunched/historical source proof does not read a release document.
* RESET, DROP, abandonment and DONE retirement retain their own exact dispositions,
  worker retirement, expected-old local transactions/remote leases and current
  dependency-root proofs. A settled pin is not current recursive reachability;
  RESET/DROP recheck roots before deleting the last checkout. Historical inspection,
  Change Explorer and `tools/ticket_source.py` reach the native binding/source
  APIs or exact committed reports/candidates, never old journal discovery.

Source searches across `src` and `tools` for `worker-intent`, `worker-retired`, `worker-stall`,
`remote-intent.json`, `local.json`, `released.json`, `bindings/` and `transfers/`
found no matches. The residual check also finds no `reserve_execution_budget` or
literal `budgets` path component. Writer review additionally covered file opens/publication,
renames, JSON serialization, directory discovery and current retirement consumers
in `src/devlegate` and source/native-install tooling. Retained `.released`
directories and in-memory dictionaries called `intent`/`receipt` are not retired
file formats. Historical documentation and measurement baseline classifiers are
not production readers. This is source conformance, not a syscall census of all
possible executions or a promise to erase old external files.

## Resolved: complete Blackboard store

The earlier conformance review correctly left this family unresolved: the
reachable `BlackboardStore.reserve_execution_budget` created/fsynced an exclusive
empty execution-hash file, with an owner-only existence reader and no external
handoff or content justification. Its no-refill guarantee was necessary. The
initial residual admission replaced this fact. The amended residual admission
also authorizes replacing the complete immutable note store, without carrying
intermediate legacy Blackboard state across the integrated upgrade. The original
closure obligations and exclusions remain in force.

Existing native execution admission, worker launch admission and worker identity
cannot supply the exact guarantee: all can exist before any authenticated request.
A definitively never-started retry must not lose an unused grant, while a lost
response/reconstructed channel must never refill a used execution. None of those
facts distinguishes these cases. No broader launch/retry policy is introduced.

The production chain is now `runtime.py` worker preparation → owner-bound
`BlackboardChannel` → peer/token authentication → `reserve_blackboard_budget` →
`BEGIN IMMEDIATE`, exact current running execution/ticket/latest open cycle check,
one immutable execution PK/FK insertion and commit → first response/note effect.
The callback carries no worker-supplied execution/ticket/database coordinates.
Notes retain their existing content/metadata/scope/cursor contracts. There are no
durable counters, byte ledgers, timestamps or duplicate admission authority.

Residual acceptance and proof boundaries:

1. Real authenticated Unix sockets exercise unauthorized peers/tokens, first
   request, lost first response, shared 32 KiB balance, same-execution reconstruction
   refusal and successor grant. Stale/unknown execution, wrong ticket and pending
   execution fail before note mutation. Independent real worker authorization
   remains in `runtime.py`; materialized-adapter tests reject a foreign session.
2. Commit-cut tests physically reopen SQLite before commit (no visible row), after
   failed commit or lost connection (rollback/no mutation), after committed-but-unknown outcome
   (spent/no mutation), and after lost reply (spent/exact note retained). A failed
   grant disables the channel, never acknowledges uncertainty. Native tests prove
   single-column PK, FK, NOT NULL and UPDATE/DELETE/replacement INSERT refusal.
3. Live owner/worker/Node adapter tests cover REWORK, crash/retry, optional note
   storage failure and injected reservation commit failure with an ordinary
   completed worker claim. Workers gain no database API. Remaining balance is
   in-memory; no durable row updates occur after first reservation.
4. Both note and marker file writers/readers are removed, with socket fixtures
   using real native admissions/reservations. New executions create no Blackboard
   directory. Source review confirms no production note/marker consumer in ordinary,
   reconstruction, inspection or retirement; no legacy cleanup/adoption is added.
5. Equivalent boundary effects are recorded below. Focused validation commands,
   lint and complete cumulative checks are reported separately; hosted exact
   checkpoint validation remains reviewer-owned.

No unresolved filesystem family remains in this admitted scope. This conclusion
does not promote deferred audit work or authorize host/retry/receipt policy changes.

### Historical budget-only replacement costs

The retained budget-only measurement below is historical: its native side still
used note files. It is not the final complete-store cost. Disposable local
measurement on Python 3.14.10/Linux compared the exact former
`BlackboardStore` from the retained conformance checkpoint against the replacement.
Each case used an existing freshly admitted/current SQLite execution, private
`/tmp/board-cost-state-*` root and empty board. The measured interval was the
reservation plus first empty `list` only if granted; reopen cases pre-reserved and
listed outside the interval, reconstructed both stores, then attempted the same
execution. Both first cases grant, both reopen cases refuse. Authentication/framing
are identical and outside this storage interval; their safety is tested by sockets.

| Effect in interval | Former first | Native first | Former reopen | Native reopen |
| --- | ---: | ---: | ---: | ---: |
| Standalone budget marker creates / exclusive existence checks | 1 / 1 | 0 / 0 | 0 / 1 | 0 / 0 |
| `openat` calls | 13 | 10 | 7 | 3 |
| `mkdirat` calls, including existing-directory attempts | 6 | 3 | 3 | 0 |
| `mkdir` calls, including existing state-root attempt | 0 | 1 | 0 | 1 |
| `flock` calls | 2 | 1 | 1 | 0 |
| Python `fsync` / SQLite `fdatasync` calls | 9 / 0 | 4 / 5 | 3 / 0 | 0 / 0 |
| SQLite connection / traced SQL statements / row inserts | 0 / 0 / 0 | 1 / 13 / 1 | 0 / 0 / 0 | 1 / 11 / 0 |
| `pwrite64` / `ftruncate` / `unlink` calls | 0 / 0 / 0 | 15 / 2 / 2 | 0 / 0 / 0 | 8 / 1 / 2 |

Reproduce with a disposable script using `admit_board_execution` from
`tests/test_blackboard.py`, the former store from the retained checkpoint and
current `SQLiteRuntimeStore.reserve_blackboard_budget("A", "T-1")`. Bound each
interval with `os.write(2, b"BEGIN\n")` / `END`, trace the child with
`strace -qq -e trace=openat,mkdir,mkdirat,flock,fsync,fdatasync,write,pwrite64,unlink,ftruncate`,
and count only calls between those markers. Attach `sqlite3.Connection.set_trace_callback`
on connection creation before store PRAGMAs. Native first SQL is four connection
PRAGMAs, four schema queries, BEGIN, current-subject query, reservation existence
query, INSERT and COMMIT; reopen omits INSERT/COMMIT and rolls back on close.
The disposable script was removed after measurement; no product tooling added.

Counts include failed/existing-directory attempts, note-directory durability and
SQLite last-connection WAL/SHM setup/checkpoint/removal, unlike older slice counters
that excluded SQLite internals. `pwrite64` is not a logical row-effect count.
Root depth affects opens; connection lifetime affects SQLite syncs. There is no
Git operation or provider request in this interval. Removing standalone authority
does **not** establish fewer total first-request syncs, aggregate cost or latency.

### Native note authority and reopen

`SQLiteRuntimeStore` now owns all note access in the existing project database.
The typed row retains exact content and public metadata, creating execution FK
and a private cursor key; UTF-8 byte length is generated rather than duplicated.
The creating execution's cycle must name the note's ticket. Ticket identity, not
the current cycle/execution, preserves continuity through REWORK, RESET and reopen.
The unique ticket/order index supports bounded newest-first metadata reads (at
most 32), the ID PK supports one-body reads and indexed cursor anchor validation,
and a ticket/digest/title/format index narrows exact duplicate checks. Immutable
insert constraints also refuse replacement collisions/dedup bypass, nonsequential
order and content/count/total byte overflow. No parallel file authority survives.

Save validates and checks lineage/dedup/quota inside `BEGIN IMMEDIATE`, then
commits the row before acknowledgment. Notes have a separate transaction from
the already-committed execution grant: a failed note save cannot undo/refill it.
Physical-connection tests observe grant-present/note-absent before note commit;
failed/closed connections roll back, unknown post-commit outcomes retain one
exact row and duplicate retries recover the original ID. Real worker process loss
after a successful save retains content for retry. Real Node/tool/owner IPC tests
cover foreign-session refusal, restart/REWORK continuity and optional note/grant
commit failure without changing the ordinary worker claim. RESET and terminal
reopening regressions retain the same notes through actual cycle turnover.

Native tests inspect row fields, generated byte length and creating execution,
exercise FK/ticket/dedup/order/quota/immutability constraints, and verify indexed
SEARCH plans without table scans or temporary sorting for list/read/dedup queries.
Rendering still preserves exact Unicode (including NUL/format controls), digests,
16 KiB note, 128 KiB/32 notes per ticket, 8 KiB pages and 32 KiB execution budget.
List cursors remain opaque 64-hex query/ticket-bound tokens, now carrying an
authenticated anchor ID for indexed lookup; read cursors retain character-offset
authentication. Restart does not change either contract. All obsolete note-only
filesystem fixtures are replaced by native transaction/constraint regressions.
A sentinel legacy directory is preserved while save/list/read execute with Python
file-open/scan/fsync/rename/unlink forbidden. No reader/import or mixed-version
path exists, and no operator files are erased.

### Blackboard note boundary costs

Disposable Python 3.14.10/Linux/SQLite local comparison used the file-note store
from retained product `4005ec4ac0e10dc7d3d5b3bb30e0a51ba020b72d` and the complete
native store, with the same current reservation method on both sides. This isolates
the note replacement from the earlier marker replacement; do not add these counts
to the historical table. Every scenario has a fresh admitted/current execution
and private `/tmp/board-b1-cost-*` root at equal depth. First request reserves then
lists the empty board; reopen pre-reserves/lists, reconstructs the stores and
refuses another grant without reading notes. Save starts with eight distinct
1,024-byte notes, then saves `Inventory` / `diagnostic` / `"café🙂\n" * 200`
(2,000 UTF-8 bytes). Duplicate/list/read start with those nine notes and repeat
the save, list their metadata, or read the target's complete exact content.

| Interval | `openat` file → SQL | `mkdirat` / `flock` file → SQL | Python `fsync` / SQLite `fdatasync` file → SQL | SQL connections / traced statements / row effects file → SQL |
| --- | ---: | --- | --- | --- |
| First reservation + empty list | 10 → 7 | 3 / 1 → 0 / 0 | 4 / 5 → 0 / 5 | 1 / 14 / 1 → 2 / 21 / 1 |
| Reopen, spent grant refused | 3 → 3 | 0 / 0 → 0 / 0 | 0 / 0 → 0 / 0 | 1 / 11 / 0 → 1 / 11 / 0 |
| Save ninth note | 15 → 4 | 3 / 1 → 0 / 0 | 6 / 0 → 0 / 5 | 0 / 0 / 0 → 1 / 15 / 1 |
| Exact duplicate save | 15 → 3 | 3 / 1 → 0 / 0 | 4 / 0 → 0 / 0 | 0 / 0 / 0 → 1 / 11 / 0 |
| Metadata list (nine entries) | 15 → 3 | 3 / 1 → 0 / 0 | 4 / 0 → 0 / 0 | 0 / 0 / 0 → 1 / 7 / 0 |
| Exact note read | 15 → 3 | 3 / 1 → 0 / 0 | 4 / 0 → 0 / 0 | 0 / 0 / 0 → 1 / 7 / 0 |

The file side publishes one JSON file on save and reads all eight/nine existing
JSON files for save/dedup/list/read; SQL publishes no standalone note/marker files.
Each writable SQL connection attempts one state-root `mkdir`, both file and SQL
sides of first/reopen included. SQLite `pwrite64` / `ftruncate` / `unlink` counts
are first `15/2/2 → 23/3/2`, reopen `8/1/2 → 8/1/2`, save `0/0/0 → 27/2/2`,
duplicate `0/0/0 → 8/1/2`, list/read each `0/0/0 → 8/1/0`. Last-connection
WAL/SHM setup/checkpoint/removal and read-only SHM writes are included, not note
row mutations. Trace callbacks repeat INSERT text when entering triggers; the
row-effect column uses `Connection.total_changes` at successful owner commit,
not a count of traced INSERT strings.

Reproduce with a disposable script loading that exact file store using
`git show <product>:src/devlegate/blackboard_store.py`, the current
`admit_board_execution` test helper and `SQLiteRuntimeStore`, and the scenario
inputs above. Trace each child with the same `strace` event selection and BEGIN/END
markers documented in the historical table. Count only events between markers;
wrap `sqlite3.connect` to count connections and install `set_trace_callback` before
store PRAGMAs. Native metadata/read each use two connection PRAGMAs, four schema
queries and one indexed select. Setup/imports, authentication/framing, teardown,
Git and provider operations are outside these intervals. The one-off measurement
script is not product tooling. There is no claim of aggregate latency improvement
or fewer total native syncs; the evidence is removal of duplicate file protocols
with equivalent outcomes and bounded native selection.

## Evidence and cost reconciliation

The integrated inventories retain the detailed scenarios, independent witnesses,
reopen cuts and reproduction commands. They are reused here, not rerun historical
cohorts or newly asserted hosted CI results:

| Integrated evidence | Relevant before/after result and limits |
| --- | --- |
| [Native worker attempts](worker-attempt-native-work.md#comparable-effect-measurement) | Ordinary worker file reads/writes `65/3 → 0/0`, discovery `50/41 → 0/0`, Python fsync `24 → 15`; SQL connections `258 → 273`, row effects `50 → 52`, Git `295 → 292`. Closed/retry/recovery intervals also eliminate file reads/writes. Retirement-corrected samples retain zero file activity and add independent containment scans/SQL recovery proof, not another journal. |
| [Native pins](native-pin-work.md#comparable-real-git--sqlite-measurement) | Local pin JSON load/dump `1/2 → 0/0`, fsync `7 → 0`, SQL row effects `0 → 2`, Git `10 → 11`; reopened remote settlement `9 → 8` Git with no repeated push. Advanced continuation retains six ref mutations/three pushes; later RESET/DROP recursive-root correction costs are explicitly unquantified. |
| [Scratch custody](scratch-transfer-work.md#equivalent-route-measurement) | Clean/resolved routes each eliminate two scratch publications and reduce fsync `25 → 19`; retained execution handoff remains `1 → 1`. Git `596 → 597` / `830 → 831`; writable SQL connections `31 → 34` / `37 → 40`, three added row effects for reservation/admission/acknowledgement. Current common-directory proof replaces copied JSON. |
| [Candidate protocol costs](candidate-protocol-costs.md) | Historical candidate/ACK replacement evidence, not schema-22 pin-file inventory. In particular its reset pin files were subsequently retired. Independent Git content/reachability, conditional deletion and exact published reports remain required. |

These are different source cuts/scenarios, not additive totals. Counters exclude
Git/SQLite/kernel internals, use local bare remotes, and distinguish fixture,
startup/reopen/background and owner intervals. Some worker routes use inert
supervisor outcomes; delegated worker measurements have a different proof
boundary. Reduced filesystem serialization trades for SQL integrity and current
native observations. **No aggregate cost or latency improvement is claimed.**

Current focused checks exercise the complete Blackboard replacement, retained host diagnostic and
real owner-exit handoff, native historical worker/pin refusal and settled REWORK
read-only reopen. Their commands/results belong in the worker validation report;
this document is the current inventory, not an immutable checkpoint QA artifact.
The separately owned A10 mutable command receipts, Git proportionality, test
minimization, module coupling, launch policy, operator UX, host redesign and other
epic work remain outside this admission. Resolving this filesystem family alone
does not close those obligations.
