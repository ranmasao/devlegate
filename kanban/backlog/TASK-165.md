---
"type": "devlegate.ticket"
"title": "Close residual architecture and proportionality audit gaps after O00"
"depends_on": ["TASK-299"]
---
## Current residual scope — 2027-01-01
O00 externally completed the primary joint proportionality audit at product 180ce83efae46388929f374bff02b22b4fb0174b / control 450a912a, schema 23. TASK-267 f61d2947 did not change runtime. No duplicate audit of the completed scope. Still backlog until the curator schedules after the remediation slices; do not dispatch another full audit.
O00 measured ordinary stub execution/acceptance 292/313 Git launches, 285/161 DB connections, 559/325 SELECTs, 23/16 durable commits (real supervisor execution 303 connections, 592 SELECT, 26 commits). Prototype 213/213 Git, 4/3 connections, 229/147 SELECT, 21/15 commits; projected ~145/~135 Git, ~14/~10 commits absent product decisions. Manual 11/9 Git. Minimal real-Git/SQLite reference uses 16/16 Git, 6/3 commits and one connection, but omits production obligations and itself permits relaunch before return commit (independently reproduced same execution launches 1→2 after worker-step cut; cuts() reports relaunches without asserting zero). Do not claim 84 final-state convergence cuts prove no duplicate inference or full Devlegate semantics. Prototype 617 pass, 9 fail, 20 skipped, no whole suite: two proof injection gaps T0615 and T0612 retained in implementation tickets. No real GitHub network trace.
Actionable remediation scheduled TASK-305 (R1 first return, rebaseline TASK-285), TASK-306 (R2), TASK-302 (R4), TASK-307 (R5), TASK-303 (R6), TASK-308 (R3), TASK-301 (R7), TASK-309 (R9), TASK-310 (R8 execution markers). TASK-311 approved mandatory atomic R10. Rebaseline after the subsequent test consolidation waves; this audit remains backlog-only until explicitly scheduled. No-go TASK-163, deferred decisions TASK-304. Rebaseline before analysis; use changed effects and retained measurable gaps rather than repeat O00.
Remaining deliverable: independent TASK-073 criteria 1–7 matrix / criteria 1–8 human crosswalk; quantitative unmeasured abandonment, DROP, control reconciliation, native workspace application, large backlog and submodule routes; REWORK advanced (617 Git baseline, 538 prototype; TransferTransaction.prepare alone 294 launches) and RESET (296→294 Git) targeted amplification analysis; actual supported remote limitations/measurement only if possible without production mutations. Distinguish measured vs inferred, identify further bounded simplifications and proof gaps. Retain prior evidence and no human-gate waiver. Audit only; no code changes, no replacement of owner protocol.
## Historical context
Earlier requirements below are historical inputs; this residual scope supersedes broad measurement instructions and old scheduling.

## Primary scope — 2026-12-31, curator direction (supersedes earlier prioritization)

**Audit operational amplification, not merely latency.** G00 established that 292 Git subprocesses and roughly 285 SQLite connections/2514 statements during one ordinary execution are cheap locally, but that does not make them architecturally necessary. The question is why Devlegate performs so many more operations than a competent human performing the equivalent SDLC work, and how much of that amplification can be eliminated without losing required guarantees. Audit Git and SQLite together along the actual owner workflow, not as separate microbenchmark exercises. Runtime speed is supplementary, never a reason to dismiss excess operations.

