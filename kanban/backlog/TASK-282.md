---
"type": "devlegate.ticket"
"title": "Prefer bounded Code Explorer navigation in worker instructions"
"depends_on": ["TASK-275"]
---

## Milestone
0.5.8 development tooling and worker contract adoption.

## Goal
Make the existing optional source query CLI discoverable and preferred for suitable code navigation without adding prompt overhead or restricting ordinary tools.

## Context
Two exported real TASK-281 OpenCode sessions used 140 read and 76 grep calls, no source query calls. Their injected worker contracts explicitly describe Change Explorer but omit the optional source navigation CLI. `docs/source-query-experiment.md` and `tools/source_query.py` already define the actual interface, lexical limits and fallback.

## Required behavior
Add a short (roughly 3–5 lines) project worker instruction in `.devlegate/worker.md` that names the CLI and/or documentation, prefers bounded outline/symbol/reference queries before broad source reads where appropriate, treats lexical results as leads not semantic proof, and retains read/grep/glob for comments, exact implementation, unsupported scopes or unavailable tools. Ensure the actual constructed worker prompt includes the instruction; do not duplicate it in the generic supervisor or make it global mandatory policy. No runtime exposure, cache, index, language backend, tool registration, token measurement laboratory or mandatory invocation changes.

## Acceptance criteria
New worker prompts provide compact actionable navigation guidance with the real command location; existing Change Explorer and read/grep behavior remain intact. No unsupported claim of semantic completeness or proven token savings.

## Required regressions
Inspect actual constructed prompt with the current project instructions; existing prompt and source-query focused checks as applicable, lint and cumulative change check. No real inference experiment or unrelated rewrites.
