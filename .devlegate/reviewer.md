# Devlegate acceptance evidence

Independent review and integration require successful authoritative hosted CI on
the exact published checkpoint: the complete configured suite, coverage and lint.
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
