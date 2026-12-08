Use Python 3.12+ with the standard library and existing dependencies. Follow
`docs/DEVELOPMENT.md`; do not add speculative migration or compatibility paths.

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

During editing, run targeted pytest node IDs or narrowly scoped files by behavior
and proof boundary (real IPC, process identity, Git/SQLite effects and recovery
where applicable). Avoid `./dev check`, unrestricted pytest and repeated full
local suites during iteration. Before claiming `completed`, pass the final
focused tests for the whole assignment, `./dev lint` across `src tests tools`
and `git diff --check`. Fix and rerun failed checks; report unavailable checks
honestly. Include exact focused commands and actual results in the structured
report, with required research findings and relevant limitations.
