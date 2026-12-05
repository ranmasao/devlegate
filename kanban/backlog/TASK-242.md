---
"type": "devlegate.ticket"
"title": "Refine agent instructions, worker continuation and provisional implementation"
"depends_on": ["TASK-190"]
---

## Milestone

Agent instruction correction based on self-hosting experience. Backlog until explicitly scheduled. Independent of telemetry collection and external Devlegate Lab experiments.

## Goal

Remove ambiguity and redundant wording that can encourage premature voluntary completion or preservation of obsolete implementation. Make worker-visible instructions self-contained and independent of private orchestration identities, without changing the execution/reporting protocol.

## Context

Existing prompt composition separates universal contract, engineering principles, project instructions, available tool guidance, assignment and review. Tests verify current requirements, not vice versa. Recent self-hosted architectural replacement attempts showed repeated incomplete claims, discarded transitional integration WIP and stop descriptions that merely restate unfinished work. These are observed symptoms, not proof that prompt wording caused them or that a specific model is responsible. Worker-visible assignments and reviews have also included private ticket/execution identities and Git SHAs, despite the worker having only a bounded session and no authority over the infrastructure owning those identities. Curator selects ordinary local TODO comments with technical removal conditions. Broader prompt/model effectiveness research belongs to external Devlegate Lab; telemetry collection is separate.

## Required behavior

- Consolidate existing stopping/continuation instructions. Continue implementation and applicable validation while safe productive progress is possible. An intermediate milestone, passing focused check, remaining work or transitional duplication alone is not a reason to stop. Use incomplete when a genuine current-execution constraint requires stopping; report the actual reason and actionable remaining work without inventing limits. Retain the distinct blocked outcome for external decisions/actions and completed for verified whole-assignment completion. Do not coerce false completion or prohibit honest incomplete claims.
- Distinguish final acceptance conditions from safe intermediate WIP. Preserve useful progress and authoritative evidence, not the shape or existence of provisional code. Later executions may simplify, revise or delete earlier implementation and tests when the approved requirements are better served. Avoid redundant adaptations or self-confirmation of obsolete implementation. Temporary coexistence is not permission for unsafe effects, conflicting authority or final permanent duplication.
- In Devlegate's project-owned worker instructions, encourage concise local TODO comments for genuinely transitional code/tests, with an explicit technical removal/replacement condition, not a ticket ID, execution ID, Git SHA or other private orchestration coordinate. Remove obsolete mechanisms, tests and comments when the condition is satisfied. No mandatory syntax, registry, scanner, CI TODO gate or new protocol. Preserve still-valid behavioral regressions and report genuine requirement uncertainty.
- Architect instructions must require self-contained worker-facing assignments: describe necessary behavior, accessible source paths, relevant prior decisions and technical dependencies directly. Do not rely on private ticket identifiers, execution IDs, branch/ref names, Git SHAs, report locations or other inaccessible orchestration coordinates. Keep canonical ticket identity and dependency metadata in the control plane; this does not remove them from workflow records. Apply the same principle to Reviewer instructions: actionable implementation feedback must stand alone, with private review attribution and verification evidence kept at the existing infrastructure/provenance boundary. Do not instruct the worker to retrieve private artifacts.
- Worker instructions must avoid introducing such external identities into source, tests, documentation, TODO comments or worker-authored guidance. Use semantic references to accessible code and explicit technical conditions, and existing logical revision coordinates (BASE, HEAD, HEAD-N, WORKTREE) where comparison is needed. This is not a blanket prohibition on identifiers intrinsic to the actual subject of the assignment, such as Git hash fixtures or a necessary public upstream revision. Do not add a sanitizer, identifier blacklist, regex-based redaction, new report format or control-plane mechanism; use authoring guidance and the existing composition/provenance boundaries.
- Remove unnecessary private source paths, review digests and orchestration identity decorations from renderer-generated worker-visible text, including review provenance headers; retain full exact attribution, digests and delivered prompt evidence in the existing private artifact. Preserve the actual substantive assignment and feedback; no automatic rewriting of arbitrary task/review content. Keep role guidance and generated role skills consistent via their existing source/generation mechanism.
- Review core_contract, engineering, FRESH/RESUME/REWORK templates, Architect and Reviewer instruction sources and Devlegate project instructions together; consolidate redundant guidance rather than append repetitive warnings. Keep universal protocol/engineering separate from project-specific commands and practices. Preserve exactly-once semantic claim, field meanings, authority boundaries, optional tool guidance, assignment/review content and exact delivered-prompt provenance. Retain existing project validation gates.
- No changes to report schema or validation, scheduler, retries, automatic continuation, model selection, telemetry collection or provider integration. No prompt experimentation framework, statistical model comparison or historical prompt audit in Devlegate. Do not claim wording changes establish behavioral efficacy. Telemetry remains a separate observational input for external Lab.

## Acceptance criteria

- Actual rendered FRESH/RESUME/REWORK prompts express clear nonredundant continuation, truthful stopping and provisional-WIP semantics without changing authority or reporting contract.
- Architect and Reviewer guidance requires self-contained worker-facing task and feedback text; worker guidance requires condition-based TODOs and avoids private orchestration coordinates in implementation artifacts. Renderer-generated private identity decorations are absent from actual worker-visible prompts while exact private provenance remains intact. No loss of legitimate subject-matter identifiers or canonical control metadata.
- Devlegate-specific TODO/test guidance remains project-owned; unrelated projects do not inherit it. Preserve existing project requirements, deterministic rendering, exact prompt artifact and delivery provenance.
- Compare representative before/after rendered prompts using identical assignment/review and capabilities to demonstrate semantic preservation and removal of redundant instructions. This is a deterministic composition check, not an LLM efficacy experiment.
- Focused tests, lint, diff check and exact-checkpoint hosted CI pass. No speculative framework or new runtime mechanism.

## Required regressions

- Render FRESH/RESUME/REWORK including optional guidance and stall continuation. Verify actual prompt composition, authority and claim semantics, unchanged assignment/review attribution, and no contradictory or redundant stopping instructions.
- Render Devlegate and an unrelated project with distinct or absent worker instructions; verify local TODO/validation guidance does not leak and admitted-source binding and delivery artifact remain intact.
- Render a representative REWORK with private review path, digest and revision attribution in the existing inputs: verify those renderer-generated decorations are not delivered to the worker, substantive feedback is unchanged, and private provenance still proves the exact source and delivered prompt. Verify role instruction sources and generated skills consistently specify self-contained task/feedback and condition-based TODO guidance. Preserve legitimate technical hash examples and logical revision coordinates; do not filter arbitrary content.
- Retain applicable report, prompt rendering, source binding and delivery/provenance checks; adapt obsolete literal wording expectations rather than preserve unnecessary text. Do not add stochastic provider calls or model-output assertions to functional CI.