### Method and baseline
- Rebaseline exact integrated product/control SHA and schema after admission; use disposable real Git repositories/remotes, SQLite, inert worker and fake/controlled external CI where necessary. Reuse A00–A10/G00/T00 evidence if available; do not rebuild their inventories. G00's manual comparison is incomplete. TASK-301–303 already contain targeted findings, not the limit of permissible simplification. Identify measurements taken before/after any already integrated changes.
- Trace end-to-end, separately: idle polling (per poll and typical bounded idle interval); ordinary ticket selection/preparation, worker admission/return/checkpoint/report publication; review acceptance/integration/cleanup; REWORK; ordinary explicit retry, RESET; representative interruption/reopen/recovery and bounded backlog catch-up. Separate effects by product/control/workspace and per execution vs fixed startup/steady state; include failures and retry amplification without mixing them into routine costs. If a route cannot be instrumented, say UNKNOWN, not zero. Exclude worker inference, worker's own Git/tools, tests and external CI costs from orchestration counts.
- Build a reproducible competent manual Git/operator script for equivalent initial/final outcomes, with explicit commands and counts, and a second minimally sufficient *automated* reference sequence including necessary persistent identity, report/provenance, process custody, crash/restart/idempotence, concurrent remote changes and owner authority. Human actions (view/check/decide) must be visible, not free omitted checks. Humans do not need a runtime database: do not divide SQL counts by zero or pretend manual work has SQL. For SQLite derive a defensible minimal durable fact/transaction/read budget from the required automated state transitions. Treat each reference as a proposal to validate, not a proven replacement.
- Capture actual Git subprocesses (including helper-internal invocations), semantic local/remote observations, ref/object reads, network requests and actual mutations; for SQLite capture opens/closes, schema validations, schema/introspection statements, data selects and writes, transaction boundaries, commit/rollback, repeated same-row/revision predicates, logical durable facts, and where observable commit/fsync proxies. Include the same causal trace across Git, SQLite and OS/process checks with exact subject/revision and event/effect boundaries, not only aggregate counts. Distinguish connection/statement counts, semantic operations and durable effects; never sum unlike units as a fake single metric.
- For each distinct repeated observation/validation or write group identify the invariant it proves, consumer(s), what mutation/external actor could invalidate it before the next use, whether that change is possible at this boundary, where an equivalent atomic primitive (SQLite transaction/constraint/CAS, Git CAS/lease, immutable content identity, owner serialization) already guarantees it, and which concrete failure would escape if removed. Classify **essential independent proof**, **redundant/no intervening invalidation**, **duplicated guarantee/avoidable projection**, **exception-only cost on normal route**, **unproven necessity**. Distinguish a required fresh proof after external effects from repeated reads of immutable or transaction-bound values. Do not equate precautionary repetition or defensive schema validation with safety by default.

### Required outcome
- Per scenario show observed counts, manual baseline where meaningful, minimally sufficient automated reference counts, excess and amplification ratio (where denominator nonzero), and proposed residual counts with confidence. Separate routine/exceptional and measured/projected. Show a ranked Pareto ledger by removable operation count, not only time, separately for Git, SQL, connections/schema checks, and transactions. Attribute heavy clusters to exact source paths and owners; identify N+1 scans, repeated reconstruction of previously proved facts, unnecessary traversals/connection churn, revalidation inside owner operations, redundant intermediate states/commits and duplicate Git/SQLite proofs.
- Propose a coherent simpler target happy-path sequence from selection to integration, with transaction/effect boundaries and minimal sufficient observations. Challenge the need for whole categories of operations, not just batching or caching the same redundant work. Prefer eliminating a proof obligation through a single authority or atomic invariant to making the repeated proof faster. Assess genuinely simpler failure routes (safe refusal and operator intervention where acceptable) separately; do not weaken approved guarantees without explicit curator decision.
- Look for material, potentially order-of-magnitude reductions in the largest redundant groups; do not optimize toward an arbitrary exact count, and do not claim a target without evidence. If hundreds of operations remain necessary, account for them by specific independent guarantee. Include a conservative evidenced reduction plan and a more ambitious conditional design with identified proof gaps. For the highest-value proposed cuts provide focused disposable counterexample/negative controls or explicit falsifiable regression plans showing required safety despite the cut, particularly at owner admission and pre-effect/reopen boundaries. No new test matrices merely to count calls; reusable diagnostic tracing does not become an exact-call-count product test.
- Deliver independently implementable, prioritized cuts with before/after operation budgets, concrete retired code/state/proof paths, dependencies, affected invariants, validation and deletion/consolidation of obsolete tests. Make clear which findings supersede/refine or are independent of TASK-301–303. Preserve TASK-073 historical correctness crosswalk using existing evidence plus targeted gap checks; no full repeat static audit solely for completeness.

