---
"type": "devlegate.ticket"
"title": "Re-audit focused test coverage, placement and proof strength against current suite"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. A08 inventoried 1,945 test families, deeply inspected 216 (~11.1%); A09 adjudicated selected claims. Do not repeat whole mechanical family/fixture graph; check post-audit changes and inspect the remaining priority proof groups, with actual pytest collection and setup/call/teardown/CI measurements. TASK-272 replaces two weak cross-owner oracles with negative controls; carry its result forward. Start from required observable guarantees and minimum independent proofs, compare replacement vs consolidation, quantify duplicate tests and actual cost; no deletion solely from static references/coverage or blanket skip. TASK-013 consumes precise selected proof gaps. No mandatory unrestricted suite rerun for audit alone.

## Post-audit scope and scheduling — 2026-11-28

Retain whole-suite proof audit after primary architectural substitutions. Phase II inspected only selected test groups, not the entire collected suite. The obsolete tests/FOCUSED_TEST_AUDIT.md is already absent at the audit baseline fb135883ef3ec584f456fddedc8daf7f723f2553; verify references and do not regenerate it. Explicitly distinguish fixtures sustaining obsolete live authority from modern behavioral tests and independent cross-layer proof. TASK-013 should consume this inventory for bounded missing-proof implementation, not repeat the full audit.

## Requirement-first test architecture and cost audit — curator direction 2026-11-29

Treat accumulated tests as candidates for retention, not an append-only compatibility contract. Start from current product requirements and material failure classes, identify a minimum sufficient independent proof set, then map the existing suite onto it. Consider a replacement test architecture with selective reuse of valuable existing tests as an alternative to incremental refactoring; compare both approaches and recommend bounded staged work. Preserve distinct proof of real Git/SQLite/process/IPC boundaries, WIP, authorization, single-owner semantics, durable operation recovery and safe refusal. Trust documented guarantees of dependencies and test Devlegate's use of them, not their implementation. Do not demand tests for every branch, diagnostic string, historical mechanism or Cartesian product of state dimensions. For common operations, prefer one semantic matrix plus proof of enforcement at each relevant entry point; retain independently valuable cross-layer and causal crash tests. Coverage and case counts are observations, not retention or acceptance targets.

Measure actual cost on a pinned current baseline: full CI wall time, per-case/module setup/call/teardown, aggregate test time and CPU/I/O where measurable, Git repository/worktree/subprocess counts, repeated fixture setup, worker utilization and work-stealing/xdist balance and tail latency, toolchain/runner configuration, flakes and rerun cost. Separate measured facts from estimates; use existing CI evidence and bounded profiling to avoid needless full runs. The curator recalls earlier reduction from 7–8 minutes to 2–3 minutes primarily through work-stealing parallelism; treat this as historical motivation, not a verified comparable baseline. Returning toward 2–3 minutes on comparable resources is an aspirational direction, not an arbitrary mandatory threshold. Quantify expected savings and proof tradeoffs; no mandatory LOC or coverage percentage.

Provide a requirement-to-proof/cost inventory with concrete keep/consolidate/delete/replace/add candidates and rationale. Identify realistic defects not currently caught and propose selective mutation/fault experiments in disposable copies (e.g. omitted authority/retirement or lease checks, duplicate effects), with no permanent production mutations, to assess the proposed minimum proof set. Do not blindly delete tests or equate green CI/line coverage with sufficient proof. If a requirement is obsolete or should be replaced by safe refusal, identify the necessary curator decision rather than silently dropping it. Retain existing exact-checkpoint CI until a separately approved change. This audit must deliver evidence and a design proposal; wholesale replacement, test deletion campaigns, CI policy changes and new coverage work require separate reviewed implementation scope. TASK-013 consumes justified residual proof gaps after this disposition.

## Scheduling

**Future iteration after release 0.5.7; backlog until explicitly scheduled by
the curator.** This is an independent evidence-first assessment of the actual
test suite, not part of the frozen 0.5.7 implementation scope and not a
dependency of release cleanup or CHANGELOG completion. Any resulting bounded
test refactors or gap-coverage additions require separately reviewed tasks.

## Motivation

The old `tests/FOCUSED_TEST_AUDIT.md` describes a snapshot of **1,136 collected
tests across 56 modules**, and earlier local pass/coverage counts. That
snapshot is not current: the checked 0.5.7 product contains **87
`tests/test_*.py` modules**, and hosted CI for the exact historical
0.5.7 cleanup candidate `d64f388b3919a0b48ccd5ee1abde7e2ac2abe35e`
completed **2,273 passed, 3 skipped**. Numbers here establish why the old
audit is obsolete; they are *not* a future inventory or an assertion that
the suite still has the same content when this ticket executes.

The old file contains detailed per-module test counts, historical
before/after refactoring notes, timings and former module ownership. It is
not a current product contract. It should not be retained in maintained
product documentation merely as an archival record; the historical blob
is available in Git. Where an old current-document reference such as
`tests/TEST_PLACEMENT.md` links to it, replace the reference with a
durable current testing rule or `tests/TEST_BOUNDARIES.md`, not another
stale report. Coordinate any **0.5.7 removal** of this old audit with
the already-running TASK-107 review; do not edit TASK-107 or alter its
in-flight canonical ticket from this future audit.

