---
"type": "devlegate.ticket"
"title": "Eliminate actionable static typing debt in first-party Python runtime code"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. G4/G5 are integrated. First obtain reproducible Pyright basic-mode Python 3.12 baseline grouped by module/diagnostic; separate actual defects and current owner/type coupling from annotation debt, propose bounded cohorts if large. TASK-275 may proceed before zero errors; Pyright is one optional Python backend, not universal language model. No blanket suppressions, no duplicate runtime validation or mandatory runtime dependencies; remainder and strict final acceptance stay here.

## Milestone

Development quality and efficient semantic code navigation. Backlog only; schedule explicitly after the principal immutable-publication and cycle-workspace/reconciliation architecture replacements (G4/G5) are integrated. Rebaseline on the actual product at admission. This is separate from the architectural-debt epic; no automatic activation or release freeze.

## Goal

Make first-party production Python code statically type-correct under a reproducible Pyright basic-mode check targeting Python 3.12, without changing runtime behavior, weakening validation, or adding runtime dependencies. Reduce obsolete and misleading diagnostics returned to development agents by Python LSP.

## Context

Pyright through OpenCode has reported numerous diagnostics in the large runtime module, including object-valued coordinator state passed to typed parameters, attribute access on object values, and mismatched optional arguments. These are observations on an earlier evolving snapshot, not an inventory of defects at admission. Some reflect weak static representation of already enforced runtime invariants; some may identify actual defects. Do not equate every diagnostic with a runtime bug. The accepted information model, owner/CAS and effect boundaries remain authoritative. Do not repair obsolete code that the architecture replacements remove.

## Required behavior

- Establish a reproducible baseline using a recorded Pyright version, Python 3.12 target and basic type-checking mode, including all first-party production Python modules under src/devlegate and excluding vendored implementations. Record counts by diagnostic category and module. Use a minimal tracked development-only configuration for this scope and document the exact repeatable command. Pyright may be installed as a development tool; it must not become an installed runtime dependency. No new mandatory hosted CI gate in this ticket.
- Resolve diagnostics through truthful annotations, accurate return/parameter contracts, appropriate existing domain types, and explicit narrowing at real dynamic boundaries. Preserve the existing validated state representation, SQLite authority, serialization, IPC contracts, Git/OS effects, exception handling, worker/report/review/delivery behavior and public interfaces. Reuse existing checks where they establish the necessary fact. A narrowly justified cast is acceptable only at an already-proven boundary that Pyright cannot express; document the proof locally. Do not introduce redundant runtime validation or new persistent data solely to satisfy the checker.
- Do not silence errors with blanket Any, casts, ignores, broad rule disabling, relaxed type-checking settings, or exclusion of first-party runtime modules. Do not replace meaningful types with weaker ones solely to obtain a green result. No speculative state model, generic type framework, broad module decomposition or unrelated style cleanup. Preserve the current stdlib-only runtime and pre-client no-migration policy.
- If a diagnostic reveals a genuine behavioral defect requiring a material contract change, identify and report it separately for curator disposition rather than silently redesigning that behavior. If the integrated baseline makes the scope too large or reveals architectural prerequisites, report concrete evidence and a bounded module/diagnostic grouping for subsequent decisions. Partial implementation is not completion.
- Keep existing behavioral tests meaningful. Adjust annotations in touched test helpers only where needed; project-wide test typing and strict-mode adoption are not part of this assignment.

## Acceptance criteria

- The documented Pyright command on the final editable first-party production tree reports zero errors under the agreed scope and basic-mode rules, with a reproducible baseline-to-final diagnostic inventory. Remaining warnings/information, if any, are reported and explained; exclusions are restricted to vendor/nonproduction scope.
- Type fixes reflect existing actual invariants and interfaces; no manufactured green result through suppression, new duplicate authority, migration, broad behavior change or runtime dependency.
- Focused behavioral regressions of changed paths, existing lint and complete cumulative whitespace/conflict check pass. Existing hosted exact-checkpoint suite/coverage/lint acceptance remains independent and unchanged.
- Development documentation records setup, version and command. No production config or LSP provider dependency is introduced.

## Required regressions

- For representative object/optional-value narrowing, verify valid admitted state reaches the same operation and malformed or absent values retain their previously required refusal/handling. Use existing relevant runtime/store tests when they already establish this.
- For any changed owner, publication, delivery, reset, transfer or recovery signature/boundary, run the focused applicable existing behavioral tests, including failure/restart cases where that boundary changes.
- For any changed decoding or IPC-facing type contract, verify existing valid and invalid payload handling and result shape remain unchanged.
- Run the final whole-assignment affected focused selection, reproducible static check, lint and complete cumulative change check. Report actual results, limits and any newly discovered functional defects rather than treating static success as independent behavioral validation.
