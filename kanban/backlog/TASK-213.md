---
"type": "devlegate.ticket"
"title": "EPIC: Eliminate architectural debt and consolidate Devlegate runtime ownership"
"depends_on": ["TASK-207", "TASK-208", "TASK-209", "TASK-210", "TASK-211", "TASK-206", "TASK-212", "TASK-139", "TASK-165", "TASK-168", "TASK-073", "TASK-181", "TASK-013"]
---

## Milestone

Post-audit architecture program, initiated on 2026-11-28 during 0.5.8 self-hosted development. Cross-release parent tracking and final curator acceptance gate, not a release freeze or a runnable implementation assignment.

## Goal

Remove accumulated duplicate and obsolete live authority, consolidate durable operations and state-transition ownership, and establish semantic module boundaries that reduce the context an implementation worker needs without compromising correctness. A reliable single mutation owner, independently serviced lifecycle/read boundaries, and independently proven effects are the goal; fewer lines or files alone are not.

## Context

Three-phase audit baseline: product fb135883ef3ec584f456fddedc8daf7f723f2553; control 49d393aeccefcdb80c31df61716605d0b5d84bda. The detailed planning record is docs/architecture/post-audit-program-2026-11-28.md on control. It is historical architectural input; this epic is the durable tracking and acceptance record. Phase II and III audit archives are research inputs, not required access for child workers. Each child must contain its own bounded assignment.

Existing accepted transfer/checkpoint work TASK-198–202 and log/read work TASK-191 form part of the baseline; revalidate their retained invariants, do not redo them by default. No separate supervisor architecture is approved by this epic. A+C means one persistent workflow mutation authority and independent lifecycle intake/read contexts; existing contained workers and ticket-scoped resource ownership remain the baseline until evidence justifies a different model.

## Required behavior — epic administration

Keep this ordinary devlegate.ticket in backlog while the program is active. Devlegate has no native Epic metadata. Do not automatically schedule it, treat it as a monolithic worker assignment, or close it by moving directly to done. Architect/curator maintains the stage-to-ticket ledger and appends actual required child IDs to this epic's depends_on when the children are scoped and promoted to todo. Already identified mandatory children are listed above. Dependencies point from the epic to children, never the reverse; only done satisfies them. Existing child specifications and their genuine prerequisites remain authoritative; do not invent hard dependencies solely to encode recommended ordering. An abandoned child cannot satisfy a dependency: replace the mapping only through explicit reviewed scope disposition, retaining history and covering its outcome with another child or justified curator decision.

Stage labels describe outcomes, not a predetermined number of tickets. A stage may have multiple child IDs or share an ID with another stage if scope remains bounded. Record each mapping and evidence as it becomes available, including exact integrated SHA, report/review refs, unresolved conditions and disposition. Rebaseline after principal L1–L4 substitutions before instantiating C/I/D/P/G/R work. Conditional work is not an automatic dependency: record a measured trigger or a reasoned decision not to proceed, and add IDs if authorized. Do not mark a stage complete merely because an audit finished or a related ticket is done. An honest negative audit can be complete while the architectural outcome remains open.

Each child must leave a fully functional self-hostable integrated runtime, including normal worker launch/report/review/integration, shutdown and recovery. Prefer vertical substitution and delete superseded mechanisms. Preserve independent authority/effect receipts, immutable reports/reviews, WIP and necessary pins. Quiesce the old admitting runtime before incompatible upgrades, prove containment/owner retirement, install matching artifacts, verify readiness. No production migrations, historical synthetic authority, mixed-version compatibility or broad layout-only changes; only narrowly authorized one-shot untracked conversion of actually proven stopped local state. No arbitrary effect cancellation. Preserve stdlib-only runtime. No new always-on Git/query/scheduler/recovery/cleanup services. No new workers operating as competing mutation owners.

## Proportionality and sufficient correctness — curator direction 2026-11-29

