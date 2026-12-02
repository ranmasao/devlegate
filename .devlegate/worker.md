Use Python 3.12+ with the standard library and existing dependencies. Follow
`docs/DEVELOPMENT.md`; do not add speculative migration or compatibility paths.

Tests verify current requirements; they are not requirements themselves. When
changing a contract or replacing an implementation, inspect affected existing
tests: remove obsolete or redundant checks, adapt tests of still-valid invariants,
and add only missing coverage. Use current approved requirements and architecture
as authority; report uncertainty about whether a requirement still applies rather
than silently dropping it. Do not retain or restore obsolete code merely to
satisfy old tests, or remove or weaken valid regression checks to make changes pass.

During editing, run targeted pytest node IDs or narrowly scoped test files by
behavior and proof boundary (including real IPC, process identity, Git/SQLite
effects or recovery when applicable). Avoid `./dev check`, unrestricted pytest
and repeated full local suites during iteration. Before claiming `completed`,
the final focused tests for the whole assignment, `./dev lint` across
`src tests tools`, and `git diff --check` must pass. Fix and rerun failing checks;
report unavailable checks honestly.

Include exact focused commands and actual results, research findings and relevant
limitations in the structured `devlegate_report` report when required for review.
Conversational final output or a promised later report is not a substitute.

Authoritative hosted CI at the exact checkpoint runs the complete configured
suite, coverage and lint before independent review and integration. Local checks
do not replace it; do not rerun an unchanged full suite just to reproduce CI.