Audit/report only, not implementation. Do not change tracked product files, runtime, control workflow (except ordinary execution report), add migration paths, introduce a native Git reader or add a cache/pool to make the same unnecessary work cheaper. No real provider requests from audit harnesses; use existing inert fixtures. If permanent report support is needed, prefer the existing report artifact, not new product infrastructure. Exact safety and product behavior remain unchanged pending curator review.

## Historical specification and additional correctness requirements
The earlier sections below remain evidence/context and required correctness crosswalk where compatible. The 2026-12-31 scope above takes priority over old scheduling and latency-focused wording. The independently commissioned O00 audit is complete. Only the new residual scope remains.

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. This date's scope supersedes the demand to recreate a complete static inventory: use A00 effects/imports, A04 ordinary routes, A05 failure cuts, A09 adversarial findings; A11 records TASK-266 delta and limitations. Reconstruct only selected paths needed to validate evidence, changed symbols/relations and unresolved effects. The remaining deliverable is quantitative native command/request/mutation/remote traces (including restart), exact comparable manual workflows, independent guarantees and costs, and explicit reduction opportunities/limits. Separate attempts from accepted mutations and local/native/remote costs. TASK-272 strengthens two replay oracles. If the external archive is unavailable, report this and use current targeted evidence; do not spend another run rebuilding A00–A10. Keep TASK-073 human gate; audit only.

## Post-audit scope and scheduling — 2026-11-28

Retain the full independent Git architecture/effect audit and TASK-073 crosswalk. Phase I–III identify local static effect maps and known legacy paths but do not account for all executed commands, conditional effects, runner semantics or full traces. Schedule after principal L/C/I and observation substitutions so evidence reflects the architecture actually retained. Each intervening implementation must still verify its own changed Git effects, authority and crash cuts. Include TASK-198–202, TASK-191 and subsequent committed-read paths; re-evaluate raw runtime runner/shutdown behavior, CAS, remote leases, exact effect acknowledgement and local-vs-remote classification. Use observed disposable traces, not source call-site estimates as measured counts. Do not conflate TASK-163 optimization with correctness of this architecture. Negative or unknown conclusions remain valid findings, not automatic TASK-073 approval.

## Proportionality audit — curator direction 2026-11-29

In addition to the existing correctness/effect inventory, compare representative complete normal workflows with a reproducible competent manual Git/operator workflow pursuing the same product outcome (include preparation, commit/push, review/integration and representative retry where comparable). Use equivalent initial/final states and explicitly list additional guarantees supplied by Devlegate; do not equate a human omitting safeguards with a safe automated alternative. Report absolute counts and ratios for local Git processes, remote commands/network observations, state-changing effects, durable state writes, independent evidence artifacts, repeated checks of the same predicate, and orchestration-only wall time where measurable. Separate startup/steady state, per-ticket work, background polling/cleanup, recovery, agent/CI time and environment variation; mark unavailable measurements UNKNOWN. Avoid misleading ratios for zero baselines. Use disposable traces, not real managed resources.

The desired routine overhead is a small multiple rather than orders of magnitude; no fixed numerical acceptance threshold is imposed. Identify which overhead buys an actual independent guarantee, which is redundant, and which exceptional automatic-recovery complexity could instead use safe refusal and operator intervention. Evaluate reliance on documented Git/SQLite/OS primitives and atomic effects rather than duplicated proof. Propose bounded simplifications with affected requirements, concrete failure classes and risks; any weakening of an accepted contract requires explicit curator decision. This remains an audit, not permission to change live policies or waive TASK-073.

## Scheduling

**Historical scheduling (superseded by current todo admission).** This is the prerequisite for the
deferred TASK-073 final architectural acceptance gate. It is **not** part of
the 0.5.7 release freeze, TASK-107 release cleanup or a general runtime
refactoring mandate.

## Context

TASK-073 is a parent story and human curator acceptance gate for removing
scattered raw Git operations from ServiceEngine and establishing coherent
transport, typed semantics and domain-workflow ownership. The last substantive
independent assessment was 2026-10-16 and found partially proven semantics,
unreviewed direct runner paths, missing full command traces, an ambiguous
`_git_runtime()` shutdown retry, and incomplete numerical comparison.
Its 2026-10-26 follow-up noted worktree retirement/candidate-screening costs,
but was not a fresh, complete final audit. The product has changed substantially
since then; neither the historical matrix nor line numbers and command counts
may be treated as findings about today's product.