Devlegate automates a competent operator's Git-based SDLC, not a general distributed transaction system. The mechanical work for comparable routine workflows should be a small multiple of a competent manual workflow, not orders of magnitude greater. This is an engineering objective, not an arbitrary fixed multiplier or permission to weaken essential safety. Measure Git processes/network round trips, durable transitions, independent evidence artifacts, repeated observations and orchestration-only elapsed time; separate normal work from exceptional recovery, worker/CI time and idle polling. TASK-165 owns the quantitative Git/effect comparison.

Trust documented guarantees of Git, SQLite, Linux and the standard library within supported environments; verify our use of them rather than re-proving their internals. Prefer existing atomic primitives, the weakest sufficient proof, and current preconditions over reconstructing history that adds no independent authority. Every extra proof, state, effect or repeated check needs a concrete failure class or product requirement. Distinguish normal automation, realistic recoverable failures, and exceptional contradictions where safe refusal with actionable operator diagnosis is sufficient. Preserve WIP, sole mutation ownership, authorization, exact effect evidence and honest uncertainty; no blind retries or unsafe evidence deletion. Do not silently relax accepted safety requirements: any proposed change in recovery policy or proof contract needs explicit curator disposition with evidence.

When scoping C1–C3 and later convergence, question necessity as well as duplication; do not merely centralize an oversized protocol. Consolidate associated test matrices and documentation along with implementation. Prefer one independent proof of a common semantic contract plus representative tests proving each entry path actually enforces it; retain distinct real topology/effect or crash-boundary tests where they demonstrate a genuinely different guarantee. Delete obsolete tests and redundant fixtures rather than preserving a second implementation of the architecture. New tests need a meaningful requirement/failure class and justification of incremental proof value. Coverage and test counts are diagnostic, not targets.

After the principal refactoring, use TASK-165/168/181 and the resulting rebaseline to reassess residual complexity and cost; a further architecture audit is an option if evidence warrants it, not an automatically scheduled project or dependency. TASK-168 must consider a requirement-first replacement test design (selective reuse of valuable existing tests), not merely incremental cleanup or coverage expansion. Returning full CI toward the historical 2–3 minute range on comparable resources is an aspirational engineering direction, not a mandatory gate; measure before choosing a feasible target. Do not start wholesale test replacement during current L-stage work. Any later replacement or reduced automatic-recovery policy requires separately reviewed bounded scope. TASK-013 consumes actual remaining high-value proof gaps, not a mandate to add coverage everywhere.

## Stage ledger and completion criteria

Initial stage status is OPEN unless an explicit disposition below says otherwise. Review the actual integrated source, not merely the ticket status.

### S1 — lifecycle escalation / terminal outcome (TASK-207)

Complete when repeated graceful/force lifecycle actions share canonical exact instance/request identity, opposing intents are refused, and terminal outcomes cannot be downgraded by late ACK, SIGTERM or requester loss. Force permission follows durable exact cancellation/manual retry hold; no permission after uncertain writes. Stop completion requires independent retirement and separate owner release/managed manager proof; unavailable evidence remains blocked/uncertain. Bounded nonblocking manager submission is distinct from drain. Demonstrate held contained worker, direct/internal/managed paths, late signal and failed durable writes, nonempty/unknown containment, real Git and operator-lock delays. Record actual systemd capability limits and residual admission/exit measurements. No instant completion promise or kill bypass.

**2026-11-28 — S1 delivery:** TASK-207 is done, integrated product/checkpoint `68a2cda41d87f39735db52c0f1119aa7fe30f91a`, integration control `0d6b255b5c5157735488b4b78ee9157c7fea4101`, acceptance control `a64055546229b36dc908d8251a017e7305709ef4`, execution `9ada253cb44a4b33815f8489af990318`. Exact hosted CI 46173080842 / 141065634318: 2790 passed, 5 skipped, 1 warning, 82% coverage, Ruff green. Final review verified pre-admission managed recipient binding, exact receipt/retirement and error boundaries; previous REWORK artifacts remain immutable. Implementation accepted; optional real user-manager/delegated-cgroup topology not exercised (UNKNOWN, explicitly permitted by TASK-207). Do not represent fake-runner evidence as real manager proof. Reassess this limitation in final epic evidence and residual S2 separately. Existing measured admission/exit and operator/Git/state contention candidates are recorded in integrated docs/DEVELOPMENT.md. Installed runtime upgrade/readiness is operator-local and not established by this Git observation. No new S2 implementation authorized by this entry.

