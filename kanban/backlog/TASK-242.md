---
"type": "devlegate.ticket"
"title": "Refine worker continuation and provisional implementation instructions"
"depends_on": ["TASK-190"]
---

## Milestone

Worker instruction correction based on self-hosting experience. Backlog until explicitly scheduled. Independent of TASK-214 telemetry and Devlegate Lab experiments.

## Goal

Remove ambiguity and redundant wording in the existing worker prompts that can encourage premature voluntary completion or preservation of obsolete implementation, without changing the execution/reporting protocol.

## Context

TASK-190 established deterministic composition of universal contract, engineering principles, project instructions, available tool guidance, assignment and review. TASK-227 clarified that tests verify current requirements, not vice versa. TASK-241 executions e1be6d0ee8c14bb4a59d01cbd081a530, 60fb3f88806844358a0ca39976436d8b and subsequent attempts demonstrate repeated incomplete claims, discarded transitional integration WIP and stop descriptions that merely restate unfinished work. These are observed symptoms, not proof that prompt wording caused them or that a specific model is responsible. Curator selects ordinary local TODO comments as a means of communicating provisional implementation and removal conditions. Broader prompt/model effectiveness research belongs to external Devlegate Lab; TASK-214 supplies observational telemetry only.

## Required behavior

- Consolidate existing stopping/continuation instructions. Continue implementation and applicable validation while safe productive progress is possible. An intermediate milestone, passing focused check, remaining work or transitional duplication alone is not a reason to stop. Use incomplete when a genuine current-execution constraint requires stopping; report the actual reason and actionable remaining work without inventing limits. Retain the distinct blocked outcome for external decisions/actions and completed for verified whole-assignment completion. Do not coerce false completion or prohibit honest incomplete claims.
- Distinguish final acceptance conditions from safe intermediate WIP. Preserve useful progress and authoritative evidence, not the shape or existence of provisional code. Later executions may simplify, revise or delete earlier implementation and tests when the approved requirements are better served. Avoid redundant adaptations or self-confirmation of obsolete implementation. Temporary coexistence is not permission for unsafe effects, conflicting authority or final permanent duplication.
- In Devlegate's project-owned worker instructions, encourage concise local TODO comments for genuinely transitional code/tests, referring to the responsible ticket when known or an explicit removal/replacement condition. Remove obsolete mechanisms, tests and comments when the condition is satisfied. No mandatory syntax, registry, scanner, CI TODO gate or new protocol. Preserve still-valid behavioral regressions and report genuine requirement uncertainty.
- Review core_contract, engineering, FRESH/RESUME/REWORK templates and Devlegate project instructions together; consolidate redundant guidance rather than append repetitive warnings. Keep universal protocol/engineering separate from project-specific commands and practices. Preserve exactly-once semantic claim, field meanings, authority boundaries, optional tool guidance, assignment/review content and exact delivered-prompt provenance. Retain existing project validation gates.
- No changes to report schema or validation, scheduler, retries, automatic continuation, model selection, telemetry collection or provider integration. No prompt experimentation framework, statistical model comparison or historical prompt audit in Devlegate. Do not claim wording changes establish behavioral efficacy. TASK-214 remains the separate telemetry producer for external Lab.

## Acceptance criteria

- Actual rendered FRESH/RESUME/REWORK prompts express clear nonredundant continuation, truthful stopping and provisional-WIP semantics without changing authority or reporting contract.
- Devlegate-specific TODO/test guidance remains project-owned; unrelated projects do not inherit it. Preserve existing project requirements, deterministic rendering, exact prompt artifact and delivery provenance.
- Compare representative before/after rendered prompts using identical assignment/review and capabilities to demonstrate semantic preservation and removal of redundant instructions. This is a deterministic composition check, not an LLM efficacy experiment.
- Focused tests, lint, diff check and exact-checkpoint hosted CI pass. No speculative framework or new runtime mechanism.

## Required regressions

- Render FRESH/RESUME/REWORK including optional guidance and stall continuation. Verify actual prompt composition, authority and claim semantics, unchanged assignment/review attribution, and no contradictory or redundant stopping instructions.
- Render Devlegate and an unrelated project with distinct or absent worker instructions; verify local TODO/validation guidance does not leak and admitted-source binding and delivery artifact remain intact.
- Retain applicable report, prompt rendering, source binding and delivery/provenance checks; adapt obsolete literal wording expectations rather than preserve unnecessary text. Do not add stochastic provider calls or model-output assertions to functional CI.