TASK-073 now depends on this independent re-audit. TASK-165 produces **new
evidence**, not a verdict about whether the curator should approve the story.
A complete, honestly negative audit can still satisfy TASK-165; a favorable
report alone never closes TASK-073.

## Goal and audit reference

Independently re-evaluate TASK-073's architectural criteria **1–7** against
the **exact integrated product commit at TASK-165 execution/admission**.
Record that SHA and the relevant historical baseline(s) explicitly, including
the previously audited snapshot where available. Do not conflate a
source-level call-site reduction with a lower number of spawned Git processes,
or interpret historical source line numbers as current code.

Use the complete TASK-073 specification and previous rejected audit as
historical inputs; also account for **all integrated intervening changes**,
including changes to Git semantics, resource binding, recovery/rework handoff,
worktree retirement, reset, publication and runner/shutdown behavior.
Do not assume any named recent ticket fixed or worsened an earlier concern
without inspecting the actual integrated implementation.

## Required analysis

1. **Architecture boundaries.** Map transport runner, typed Git semantics,
   domain Git workflows and ServiceEngine. Inventory all current Git-command
   construction and executions, including delegated helpers, subprocess
   paths and any indirect runners in `runtime.py`, `git.py`,
   `execution_workspace.py`, recovery, reconciliation, binding, cleanup
   and other reachable modules. Distinguish legitimate infrastructure
   command construction from business logic and misleading one-line wrappers.
   Report LOC/module edges as supplementary structural evidence, not proof
   of good decomposition; do not propose generic VCS abstractions.
2. **Error and negative-result semantics.** Inspect/refute the previously
   identified examples and find any current cases where absent refs, false
   ancestry, corrupted/unreachable repositories, malformed output,
   shutdown interruption or OS/Git process errors are conflated.
   Check root commits and fail-closed behavior. Label confirmed defect,
   possible risk requiring reproduction, fixed historical issue and
   unknown separately, with exact current function/path evidence.
3. **Ownership and transactional proof.** Trace direct and nested Git
   effects for owner/thread/shutdown checks, WAL ordering, evidence
   pinning, expected-old CAS, remote lease, pre-effect re-observation,
   control/product/workspace isolation, worker retirement and
   idempotent crash/retry/reconciliation. In particular re-evaluate
   `_git_runtime` / `merge_pending` retry behavior on the current
   source instead of copying the 2026-10-16 finding. Do not weaken
   necessary re-observation to make process counts look lower.
4. **Executed-command/effect ledger.** For representative *full*
   code paths, including local read/history, remote control sync,
   attach/bootstrap, checkpoint/evidence ref publication, accepted
   integration, recovery/reconciliation/rework handoff, reset and
   worktree retirement (steady state and bounded backlog catch-up),
   account for every actually executed Git command, including
   helper-internal and conditional commands. Separate local read,
   remote read and state-changing operations with TASK-073's Tier
   1/2/3 convention (`fetch` counts as local-state mutation).
   Differentiate remote vs local effects. Note any nested N+1 scans.
   Compare against a reproducible historical baseline wherever
   evidence exists; label historical comparisons with missing traces
   **unproven**, not equal or zero. Explain every additional command,
   including local-only reads, and its necessary safety rationale.
5. **Focused independent proof.** Reuse exact-SHA hosted CI (pytest/
   coverage and Ruff); do not run a redundant unrestricted full
   local suite merely for audit. Use narrowly selected tests or
   disposable instrumented real-Git fixtures only where required
   to resolve concrete audit uncertainties. Distinguish observed
   traces from inferred/helper-level command estimates. Preserve
   owner authority and all operating workspaces.

## Required audit artifact

Publish a durable substantive report in the current execution's adjacent
`.md` report artifact (and only focused supporting product documentation
when justified), containing:

- Audited product SHA and historical comparison SHA(s), method and scope.
- Criteria 1–7 matrix: **PASS / FAIL / UNKNOWN**, exact current source
  references, reasoned findings and what evidence would close unknowns.
- A source-call-site/semantic-operation inventory and a **full
  executed-command trace table** by representative workflow and effect
  tier, including counts, conditions, sources, old/new comparison and
  every extra command's explanation.
- A prioritized list of **bounded, independently testable fixes** where
  implementation remains necessary, and explicit residual risks.
- An evidence-to-TASK-073 crosswalk sufficient for human review of
  criteria 1–8 without repeating the entire investigation.

The worker may honestly report `completed` when the **audit itself**
satisfies this specification even if architecture findings are FAIL.
Incomplete trace scope, fabricated baseline parity, absent evidence or
a claimed architecture pass based only on green CI makes the audit
`incomplete`, with actionable remaining work. Independent Reviewer
verifies report coverage and attribution, not presumed architecture
perfection.

## Boundaries

Audit/report only. Do not refactor runtime Git, alter workflows or Git
history, amend TASK-073, change installed services, operate on real
owner resources, silently schedule follow-up tickets, or authorize the
human curator's final decision. Preserve old reports, reviews, current
ticket identity and TASK-073's human-only APPROVE requirement. No
compatibility/migration machinery or invented customer obligations.

## SQLite admission cost lead — 2026-12-29

TASK-274 review candidate cd5db3290b35d58d1a5d4ef2d394d5d07a346ef0 (not yet integrated at observation) replaces native launch and worker-launch aggregate's two commits with one owner transaction. Within _replace, native admit_attempt reuses the already open transaction/connection and does not call schema validation again. However, the surrounding ordinary successful admission still opens separate validated connections for no_start_eligibility, ResourceBinding.prepare_worker_admission (custody, workspace_effects, latest worker, observe revision), and _save_state_locked (execution admission, resource binding, open cycle, observe state/revision, then _replace). This is a static lower bound of at least ten full _validate_schema calls across these named helpers, excluding other workspace/owner observations and conditional paths; not a measured total. _initialize_schema additionally reads user_version before its full validation, and native admission repeats a revision query within the existing transaction. Each full schema validation compares sqlite_master DDL declarations. Earlier TASK-259 comparable route reported 343 connections / 336 schema validations; see TASK-213. Rebaseline on the final integrated source.

Include this concrete path in the already required proportionality trace. Instrument actual connections, _validate_schema, schema/introspection SQL separately from substantive queries/OS proof, read/write transactions, commit/fsync proxies and elapsed cost for cold startup, ordinary admission, idle poll, no-start retry and reopen. Assess consolidation into a bounded store observation/transaction with one appropriate schema validation per connection or owner operation, and whether a validated long-lived owner connection or schema identity invalidation is justified after G5. Preserve failure/refusal semantics for incompatible, replaced, incomplete or malformed state, native SQL constraints, owner CAS, independent Git/OS evidence and read-only clients. Do not equate every repeated database read with independent proof, do not introduce a cache or connection pool without demonstrated need. Audit only; no new ticket or implementation authority under this entry.


## G00 evidence and residual scope — 2026-12-31
External G00 audited product 452b71508a190d9bfaeb7f5e8a1ece4637fd06e0 and control b0be2558c2f670bd7845d455a82142dcf2821113. Ordinary execution/acceptance: 292/313 Git process starts, ~1.1s each with local remote, 16/22 remote round trips; separately measured GitHub latency projects ~14/20s network cost, not production timing. No growth with ticket history or repository size in measured workloads; submodules, changed files and rework do contribute. Execution also observed ~285 SQLite connections/~2514 statements/~1.5s; investigate only with real effect-boundary evidence, not schema-check speculation. G00 source-mapped abandonment, DROP, control reconciliation and native workspace application without timing them; comparable manual workflows and full restart/failure route quantitative coverage remain unproved. Do not repeat completed inventory/measurements just to close this ticket. TASK-301/302/303 carry actionable findings; TASK-163 no-go, TASK-304 deferred. Remaining work must justify its cost by resolving the explicit residual evidence gaps, not spawn a direct reader or broad rewrite.