### L1 — remove unbound checkpoint/publication authority (TASK-208)

Complete when every active checkpoint/publication path, including replay, requires current generation, exact worker retirement, report/result/source/predecessor and admitted operation authority before effects. No unbound live checkpoint/push/recognition or receipt exception remains; historical settled evidence remains readable. Prove bound first/replay, no-op/nonempty, lost acknowledgement, product drift/manual hold and refusal of unbound state before Git/SQLite effects; preserve exact remote paired acknowledgement/lease and CAS.

**2026-11-29 — L1 delivery:** TASK-208 is done, integrated product/checkpoint `720e21eb2b731ad03aba8204bf6e8e4eb01cb377`, integration control `60e1f026628a56eb3468515cda59cfc573a86c27`, acceptance control `6a909ae0681c8e3edbc4257eb692f845cd06017b`, execution `d63a95657a314d4f897d0d5aa09e1b98`. Exact hosted CI 46267358667 / 141360220850: 2818 passed, 5 skipped, 1 warning, 82% coverage, Ruff green. Review established current bound checkpoint/publication authority, independent worker start and retirement, historical handoff proof, exact paired remote acknowledgement/lease, nonempty/no-op and retained REWORK same-base continuation, and refusal before continuation effects. Prior review and failed execution evidence retained. A pre-existing buffered IPC test race was corrected in the final test-only REWORK; worker reported reproduction at iteration 9 and 100/100 corrected repetitions. Cumulative own production Python delta +185, test Python +1039, Markdown +59; this is authority hardening, not yet checkpoint convergence. Documentation duplicates portions of the authority contract and sometimes conflates pre-checkpoint and post-checkpoint proof; consolidate and clarify stage-specific receipt requirements and independently proved worker start during C1–C3, rather than expanding parallel descriptions. Local installed-runtime upgrade/readiness not independently observed; quiescent boundary remains mandatory. No migration or new C-stage authorization. L2 TASK-209 is next; preserve L1 guarantees and do not carry obsolete active paths forward merely for old fixtures.

### L2 — remove legacy stranded/retry normalization (TASK-209)

Complete when stage-less/pre-checkpoint normalization and missing-marker migration writes no longer grant live mutation or retry authority. Modern stranded/retry paths require exact attempt, launch/retirement evidence, source and retained WIP/manual hold. Explicit null at legitimate pre-launch boundaries remains distinct from obsolete state. Prove modern continuation and legacy no-effect refusal without discarding uncertain effects, clean idle state or historical evidence.

**2026-11-30 — L2 delivery:** TASK-209 is done, integrated product/checkpoint `4e7fccdcb85133a554d6fa35bc27019a9cc82dad`, integration control `48c83d0860f76bd017f85e9210b4578651bfa071`, acceptance control `84a3a7b44f83b78fa034750d3b69fcdcba8b2570`, execution `d71ebd0fc793491bbc70134560005eba`. Exact hosted CI 46311753719 / 141499483262: 2828 passed, 5 skipped, 1 warning, 82% coverage, Ruff green (999.51 s). Cumulative own production Python -233 LOC, test Python +268, Markdown +11. Removed separate legacy normalizer, interrupted retry projection and implicit pre-worker ownership backfill; review established early missing-marker/generation refusal, forced retry proof ordering, exact remote expectation including absence, and authentic waiting reviewed-transfer missing-binding refusal. Previous REWORK evidence remains immutable. Final correction replaced a broken synthetic fixture with real reviewed-transfer setup; worker reported restored disposable development environment and focused tests/lint/diff check. Mirrored state-validation baseline and test fixture amplification remain TASK-168 audit candidates; no blanket test rewrite authorized. Historical stage names and separate operator SHA recovery/drop boundaries remain for their scoped follow-ups, not ordinary stranded normalization authority. Local installed runtime upgrade/readiness not independently observed; quiescent boundary mandatory. L3 TASK-210 next, then L4; no new dependencies or expansion of current scope.

