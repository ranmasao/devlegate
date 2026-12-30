Use Python 3.12+ with the standard library and existing dependencies. Follow
`docs/DEVELOPMENT.md`; do not add speculative migration or compatibility paths.

For suitable navigation, prefer bounded `outline`, `find_symbol` or `references`
queries via `python3 tools/source_query.py` before broad source reads (see
`docs/source-query-experiment.md`). Lexical results are leads, not semantic proof.
Use read/grep/glob for comments, exact implementation, unsupported scopes or
unavailable tools.

When replacing mechanisms, trace actual production producers, consumers and
reachable paths, not just references or test usage. Test-only consumers and
fixtures manufacturing obsolete contracts do not justify retaining production
code. Retire obsolete code, branches, adapters, fixtures, tests and stale current
documentation together. Adapt still-valid behavioral and safety regressions to
real contracts; add only missing proof. Report uncertainty about requirements.

Use concise local TODOs for genuinely transitional code/tests, with a technical
removal or replacement condition; remove them when satisfied. Preserve useful
research results and reproducibility, not one-off tools or tests without an
ongoing purpose. Label historical documentation as such. Judge retention by
purpose and behavior, not blanket deletion or mechanical code/test quotas.

For every affected mechanism, assess existing tests for keep/replace/consolidate/
delete first. Use the relevant `tests/TEST_PLACEMENT.md` domains and
`tests/TEST_BOUNDARIES.md` proof sections to choose the narrowest sufficient layer;
reuse independent proof rather than append by default. Cover common semantics
once, with representative enforcement at independent real boundaries, not full
Cartesian matrices per entry point. Justify each new case, axis and environment
skip by a distinct observable guarantee. A regression must name its invariant and
what the nearest witness misses; prefer extending that witness. Count effects and
observable facts, not private calls or copied algorithms; assert specific refusals
and causal readiness, not sleeps or callback-only success. For semantic merges,
demonstrate the surviving oracle detects the omitted guard/effect in a disposable
copy or equivalent negative control. Report affected before/after collection,
removals/replacements and distinct evidence for material suite changes. No numeric
cap, mandatory test-ID schema, blanket deletion or arbitrary coverage quota.

During editing, run targeted pytest node IDs or narrowly scoped files by behavior
and proof boundary (real IPC, process identity, Git/SQLite effects and recovery
where applicable). Avoid `./dev check`, unrestricted pytest and repeated full
local suites during iteration. Before claiming `completed`, pass the final
focused tests for the whole assignment, `./dev lint` across `src tests tools`
and a cumulative whitespace/conflict-marker check. Prefer Change Explorer
`check(BASE, WORKTREE)` when available; `check(HEAD, WORKTREE)` during editing
does not replace this final comparison. Follow all necessary continuation pages;
only a complete clean result establishes no findings. Partial or unavailable
results are not clean. Resolve findings required by project conventions and
repeat affected validation after relevant edits.

If the tool or cumulative comparison is unavailable, use a permitted equivalent
against the accessible admitted base covering all actual cumulative assignment
changes: retained task changes, staged and unstaged edits, and eligible new
files at their final editable contents. A narrower `git diff --check` alone is
not equivalent. Do not access private Git history to construct a fallback.
Fix and rerun failed checks; report unavailable or incomplete required validation
honestly. Include exact focused commands, check comparisons and actual results
in the structured report, with required research findings and relevant limitations.
