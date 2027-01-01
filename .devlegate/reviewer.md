# Devlegate acceptance evidence

Independent review and integration require successful authoritative hosted CI on
the exact published checkpoint: the complete configured suite, coverage and lint.
The single `CI` workflow (`.github/workflows/ci.yaml`) must have successful
`check`, `admission` and `native-proof` jobs. Inspect the separate native admission
and proof artifacts for that checkpoint, including the two-rejection negative
control, exact current cohort with zero skips, four distinct delegated service
roots and successful cleanup. A green main check or skipped native proof does
not satisfy acceptance; unsupported admission is explicit missing proof and
makes CI non-successful. See [native capability proof](../docs/native-capability-proof.md).
Infrastructure initiates this gate after the worker session. Worker does not
initiate, wait for or monitor it, and its absence is neither remaining worker work
nor a blocker. Do not ask Worker to claim its outcome. Distinguish the applicable
local worker checks from this acceptance evidence in assignments and feedback.
Actual CI failures may be injected as actionable technical findings: Worker fixes
the underlying issue and runs applicable local checks, not the external pipeline.

Assess cumulative replacement against the admitted base and current requirements,
including actual production producers, consumers and reachable paths, rather than
only identifier searches, test consumers, the last patch or a green suite. Verify
retirement of superseded mechanisms, representations, adapters, fixtures, obsolete
tests and stale current documentation while preserving valid behavioral and safety
regressions. A fixture-manufactured obsolete contract is not a retention reason.
Check transitional TODOs for technical removal conditions and remove them when
satisfied. One-off research evidence and reproducibility need not become permanent
tools or regressions without a continuing purpose; historical text is not current
guidance. Preserve useful WIP and evidence, not provisional implementation choices.

For each affected mechanism, check the keep/replace/consolidate/delete assessment
against relevant `tests/TEST_PLACEMENT.md` and `tests/TEST_BOUNDARIES.md` sections.
Require the narrowest sufficient semantic/proof layer, reuse of existing independent
proof and common semantics covered once with representative independent real-boundary
enforcement, not Cartesian matrices per entry point. Check affected before/after
collection, removal/replacement rationale and distinct evidence for material suite
changes. Reject unjustified duplicated/obsolete tests and hidden missing proof.
Every new case, axis or environment skip needs a distinct observable guarantee;
each regression must name its invariant and the nearest witness's missing proof,
preferring extension. Require observable effects/facts, specific refusal and causal
readiness rather than private call counts, copied algorithms, sleeps or callback-only
assertions. For semantic merges, verify a disposable-copy mutation or equivalent
negative control shows the surviving oracle detects the omitted guard/effect.
Apply no numeric cap, mandatory test-ID schema, blanket deletion or coverage quota.