### L3 — retire old SHA recover mechanism (TASK-210)

Complete when the obsolete unbound SHA workspace recovery command, backend/receipt/replay authority and sole legacy validators/consumers are gone. Inventory consumers; retain only mechanics independently required by modern bound prelaunch repair, exceptional reconciliation or abandonment recovery. Prove refusal of synthetic ownership and successful modern recovery; no compatibility aliases or manufactured generation bindings.

### L4 — retire unbound active drop (TASK-211)

Complete when active drop requires exact modern generation/disposition authority; no topology-only legacy pin/delete path remains. Already admitted partial retirement retains exact disposition/pin/remaining custody; remote retirement ordering, occupancy and independent proof are preserved. Investigate local check-then-delete race and use exact ref CAS where confirmed; prove lost ACK, process loss, partial absence and foreign replacement refusal. Do not expand into a universal reset/retirement transaction.

### O1 — independent committed/read-only observation (TASK-206)

Complete when committed ticket/execution/prompt and service inspection reads use attributed immutable snapshots and bounded independent scheduling/IPC without taking mutation owner queue or performing fetch/index/write. Cache and cancellation are safe, privacy boundaries preserved, stale-but-attributed commit distinct from unavailable. Prove held worker and long read coexist with priority lifecycle, concurrent control publication/reopen, and actual measured Git/owner costs. No second owner or new read service.

### O2 — residual live workspace reads (TASK-212; depends on TASK-206)

Complete when live workspace ls/inspect/prune preview use smallest honest independently scheduled observation, with explicit unavailable/stale results and fresh authoritative re-observation before mutations. Remove redundant observer slot/poll/safe-point machinery only after all consumers are accounted for; passive flock observation must not obstruct owner startup or be interpreted as authority. Demonstrate concurrent owner/recovery/read cancellation and unchanged mutation safety.

### C1 — common bound checkpoint advancement (future child IDs; after L1)

Complete when first execution and replay advance one existing bound operation through reserve/effect/settle, with duplicate inline checkpoint algorithm removed and durable stages retained until reader/authority equivalence proven. No-op H==start with durable receipt differs from never attempted; missing receipt cannot synthesize success. Prove all relevant crash cuts, retired worker, dirty WIP/index/submodule handling, exact H and no duplicate attempt. Publication/lifecycle remain functional without C2/C3.

### C2 — common post-H publication (future child IDs; after C1)

Complete when normal, replay and same-base continuation share exact post-H classification/advancement, not separate orchestration. Fresh admission requires current product policy while already admitted intent settles its exact effect by paired branch/ack marker and lease; retain H across drift/abort and never repush ambiguous effects blindly. Prove before/after-admission product drift, lost ACK, unknown remote, same-base and graceful/forced drain/manual retry priority. Existing lifecycle remains usable without C3.

### C3 — common lifecycle gate and control completion (future child IDs; after C2)

Complete when normal/replay share lifecycle gate, exact control publication and completion finalization. Curator explicitly resolves freshness semantics for normal versus replay and zero delta (exact H==base, not equal tree); preserve independent control proof, immutable report, eligible linear drift and no new worker for a proved no-op. Prove before/after intent/effect/lifecycle cuts, control drift, partial report/move, lost ACK and abort. Remove stage markers only after all readers/authority consumers are proven equivalent; do not merge distinct SQLite and remote proofs.

### I — accepted integration convergence (future child IDs; independent)

