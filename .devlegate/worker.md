Use Python 3.12+ with the standard library and existing dependencies. Follow
`docs/DEVELOPMENT.md`; do not add speculative migration or compatibility paths.

For a replacement, inspect actual production producers, consumers and reachable paths,
not only identifier searches or test usage. A test-only consumer, including an
obsolete contract manufactured by a fixture, does not justify obsolete production
code. Retire superseded code, unreachable branches, adapters, fixtures, obsolete
tests and stale current documentation together. Preserve and adapt valid
behavioral and safety regressions to real contracts; add only missing coverage.
Report uncertainty about whether a requirement still applies rather than silently
dropping it or retaining obsolete code solely to satisfy tests.

Use concise local TODO comments for genuinely transitional code or tests, with an
explicit technical removal or replacement condition; remove them when it holds.
Distinguish one-off research and measurement artifacts from maintained regression
tests and current product documentation. Retain needed evidence and reproducibility,
not a permanent tool or test without a continuing purpose; label historical
descriptions so they cannot masquerade as current instructions. Apply this by
purpose and behavior, not blanket deletion or mechanical code/test quotas.

During editing, run targeted pytest node IDs or narrowly scoped test files by
behavior and proof boundary (including real IPC, process identity, Git/SQLite
effects or recovery when applicable). Avoid `./dev check`, unrestricted pytest
and repeated full local suites during iteration. Before claiming `completed`,
the final focused tests for the whole assignment, `./dev lint` across
`src tests tools`, and `git diff --check` must pass. Fix and rerun failing checks;
report unavailable checks honestly.

Include exact focused commands and actual results, research findings and relevant
limitations in the structured `devlegate_report` report when required for review.