## Goal

Independently inspect the **entire then-current collected pytest suite**,
including parametrized cases and support/fixture modules, to assess:
- the actual semantic domain ownership and test placement;
- the proof strength of each important safety property (pure/component,
  engine semantic, IPC owner handoff, independent service/CLI/process,
  real Git/SQLite/submodule/distribution effects);
- duplicated, brittle, obsolete or implementation-mirroring tests versus
  intentional independent cross-layer coverage;
- important gaps, weak fail-closed cases and ineffective assertions;
- realistic focused edit-loop selections and their relationship to the
  stronger CI, packaging and crash/restart evidence.

Treat the maintained `tests/TEST_BOUNDARIES.md`,
`tests/TEST_PLACEMENT.md`, `tests/RECOVERY_MATRIX.md` and
`tests/CONCURRENCY_MATRIX.md` as existing *claims to verify against code*
rather than unquestioned sources of truth. Keep them focused on current
contracts, not implementation history.

## Required investigation

1. Record the exact integrated product SHA under inspection, the
   collection/test toolchain, module/file and collected case inventory
   from `pytest --collect-only` (including parametrization), skipped/
   deselected conditions and relevant hosted exact-SHA CI/coverage. Do
   not infer case count from Python function counts or static filenames.
   Where CI gives an adequate reliable result, reuse it instead of
   rerunning a costly unrestricted suite simply for the audit.
2. Map every test file to its actual semantic owner/proof boundary
   using fixtures, direct/test doubles, real service process/IPC, Git
   operations, SQLite, subprocess, failure injection and assertions.
   Verify whether support modules contain only reusable setup versus
   hidden test cases, and whether collection actually runs all intended
   cases.
3. Examine overlaps among focused, integration and cross-layer tests.
   Mark genuine redundant coverage, purposeful independent proof,
   repeated setup cost, over-coupled test internals and suspicious
   missing assertions *separately*; do not label two tests redundant
   merely because they cover the same feature or share mock calls.
4. Recheck ownership, provenance, WAL/CAS, uncertain external effects,
   exact identity and crash/restart admission, recovery/reconciliation,
   control/product/workspace isolation, shutdown/retirement, worker
   lifecycle, review feedback, operator IPC, packaging/runtime
   resources and license preservation against the boundaries each
   claim actually requires. Identify examples of gaps and execution
   cost only from verifiable current evidence.
5. Review current focused test selections and unit-to-integration
   escalation guidance. Recommend a *small set* of semantically
   meaningful developer commands rather than an inventory which must
   be manually updated for every newly added test module. Do not
   create permanent "ever removed tests" or "excluded artifacts" lists.
6. Distinguish (a) clearly removable historical audit narrative from
   (b) maintained testing rules and (c) necessary reproduction
   procedures. Preserve stable contracts; do not retain obsolete
   statistics, timings, ticket references or old report tables in the
   current product tree.

## Timing independence and portability of behavioral proof

Functional correctness must not depend on CPU architecture, execution speed,
scheduler interleaving, or transient host load, within the supported Linux,
Python and required kernel/filesystem capability envelope. Do not equate this
principle with an assertion that every hardware/OS combination is supported or
that resource exhaustion cannot prevent operation.

Extend the whole-suite inventory to identify and classify timing dependencies
in tests and shared fixtures:

- Fixed sleeps used to presume that another process/thread reached a state;
  polling/readiness conditions with real causal evidence versus time-based guesses.
- Negative assertions based only on a short wait (for example, an operation
  has not completed after sleeping), which can pass because a thread was never
  scheduled. Establish that the contender reached the relevant boundary first;
  use explicit handshakes, barriers, pipes, controlled locks or fault cuts and
  assertions on observable state/effects to prove ordering.
- Real elapsed-time assertions and short deadlines that implicitly require
  a particular host performance; distinguish genuine product latency contracts,
  performance measurements, test watchdogs, and functional correctness.
- Tests of actual clock-dependent policy (timeouts, retry/backoff, expiry):
  prefer locally injectable monotonic clocks or deterministic time advancement
  for semantic boundary tests, retaining representative real-clock/process
  coverage where it proves a distinct contract. Do not require a global clock
  framework or weaken actual product deadlines.
- Races, shutdown, retirement, IPC, Git and SQLite tests that use timing
  assumptions instead of proving the relevant causal interleaving. Preserve
  independent real-process/kernel/Git proof where needed; a mock passing is
  not a substitute for the actual boundary.

For each important finding record the exact test/fixture, property under test,
timing assumption, possible false-positive and false-negative outcomes,
observed reproduction versus static inference, and a proposed causal proof.
Distinguish a watchdog expiry (no proof obtained within the test budget,
requiring diagnosis) from a demonstrated invariant violation; neither is
a passing test. Keep finite, defensible watchdogs and cleanup so hangs cannot
stall the suite indefinitely. Do not hide failures with blanket timeout
inflation, unconditional reruns, skips, or assertions weakened to match
implementation. Where useful, propose a bounded disposable comparison under
controlled CPU/I/O contention or constrained scheduling; no stress on actual
self-hosted resources. Record limitations of platforms not exercised and
separate environment capability failures from semantic failures.