Complete when normal and replay accepted integration use one shared effect core/settlement and persist the actual proved final control HEAD, not an earlier sampled HEAD. Preserve fast-forward or eligible reviewed non-FF merge, distinct product acknowledgement and control completion rooted in proved predecessor, exact ticket/report/dependencies, compatible control adoption, benign later advance or explicit reopen. Prove product/control crash cuts, concurrent control advancement and cleanup, no extra worker or product mutation. No fictitious cross-ref atomic transaction.

### D — diagnostic cleanup inventory separation (future child IDs; independent)

Complete when diagnostic-only cleanup inventory/timestamps no longer cause authoritative runtime WAL updates, if current consumer inventory confirms no authority use. Keep actual effect/cursor/fairness state if necessary; detached diagnostic view has truthful freshness/unknown and restart behavior. Prove cadence, fairness, no authority writes for timestamp-only changes and no new authoritative store. If premise no longer applies, record exact current evidence rather than implement redundant changes.

### P — typed planner routing (future child IDs; independent)

Complete when planner outcomes use typed semantics rather than human reason string/prefix parsing and duplicated classification, while current observation attribution and freshness remain explicit. Share only pure decisions from the same sample, reobserve at effects, preserve all scheduler/blocked/runnable semantics. Prove reason wording changes do not alter routing and stale samples cannot authorize mutation. No new planner state/protocol.

### G0 — resource identity/lifetime decision (future research child IDs)

Complete when disposable experiments and actual custody/effect inventories compare T (ticket-scoped reused resources), G (unique per generation), and H (resource-generation/attempt separation), with quantified removed handoff/rewrite/install/retirement proofs versus retained independent proofs, dirty WIP/index/untracked/submodule/attribute transfer, retention/ref counts and scan costs. Distinguish resource lifetime from execution/report/worker lifetime; no mutable alias as second authority. Curator selects or retains a model based on evidence. If a change is selected, add bounded implementation children and require vertical tested custody/retirement substitution before epic closure. No layout-only migration or mandatory redesign; G0 does not gate L/C/I/O.

### R — narrow reset observation/classification convergence (future child IDs)

Complete when clean reset and ticket reset share only proved common exact observation/next-step mechanics, with distinct clean/discard admission and terminal disposition policies retained. Resolve TASK-189 reset destination policy explicitly before changing that behavior. Check zero-delta/drop same-ref/worktree replacement concerns separately, reproduce before fixing. Prove partial effects, exact leases/CAS/occupancy, no unwanted deletion, no premature admission. No general retirement transaction. May precede G0 only if no broad custody model change.

### W — ordinary failed execution continuation (TASK-139; after L2/C2 as planning order)

Complete when modern owned failed H plus authentic prior review can requeue using exact first-parent history, no unnecessary transfer on same base and one shared transfer on eligible advanced base. Preserve WIP, source/report/retirement identity and drift refusal. No historical adoption, old native rebase path or additional CLI. TASK-140–144 remain frozen until formal reviewed abandonment or explicit curator-approved new disposition; do not silently reactivate or treat them as dependencies.

### H0 — handled fingerprint simplification (conditional after L2/O1)

Complete when comparison proves current revision and durable reconsider/reset semantics are equivalent to raw todo fingerprint suppression across same bytes/different disposition and same HEAD/different bytes, including failures, forced holds and explicit retries. Remove redundancy only if equivalence proved and tested. Otherwise retain necessary evidence with documented rationale. No unconditional deletion.

### S2 — residual lifecycle admission contention (conditional after S1)

Complete when separate admission/exit measurements attribute residual delays to actual operator/state locks or synchronous effects. For justified fixes, prove shortened critical sections without allowing another owner, late force permission, duplicate effect or lost uncertain state. If no justified change, record measurements and retain current contract. No arbitrary Git cancellation, blanket timeout inflation or global async rewrite.

### B0/B1 — supervision reassessment / conditional P1 (after S/O/C/I)

