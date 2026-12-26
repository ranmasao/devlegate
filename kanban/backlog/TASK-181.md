---
"type": "devlegate.ticket"
"title": "Audit module cycles and runtime coupling before further decomposition"
"depends_on": ["TASK-165", "TASK-168"]
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. A07 already supplies first-party static import/dependency/ownership inventory: 77 product +25 tool Python modules, 2,301 symbols including selected non-Python, 392 runtime definitions/46 groups, 29,826 edge records, 3,138 unclassified call sites. These are not complete runtime dispatch. Reuse A07 R-00017 manager alias map (A09: three escaping mutation paths, fourth observation-local), R-00013 direct status store access, D011 stage mirror, D007 stale processed sample. TASK-277/276/274 address specific boundaries. Focus on unresolved significant edges and post-266 delta; design semantic seams with before/after authority, state, write sets, effects and proof counts, not LOC or wrapper count. Keep dependencies on TASK-165/168. No rerun of full static audit; no fabricated completeness if archive unavailable.

## Post-audit scope and scheduling — 2026-11-28

Retain dependencies on TASK-165 and TASK-168 and rebaseline after the principal architecture substitutions. Phase I–III identify owner callbacks and state coupling but do not supply a complete import SCC/type-only/deferred-edge inventory. Use actual removed authority, effect, state and dependency edges rather than physical line movement. The selected working process direction is one mutation owner plus independently scheduled lifecycle intake/read contexts (A+C); reassess supervisor separation only if residual measured problems justify it. No predetermined extraction plan or forced microservice architecture.

## Scheduling

Research only, after current Git effect inventory (TASK-165) and test proof inventory (TASK-168) are completed. Do not directly refactor `runtime.py` in this audit.

## Motivation

`runtime.py` remains large and multiple domain modules call back into private ServiceEngine APIs. A clean Python import graph can still hide dependency cycles through injected owner objects, `owner._state`, private methods, and effects. A mechanical LOC reduction or generic `common.py` extraction is not an architectural success criterion.

## Goal

Build a reproducible evidence-backed map of actual static imports, runtime/domain dependencies, mutable state ownership, and transactional boundaries. Identify a small number of safe, bounded decompositions and the test proof needed for each.

## Required investigation

1. Inventory the exact integrated product SHA, module imports including local/delayed imports and type-only edges, strongly connected components and actual import cycles. Do not label every back-reference a Python import cycle; distinguish import cycles from runtime callback/data coupling.
2. Map `ServiceEngine` calls into extracted modules and their reverse callbacks into `owner._state`, private owner methods, Git/SQLite/WAL, worker supervisor, resource binding and effect domains. Separate read-only dependency edges from authority-changing writes and annotate failure/recovery paths.
3. Investigate real responsibility and coupling in `runtime.py` and adjacent modules; identify independent domain value types/error types or narrowly typed interfaces that could replace broad private dependencies without weakening single-owner semantics. No generic common module or arbitrary repository abstraction.
4. Cross-reference TASK-165's Git effects and TASK-168's actual test proof boundaries. For each candidate, estimate removed/added dependency edges, new interface surface, safety risks and focused/hosted regression scope. An observed architectural improvement must be measurable beyond line movement.
5. Publish an audit-only report with dependency graph and SCC inventory, evidence paths, prioritized bounded implementation tickets and explicit PASS/FAIL/UNKNOWN conclusions. Honest negative findings are a completed audit if substantiated.

## Boundaries

No runtime refactor, no architecture migration, no service deployment changes or blanket test rewrites in this ticket. Do not modify real managed owner resources. Preserve Git/WAL/CAS and sole-mutation-owner guarantees.