Motivating evidence: during TASK-207 rework the worker reported timing-sensitive
daemon recovery failures under heavy host package-build/I/O load on 2026-11-28;
the operator independently confirmed a concurrent long-running Wine build.
This establishes a plausible confounder, not causation for a specific failed
test or permission to disregard red CI. Rebaseline against the integrated
suite and identify concrete affected cases rather than treating all timeouts
as flakes.

Include a timing/causal-proof classification and prioritized bounded remediation
recommendations in the audit deliverable, with explicit PASS / FAIL / UNKNOWN
where proof is incomplete. TASK-013 and any separately approved follow-ups
consume the inventory; this audit does not authorize a wholesale test rewrite.

## Evidence and deliverables

Publish a substantive, durable **execution report in the control plane**
with exact SHA, methods, collected inventory, proof-boundary matrix,
specific examples of overlap and missing/weak assertions, severity,
focused commands, and bounded prioritized recommendations. Include an
explicit **PASS / FAIL / UNKNOWN** assessment of the maintained suite's
important documented claims, with falsifiable evidence for each.

Do not create another permanent `tests/FOCUSED_TEST_AUDIT.md` or its
replacement carrying counts/tables that will immediately age.
Only update/replace current `TEST_BOUNDARIES.md`,
`TEST_PLACEMENT.md` and other maintained test guides if changes are
**small, immediately justified and current-behavior oriented**; no
historical ticket links or investigation chronology in shipped docs.

## Acceptance

- A complete current-suite accounting, with the boundaries of observed
  versus inferred evidence explicit; no recycled 1,136/56 inventory
  or unverified assumption that historic 2,273 pass/3 skip still applies.
- Specific test-module claims checked against actual tests and production
  behaviors rather than filenames alone.
- Intentional cross-layer duplication distinguished from useless tests;
  gaps are actionable with exact scope and proposed regression proof.
- A compact focused-testing guide based on semantic domains and stronger
  proof requirements; full CI remains the baseline for release readiness.
- The obsolete standalone audit document has an explicit removal/reference
  disposition; its historical content can remain in Git/control evidence.
- Audit-only completion is valid even when the findings are negative.
  Do not silently remove a large number of tests, refactor runtime or
  regenerate reporting frameworks. New implementation work needs
  separate human-reviewed scope and an exact-checkpoint CI gate.

## Concrete reduction candidate — CLI stdout proof, 2026-12-03

TASK-234 exact checkpoint 0d7ef0cdcd97b17a8b956d5b7afbb54fddc6c07b, hosted CI run 47137222093/job 144362538763: 2767 passed, 1 failed, 5 skipped, 1283.79 s. The failure was tests/test_cli_broken_pipe.py::test_consuming_pipe_preserves_output[console-args0]. Both invocations of version --json exited zero; pipe capture reported direct_url=present, editable=yes, installer=pip, while direct file capture reported unknown for those three values. No stdout loss or corruption was demonstrated. The exact cause of the metadata change is not established; concurrent test/environment interference is a hypothesis, not a proved flake. TASK-234 did not change runtime_identity.py, the version command or the stdout wrapper. A same-checkpoint failed-job rerun was requested; this entry is not a CI waiver.

Current test_cli_broken_pipe.py has 20 statically identifiable parametrized cases: 8 closed-reader version cases (entry point x buffering x output form), 2 closed-reader status cases, 2 consuming status cases, 4 consuming version cases, 2 command-error cases and 2 unrelated-I/O-error cases. Rebaseline collected cases and actual cost when addressed. main()/_CLIStdout centralize stdout write/flush handling, while runtime_identity.py independently observes distribution metadata. Comparing two live version observations conflates delivery with external observation stability.

Candidate minimal proof: retain representative real OS pipe closure at write and final buffered flush, exit 141 and quiet stderr; retain ordinary successful byte delivery with a fixed known nonempty output (e.g. root --version, which does not resolve distribution metadata, with expected bytes rather than another environment-dependent observation); retain genuine independent entry-point/topology differences if established, ordinary command error visibility and unrelated I/O error propagation. Determine which existing status/format/entry-point cases supply distinct evidence versus duplicate the common wrapper. Reuse existing serialization/runtime-identity proofs; do not make transport correctness depend on live metadata stability, and do not weaken actual runtime-identity requirements or conceal a separately established metadata defect. No new test harness, general stdout abstraction, production metadata change or blanket retry policy solely for this reduction.

This is a concrete keep/consolidate/delete candidate for the existing requirement-first audit. It may be extracted into an independently scoped small test-only 0.5.8 simplification before the final audit if explicitly scheduled, consistent with TASK-213's priority policy. Do not duplicate the investigation after a reviewed implementation; carry the exact evidence/disposition into the final inventory. TASK-168 remains audit-only/backlog; no change to current scheduling, dependencies, release gate or admitted TASK-234.