Complete B0 with evidence identifying whether a supervision-specific independent lifetime problem remains under A+C, distinguishing it from operator lock/Git latency and read scheduling. If P1 is justified and curator approved, B1 requires a complete vertical replacement preserving launch/tools/egress/termination/retirement/owner-loss/replay and all supported hosting, with demonstrated improvement and no half protocol. Otherwise document retention of contained worker model. P2 survival/reconnection across mutation-owner loss is not authorized; would require a separate explicit architecture decision.

### Residual diagnostics, scope and audit gates

TASK-085 and TASK-167: rebaseline residual diagnosis/taxonomy and exceptional repair UX only after L/C/O; refine/schedule only if actual gap remains, no duplicate repair backend. TASK-126 remains incident-scoped, TASK-157 issue register, TASK-163 deferred read optimization research, TASK-012 OpenCode adapter extraction separate from supervisor lifetime, TASK-189 explicit product policy gate. These are not unconditional children; record relevant decisions and add dependencies only for accepted program work. No obligation to implement frozen/obsolete directions. Adapter telemetry / Lab is separately tracked, not an epic closure gate.

TASK-165: full independent Git effect/command audit after principal L/C/I/O substitutions, exact SHA, actual disposable command traces, negative/unknown versus absent, local/remote mutations, WAL/CAS/lease/receipt and owner/shutdown behavior. Complete audit requires all evidence, not necessarily PASS; TASK-073 requires explicit human APPROVE after actual criteria are met or explicitly dispositioned under its own contract.

TASK-168: whole collected suite and fixture proof audit after principal substitutions, exact counts, semantic proof boundaries, independent topology/effect tests, timing independence and causal race proof, verified gaps and prioritized bounded remediation. TASK-013 consumes it for selected high-value missing proof and may split further work. No percentage-only closure, obsolete legacy positives or blanket timing inflation.

TASK-181: complete module/import SCC and runtime coupling audit using current Git/test evidence, including private owner callbacks, shared state/effect edges, type/deferred imports and concrete bounded decomposition recommendations. TASK-181 is audit only, not the implementation of final decomposition. Create and attach actual decomposition children as warranted; complete this stage when remaining responsibility and authority boundaries are explicit, avoidable coupling and duplicated transitions identified by the audit are removed or explicitly justified, and evidence compares before/after semantic edges and independent tests. No mechanical LOC target, generic common module, or arbitrary interface inflation.

## Acceptance criteria

- Each mandatory stage has an explicit final disposition and mapped done children with independently reviewed integrated evidence; conditional stages have measured decisions, and authorized work is done. No unresolved mandatory outcome, hidden replacement path, or unreviewed exception.
- Exact integrated product demonstrates the selected architecture: one mutation authority, independent lifecycle/read contexts, consolidated first/replay transitions, no unsupported legacy live authority, distinct durable proofs, clear resource and module ownership. Quantify real removed/retained paths, state writers, effect and dependency edges relative to a pinned baseline; distinguish structural improvement from moved LOC.
- Current Git and test proof audits and human Git gate are complete, remaining high-value findings have been addressed or explicitly dispositioned by curator, and relevant final decomposition children are integrated. Exact final CI and targeted operational proof green; limitations explicitly recorded.
- A final stage-to-evidence matrix on the current integrated product HEAD records PASS/FAIL/UNKNOWN, exact artifacts and residual risk. Negative or unknown required criteria block final approval. Human curator explicitly decides whether the epic is complete. Until then it remains backlog. If later scheduled as a final audit-only gate, no broad code changes; Devlegate owns finalization through ordinary workflow.

## Required regressions

At final assessment cross-reference each stage's concrete regressions and exact integrated CI, refreshing affected evidence after intervening changes. Cover normal and interrupted worker lifecycle, failed report/review/rework/accepted integration, exact checkpoint/publication/recovery and remote acknowledgement, reset/drop/retirement and ownership loss, read concurrency and shutdown admission, direct/internal/external/systemd where supported, packaging and quiescent self-hosted installation. Require representative real effects and explicit causal synchronization; do not infer safety from green mock-only tests. Audit-only final assessment may report incompleteness and identify bounded follow-ups. No automatic closure or production state migration.
