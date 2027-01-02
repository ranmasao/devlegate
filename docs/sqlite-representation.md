# SQLite representation and consumer inventory

Current fresh schema **24** adds immutable exact-attempt provider interruption
facts, with session identity, kind, observed/reset wall times and owner revision.
The first native worker return and eligible interruption commit together;
continuation history is derived, not stored as counters or another journal. See
[the worker transaction inventory](worker-attempt-native-work.md#schema-24-exact-session-transient-continuation).

Schema **23** replaces blackboard execution-budget marker files with
`blackboard_budget(execution_id)`, an immutable execution PK/FK. The first
authenticated request commits this one fact through the existing owner transaction
before any response or note mutation. Exact current running execution/ticket/latest
open cycle checks precede insertion; existing rows refuse reconstructed channels.
Remaining bytes stay in channel memory. Rollback grants nothing; committed/lost
grants never refill. UPDATE, DELETE and replacement INSERT cannot rewrite a grant.

The same coherent fresh schema also replaces all note files with `blackboard_note`:
`id` PK, `ticket_id`, `title`, checked `format`, exact `content`, generated UTF-8
`byte_length`, `sha256`, `creation_order`, `creator_execution` FK and private
`cursor_key`. Content is an opaque immutable worker document; other fields are
typed values, not JSON records. The project database is the project boundary;
ticket identity deliberately spans executions, RESET and reopened cycles.
The owner transaction checks exact creating execution/ticket lineage and performs
indexed exact duplicate selection before quota admission. SQL independently
refuses missing/foreign lineage, skipped/colliding order, duplicate notes,
out-of-bounds content/count/ticket bytes and UPDATE/DELETE/replacement INSERT.
`UNIQUE(ticket_id, creation_order)` supplies ordered bounded metadata reads;
`(ticket_id, sha256, title, format)` indexes duplicate candidates, with exact
content equality; PK lookup reads one body. No durable aggregate counters,
serialized records, scan adapters or additional owner are added. Notes and grants
are retained for database lifetime. `BlackboardStore` is now only the bounded
renderer over `SQLiteRuntimeStore` save/list/read methods. There is no legacy
note/marker reader, import, migration or operator-file deletion. This complete
schema replaces the unintegrated budget-only schema-23 declaration, which is not
adopted on open. See [blackboard](blackboard.md#owner-reservation-and-restart-boundary).

Schema 22 adds the [scratch reservation/disposition
relation](scratch-transfer-work.md), removes scratch intent/release JSON and
derives aggregate A from its source execution rather than a duplicate column.
Schema 21 adds the [native pin relation and transaction
inventory](native-pin-work.md). Its single `preservation_pin` identity references
an execution or reserved installation; it stores only exact ref/head and
monotonic local/remote effect facts. Generation, cycle and endpoint are derived.
All four standalone pin JSON families and hashed binding-directory ownership are
retired without migration or old-file fallback.
The current [filesystem conformance inventory](filesystem-persistence-conformance.md)
classifies retained host/content/native exceptions and the resolved blackboard
store replacement; it does not normalize the residual SQLite aggregate.

Resource-generation schema details below are historical through schema 14.
Schema 16's cycle workspace and installation relations are described in the
[cycle inventory](cycle-workspace-work.md). Schema 18 adds the bounded aggregate
computation facts described in [implementation transfer](implementation-transfer.md):
`transfer_aggregate` (attempt PK/FK, checkout, config digest, tree, HEAD,
marker), `transfer_unmerged` (attempt FK, path/stage PK, mode, object ID) and
`transfer_resolution` (attempt PK/FK, tree, justification, source digest).
`ImplementationTransfer` produces/reads these through `TransferTransaction` and
the existing `SQLiteRuntimeStore` owner transactions. SQL retains immutable
rows with UPDATE/DELETE refusal, native stage and scalar length checks. The
writer atomically publishes outcome plus entries, checks owner revision/current
cycle/custody/latest installation and exact admitted bases, and allows one exact
resolution only for an existing conflict. Git/source/assignment checks remain
independent. Historical rows survive installation, release and explicit disposal;
they do not authorize a new attempt. The lost-outcome/decision regression in
`test_rework_handoff.py` inspects real rows, FK integrity, immutable refusal and
restart through fresh validation. No schema migration is supplied.

This is the current bounded conformance audit, rebaselined on the integrated
resource-authorization relation. The earlier
[information architecture audit](information-architecture-audit.md) supplies the
G2–G5 replacement proposals, not authorization to implement those larger cuts.
Schema version 13 refuses incompatible databases; there is no migration,
backfill, compatibility decoder or installed-instance conversion.

## Coverage and sources

Production SQLite connection ownership and operational DDL are in
`src/devlegate/runtime_store.py`; `workflow_index.py` owns the five derived
workflow tables in that same project database. `runtime.py` supplies connections
and transactional inputs, not a separate store. Source inspection of `src` and
`tools` found no other production SQLite backend, pickle/marshal/shelve store,
binary collection column or delimiter list in these relational tables. This is
not a claim that external JSON journals or the residual aggregate are normalized.

The inventory below follows actual writers and readers, not inferred SQL types.
`SQLiteRuntimeStore._replace` serializes the remaining payload, holds
`BEGIN IMMEDIATE`, checks the observed owner revision, writes relation changes and
coordinator progress, then commits once. Rollback includes inserted suffix rows.
`_validate_schema` compares operational declarations exactly, including triggers;
foreign keys are enabled on every production connection. Workflow observations
have their own derived-data transaction and lifetime; they grant no mutation
authority. External read-only connections use `mode=ro`, never initialize missing
stores, and bracket multirelation projections in a read transaction. The ordinary
serialized owner route retains one validated connection per bounded pass;
owner-helper reads enforce `query_only` and their own snapshot lifetime. See
[owner connections](owner-connections.md) for admission, worker suspension,
independent-reader boundaries and measured costs.

## Field → consumer / lifetime / authority / disposition

All field names below are columns unless explicitly qualified as payload fields.
IDs, Git object IDs, paths and arbitrary document text are not encoded relations.

| Relation and stored fields | Actual writer → readers | Lifetime / authority / disposition |
| --- | --- | --- |
| `runtime_state`: singleton `id`, JSON `payload`, integer `revision` | `_replace` / `_read`, `observe_operation`; `ServiceEngine._save_state_locked` supplies fields; runtime startup and `runtime_state_validation.validate_state_invariant` validate them | Sole residual owner aggregate; revision is CAS, not evidence of an external effect. **Defer** by responsibility below, never mirror into a generic store. |
| `supervision_authority`: `id`, `authority`, `unit_name`, `state_key`, `env_file`, `repository` | `establish_systemd_authority`, `clear_systemd_authority` → `_read_authority`, runtime/CLI supervision selection | Retained until explicit authority clear/replacement. **Keep** scalar systemd descriptor, not live process proof. |
| `cycle`: `cycle_id`, `ticket_id`, `latest_execution_id`, `closed`; `execution`: `execution_id`, `cycle_id`, `admitted_control`, `admitted_spec_blob`, `admitted_base`, `predecessor_id` | `_admit`, `_replace` settlement → `_admission`, `open_cycle`, `_cycle_publications`, runtime admission/recovery/cleanup, packaging | Immutable admission and retained cycle chronology; deferred composite FK, unique open ticket, immutable identity/closed-cycle triggers. **Keep**. Chronological predecessor is not resource source or reviewed origin. |
| `report_publication`: `execution_id`, `publication_commit`, `report_blob`, `report_artifact`, `artifact_blob`, `publication_kind`, `reviewed_spec_blob`, `checkpoint`, `code_base_head`, `control_head`, `conclusion` | Runtime verified lifecycle publication → `_record_publication`; `publication`, `live_publications`, `live_review_subjects`, exact report/current acceptance/rework selection | Immutable retained exact publication coordinates, admission FK and immutable triggers; optional artifact pair checked. **Keep**. Report/artifact bodies stay canonical Git evidence, not duplicated documents here. |
| `review_observation`: `execution_id`, `verified_through`, `review_spec_blob` | Runtime predecision interval acquisition → `_replace(review_observation=...)`; `review_observation` feeds next interval | Current verified predecision boundary, separate from a decision. **Keep** scalars and publication FK; caller proves exact review kind and Git interval. |
| `review_disposition`: `execution_id`, `disposition`, `decision_commit`, `reviewed_spec_blob`, `current_spec_blob`, `artifact_publication`, `artifact_blob`, `applicability`, `verified_through`; generated `first_transition` | `review_provenance.acquire_review_interval` / `advance_review_disposition` → runtime owner save → `_record_disposition`; `disposition`, `live_review_subjects`, `retained_rework_binding`, `require_consumed_review` | Immutable decision identity/evidence with advancing applicability. **Replace** former `transitions TEXT` with child rows. Publication subject trigger binds reviewed spec and review kind; immutable trigger protects decision; generated deferred FK requires rework position zero at commit. |
| `review_transition`: `execution_id`, integer `position`, `commit_id` | `_append_transitions` in the same disposition/owner transaction → indexed ordered SELECT in `_read_disposition` | Retained operational sequence. **Keep native rows**: PK position, per-execution unique commit, nonnegative integer position, hexadecimal commit, append-without-gap and exact initial decision trigger, no UPDATE/DELETE. No serialized column or decoder. |
| `resource_intent`: `generation`, `execution_id`, `ticket_id`, `effective_base`, `common_dir`, `worktree_path`, `local_ref`, `remote_name`, `remote_endpoint`, `prior_local`, boolean `prior_path_exists` | `ResourceBinding.plan` → `authorization` → `_record_resource`; `resource_for_generation`, `resource_for_execution`, `resources_for_ticket` → transient `ResourceBinding.from_subject` projections | Immutable authorization, retained even if superseded. **Keep** checked scalars, generation PK, unique reserved execution, indexed ticket pages. One exact endpoint replaces ephemeral remote/push URL lists; those are not persisted lists. No mutable upstream slot or predecessor head remains. Observation is not permission to adopt foreign resources. |
| `resource_custody`: `generation`, `role`, `installed_head` | `_record_resource` commits exclusive fresh/pending claims with owner CAS; `settle_custody`, `retire_custody`, final `_replace` release → ResourceBinding preparation/handoff/transfer/native proof, reset/DROP/cleanup/abandonment and indexed live source export | **Transitional** generation custody, pending cycle-owned replacement. Generation FK; role/hex checks, overlap and transition triggers. Historical installed head and released role remain readable. Worker admission and actual installation effects have separate lifetimes and no longer mutate this relation. |
| `worker_attempt`, `worker_attempt_stall` | Native `ResourceBinding` worker-specific writers and exact owner/launch/identity/watchdog/return/recovery readers; indexed admission-existence/source queries and historical consumers | **Replace** `execution_worker_admission` and worker JSON authority in fresh schema 20. Typed execution/attempt keys, unique launch/containment identity, immutable START/root/process facts, monotonic known outcomes and exact stall FK. Owner revision/current lifecycle permission applies to mutation; historical reads grant none. Independent OS observation remains mandatory. See [worker transactions and inventory](worker-attempt-native-work.md). |
| `workspace_installation`: `generation`, `candidate`, boolean `source_retired` | `ResourceBinding.install_transfer` → `record_installation`; `installation`, `settle_custody`, reservation supersession and reset cancellation → native installation replay and historical installed-source proof | **Keep** actual operation effects, not another workspace owner. Exact transfer-intent PK/FK; checked candidate; immutable candidate and monotonic source retirement; writes require pending actual transfer. Settlement requires matching candidate and source retirement. Cancellation/supersession cannot discard a started installation. |
| `resource_intent`: `registration_path`, `registration_head`, `registration_branch`, `registration_bare`, `registration_detached`, `registration_locked`, `registration_prunable` | Actual `ExecutionWorkspaceManager._registrations` → `ResourceBinding.plan`; `_resource_subject` → `creation_pending`, handoff and transfer preconditions | Frozen finite topology record used operationally, not opaque evidence. **Replace** former `prior_registration` JSON with nullable columns. All NULL = no registration; empty string flags are present. Complete record and flag/branch constraints plus resource immutability; no JSON shape validator/encoder/decoder. |
| `resource_intent`: `predecessor_generation`, `transfer_origin`, `reserved_control`, `reserved_spec_blob`, `reserved_base`; generated `required_admission`; `resource_admission`: `generation`, `execution_id`, `ticket_id` | Active transfer plans → `reserve_resource` before effects; `ActiveTransfer.complete` → `admit` / `_link_resource`; runtime, reset, DROP, abandonment, cleanup, explicit prompt inspection and `tools/ticket_source.py` | **Keep** source FK and same ticket/path/ref/common constraints. Reservation preconditions are scalar and explicitly not actual admission. Deferred ordinary link FK and admission trigger bind exact execution/cycle/spec/base on completion. Same endpoint/base/checkpoint cannot synthesize admission or physical custody. |
| `candidate`: `creating_execution`, `checkpoint`, `ref`, `absent_before_create`, `confirmed`, `retirement_kind`, `retirement_control`, `absent`; generated `source_execution` | `CheckpointCandidate` → owner CAS `advance_candidate`; normal/restart publication, G3, transfer source proof and terminal retirement | **Keep** immutable, nonreassigned exact H/ref identity and monotonic create/retirement settlement. Creator/source deferred FK, conflict-replacement refusal and settled-consumer/disposition triggers protect attribution. No publication/ACK file journal or mutable predecessor proof remains. |
| `execution_source`: `execution_id`, `checkpoint`, `effective_base`, `candidate_execution`, `product_ref`, `product_tip`, `validation_execution` | Candidate publication/reuse or canonical product observation → owner CAS; report locator binding, review publication, G3, source retention and indexed retirement selection | **Keep** immutable exact execution-to-source association, including distinct same-SHA executions. Candidate H/endpoint and prior exact review-publication constraints apply to reuse; product source records actual reachability without inventing a candidate. Availability and validation applicability remain independent proofs. |
| `cycle_discard`: `cycle_id`, `execution_id`, `kind`, `authority` | Exact RESET/DROP/abandonment settlement → `_replace`; candidate consumer eligibility and deferred owner retirement | **Keep** immutable exact latest-cycle disposition, committed with closure under owner CAS. It is not a review, delivery or generic consumer counter. See [candidate authority and effect table](candidate-publication-work.md). |
| `workflow_observation`: `singleton`, `control_head`, `parser_version`, `latest_status`; `workflow_directory`: `state`, `path`, `mode`, `object_id`; `workflow_claim`: `state`, `name`, `mode`, `object_id` | `workflow_index.initialize`, `observe`, `mark_unknown` → `_read`, `observed_graph`, `current_graph`, `current_ticket` | Current-only attributed derived facts, atomically replaced; last known facts retained with unknown marker on failure. **Keep** scalar coordinates and keys; invalid/wrong-kind external claims must remain representable. Not internal custody or mutation authority. |
| `workflow_blob`: `object_id`, `digest`, `error`, `title`, `body`, `type`, `target`, `start_head`, `abandonment_reason`; `workflow_dependency`: `object_id`, integer `position`, `dependency` | `observe` parses actual Git blobs and writes ordered dependency rows → `specification`, `_read`, `current_ticket`, scheduler/status/prompt specification readers | **Keep** parsed scalar facts and document body/error text, ordered rows; no JSON. Reclaimed with current required blobs. External dependency IDs may be missing/ambiguous, so are not FKs to an admitted execution/ticket. The derived schema relies on its atomic writer for edge cleanup/order, not operational immutability triggers; this audit does not claim stronger SQL constraints than it has. |

## Why the ordered review chain stays

`acquire_review_decision` starts REWORK with its exact decision commit.
`advance_disposition_change` appends every verified defer, backlog amendment and
promotion. `review_interval` proves the sole-parent ancestry and exact touched
paths; invalid relevant edits or merges refuse. Unrelated commits advance only
`verified_through`. Acceptance annotation applicability remains independently
verified, with no manufactured rework transition.

`retained_rework_binding` reconstructs the chain for the prompt's exact subject;
`require_consumed_review` compares the previously consumed prefix plus exact
current specification, artifact publication and content. Keeping only the last
commit or a count would lose that prefix proof. The full chain is therefore
retained, without proposing a smaller substitute. SQL cannot prove Git ancestry,
legal moves, artifact bytes or current remote ownership.

Compared with the admitted implementation, `ReviewDisposition.columns` no longer
JSON-encodes transitions, `_decode_disposition` is removed, and the identity
trigger no longer compares JSON string lengths/substrings. New rows are inserted
only for `transitions[len(retained):]`; existing positions are never rewritten.
Identical disposition replay does no relation writes; unrelated-head observation
updates the disposition boundary without touching transitions. Reads order rows
by position under the execution key and reconstruct only a transient tuple.

The append trigger also rejects an already retained commit before SQLite resolves
unique-key conflicts. This prevents `INSERT OR REPLACE` at the next position from
implicitly deleting an earlier position when recursive triggers are off. The SQL
regression commits and reopens after refusing this statement, checking unchanged
transition identities, disposition and owner revision; it does not depend on
DELETE triggers firing for implicit replacement deletes.

## Residual aggregate: explicit deferred cuts

These are operational state, **not opaque-document exceptions**. They predate
this correction and are still live at admission. The information-model and
resource slices removed assignment bodies and full resource dictionaries; they
did not replace these coherent pending-effect protocols. All are serialized once
through `_replace` / decoded by `_read`; domain readers perform the validation
listed below. The following are proposed dependent scopes, not changes here.

| Payload responsibility / fields | Producer and actual consumers / lifetime | Disposition and removal boundary |
| --- | --- | --- |
| `phase`, `execution_id`, `execution_stage`, `execution_base_head`, `execution_branch`, `execution_path`, `execution_resource_generation`, `execution_start_head`, `resume_required`, `worker_identity`, `execution_interruption_kind`, `interrupted_execution_id` | Runtime admission/worker progress, `worker_supervisor`, recovery and lifecycle drain; pending until exact worker/effect settlement | Local workspace identity remains distinct from native candidate/source authority. Generation-only reference retained by resource slice is justified; branch/path/base copies still participate in effect proof, not another resource authorization. |
| `pending_execution_report`, worker result/exit/error/timing fields, `worker_prompt_sha256`, `worker_prompt_directive`, worker configuration | Runtime launch, post-worker/checkpoint/publication recovery and prompt rendering; pending claim precedes immutable report publication | **Defer G4/G5**, retaining pre-checkpoint claims, failed hooks, lost publication observations and exact saved-prompt evidence until owner replacement. A pending report is not an immutable published report row. |
| `local_head`, `remote_head`, `control_head`, `changed_paths`, handled/observed synchronization coordinates | Runtime synchronize/merge/admission and retry recovery; changed paths originate in Git diff output and are passed to worker context | **Defer synchronization/progress cut with G3/G5**. `changed_paths` is newline-delimited presentation, not a safe path-identity collection; do not promote it into deletion/authorization checks. Exact Git queries remain authority. |
| `rework_provenance`: previous execution/checkpoint/control and `review` (`content`, `path`, `publication`, `transition`, `sha256`) | REWORK admission, prompt rendering, `restore_review_binding`, `require_consumed_review`, recovery/continuation | **Defer G5 continuation together with G4 publication**. This is an operational consumed binding copy, not justified merely by being JSON. It freezes the prompt input while retained disposition progresses. Replace origin/prefix references and all continuation consumers together; keep immutable prompt journal and manifest for what was actually sent. No dual disposition-chain column remains. |
| `reconciliation`, including `installed_source` chain, retained `execution_report`, evidence identity, original/effective bases, displaced checkpoint; `transfer_progress` (`active_generation`, conflict/confirmation/candidate/error/automatic) | `reconciliation.py`, `active_transfer.py`, `rework_transfer.py`, `transfer_transaction.py`, `implementation_transfer.py` and runtime recovery; lives through isolated prepare/install/link | **Defer G2/G4/G5** coupled source/target custody, candidate formation and conditional install. `active_generation` is a justified scalar reference after resource slice. Nested installed-source/report equality chains remain a concrete replacement candidate, not an opaque exception; replacing only serialization would duplicate or sever effect authority. |
| `ticket_reset`: operation/ticket/control/blob/source/admission digest/revision, prior execution/phase/generation, prior report IDs, binding generation, target cycle, retirement, transaction, blocker and fresh execution/generation/config; `reset_boundaries` ticket → execution lists | `ticket_reset.admit`, advance/requeue/queued completion; `validate`, `covers_execution`, continuation exclusion; retained boundaries outlive reset | **Defer G2/G5 reset operation/target/retirement replacement**, with explicit request/target child relations when that owner moves. Frozen prior phase and independent launch observation classify retirement; generation references are not redundant full intents. Preserve boundary exclusion and interrupted requeue replay. |
| Native `delivery` | `_integrate_accepted`, normal/replay control completion, scheduler, hosted status, startup, reset/DROP, drain, abandonment and cleanup dependency readers | **Relational authority**: exact execution/cycle and applicable ACCEPT admission; native expected-old product intent, settled product lineage, control parent and exact DONE target; atomic completion/cycle closure. A/H, ticket and review/publication identity join existing immutable subjects. The pending snapshot is read-only and excluded from coordinator JSON. See [delivery relation and effect inventory](exact-delivery-work.md). |
| `execution_ref_retirement` | Immediate and later ref/resource cleanup | **Independent retirement**: delivery completion cannot prove custody, worker retirement, actual occupancy or conditional release. Replace only at the later resource-effect boundary. |
| `failed_executions`, `automatic_retry`, `last_automatic_retry`, `force_retry_authorization`, `manual_retry_required` | Failure recording, scheduler/retry candidate discovery and operator admission; retry holds/budget can outlive bound execution | **Defer separate retry-grant/request-outcome cut**, coupled only to G5 continuation identity needed for exact at-most-one successor. Do not infer launch permission from failed outcome or drop manual hold. |
| `mutable_receipts` request → method/fingerprint/frozen acknowledgement/status | `_record_operator_admission`, `_mutable_receipt`, command completion/replay | **Defer request receipt/target relations with their effect owners** (reset/transfer/cleanup). Frozen cohort and result are replay contracts; cannot normalize acknowledgements alone or use request receipt as effect success. Settled removed-method receipts are inert retained evidence. |
| `workspace_cleanup`, `workspace_cleanup_event`, `workspace_cleanup_cursor` and per-resource decisions/receipts | Cleanup screening/retirement and published diagnostics; cursor/cohort can span passes and retries | **Defer G2/G4 release obligations** separately from transient presentation. Split real pending retirement from diagnostics when replacing that owner, not a new diagnostics blob table. |
| `abandonment_admission`, `abandonment_target_execution_id`, `abandonment_analysis`, `abandonment_publication`, `abandonment_retirements` (target → admission/analysis/publication/cleanup/receipts) | `abandonment_admission.py`, analysis worker, runtime proposal/terminal publication, per-resource retirement and recovery | **Defer bounded abandonment operation replacement with G2/G4**: targets/worker/effects/settlement together, preserving external review and historical terminal evidence. Embedded reports, manifest identities and transaction digest maps are operative, not opaque exceptions. |
| Settled `execution_product_transition`, predecessor/validated-product historical fields; obsolete operator recovery/clean reset/full resource/assignment fields | Startup validation refuses unsupported active state; adopted historical product transition and old settled receipts remain inert | **Keep historical evidence / refuse active obsolete contracts**. No compatibility fallback, synthesized proof or opportunistic erasure. |

No additional newly introduced operational blob was found in the resource or
workflow relations beyond the two corrected representations. Larger aggregate
copies above are explicit follow-up findings, not a claim that their eventual
retention or proposed G2–G5 schema is decided. Exact retention policy and the
coherent replacement design remain decisions for those assignments.

## Opaque exceptions and external formats

`worker_attempt` commits the exact execution/launch identity, START and root
before external launch; `is_unlaunched_transfer` and historical installation proof
use indexed native admission existence, including closed attempts. Process
identity, known outcome and watchdog facts are native typed relations, not
opaque payloads. Runtime process identity and stall reason are transient read
projections, not a second stored authority. Admission does not assert that a
process started, retired or succeeded. Installation candidate/source-retirement facts are scalar operation rows
in `workspace_installation`, not opaque evidence or generation custody columns.

Workflow `body`, abandonment reason and parse error are document/diagnostic text;
parsed dependencies/target/type are separate facts. Canonical report JSON,
checkpoint artifacts and review Markdown remain in Git with their existing exact
publication/byte checks. Immutable saved prompt journals/section manifests retain
the exact sent text and consumed review, not a regenerated current template.
They are not SQLite operational relation payloads. External JSON binding formats
remain unchanged; SQL rows do not replace their evidence obligations.

The earlier logical-custody inventory of pin receipts and candidate segment
outcomes/approvals/release is historical. Pins and scratch reservation/disposition
are now relational as described above; worker and formation/installation facts
also have native owners. Lifecycle outcomes and Git DROP disposition blobs remain
at their separate host/Git boundaries; the current filesystem inventory names
their actual consumers and lifetimes. Resource authorization alone still cannot
establish that an effect occurred or that a worker/resource retired.

## Reproducible row and proof inspection

Run the focused files `test_runtime_store.py`,
`test_resource_authorization_store.py`, `test_review_provenance.py`,
`test_resource_binding.py`, `test_resource_binding_owner.py` and
`test_workflow_consumers.py` through `./dev test -q`, optionally with a disposable
`--basetemp`. These use real SQLite and Git; store-only fixtures isolate SQL
constraints, while owner/resource/workflow fixtures exercise production producers.
The legal-move provenance regression persists actual verifier output and checks
consumed prefixes, exact current binding, restart and damaged-history refusal.

On those disposable databases inspect `PRAGMA table_info(resource_intent)`,
`SELECT position, commit_id FROM review_transition WHERE execution_id = ? ORDER BY
position`, all `sqlite_master` table names, `PRAGMA foreign_key_check`, and the
runtime payload's keys (avoid exporting prompt/report bodies). Representative
observations: the legal-move fixture retains positions 0–3 for decision/defer/
amend/promote, applicable-to-promoted progress and a distinct amended spec; the
native registration fixture stores path/head/branch as text with absent flags
NULL; the workflow owner fixture stores dependency `A` at position 0 under its
parsed blob and separate body `work\n`. Foreign-key checks on both inspected
provenance and workflow databases returned no violations. These are reproducible
local observations, not measurements of the installed instance or hosted CI.
