---
"type": "devlegate.ticket"
"title": "Synchronize Devlegate documentation and SPQR principles at 0.5.8 release freeze"
---

## Milestone

Devlegate 0.5.8 — final documentation synchronization and editorial pass at release freeze. Backlog until the curator explicitly freezes the release scope and schedules this assignment. Independent of completion of the cross-release TASK-213 epic; do not make that epic a release prerequisite.

## Goal

Align public, technical, operational and project-role documentation with the actual integrated 0.5.8 release candidate, and restore the original organized-development-team purpose and SPQR design commitments as a durable architectural decision criterion.

## Context

TASK-215 delivered an intermediate CHANGELOG snapshot through L2, not the final release documentation. Subsequent integrated work and pending architectural decisions must be distinguished. The current planning inputs include docs/architecture/post-audit-program-2026-11-30.md and docs/architecture/g0-curator-decisions-2026-12-01.md on control; they are forward design records, not evidence that proposed behavior shipped. At scoping time the observed product release/0.5.8 head was 81b8e4d51026761374d59380c13bfa39feb5ca5c. Rebaseline on the actual frozen release candidate before editing.

Devlegate was conceived to give an individual developer or visionary the organizational capabilities of a disciplined software development team. Deterministic organization and delegation, not deterministic LLM output or maximal protection of the surrounding computing environment, is its purpose. Preserve the existing SPQR insignia and expansion: State, Provenance, Quality, Recovery. Do not invent a competing methodology or rebrand SPQR.

## Required behavior

- Inventory and reconcile the actively maintained README, architecture, setup, operations, development, inspection, worker tools/protocols, distribution/release docs, roadmap, CHANGELOG and project context/templates/skills where affected. Correct stale commands, examples, branch names, lifecycle, policy, trust boundaries, supported features, limitations and cross-references against actual integrated implementation and tests. Preserve historical evidence and previous release changelog entries. Future work remains explicitly future, not shipped behavior. Do not alter unrelated documents solely to increase coverage of the editorial pass.
- In README preserve the existing SPQR insignia and four-word expansion. Express the product category and purpose succinctly. Suggested wording, editorially adaptable without changing meaning: "Devlegate is a deterministic SDLC orchestrator for non-deterministic agents, designed to give individuals the organizational capabilities of a disciplined software development team." Explain that the goal is not to make agents deterministic, but to make the organization of their work deterministic. Distinguish delegation of implementation from delegation of engineering responsibility through actual workflow, not a marketing attack on vibe coding. Do not claim a new standardized industry term.
- In ARCHITECTURE.md state the normative boundary: model the practices of a competent, organized development team; add guarantees beyond that baseline only when justified by safe unattended automation or an explicit project requirement. State means explicit, durable workflow state, not universal cross-system transactional consistency; Provenance means attribution and exact relevant evidence, not proof of perpetual physical filesystem continuity; Quality means project checks and independent review, not guaranteed defect-free software; Recovery means safe continuation, correction or escalation, not arbitrary automatic repair. Preserve necessary authorization, containment, WIP and exact review/integration requirements. Distinguish actual current guarantees from selected but unimplemented architectural directions and future trust/isolation work. This principle does not silently waive existing implemented safety requirements.
- Make the principle durable in Devlegate's own Architect and Reviewer project context. Prefer the already mandatory common architecture document and concise cross-reference in project-specific context where needed; do not duplicate lengthy normative text or impose Devlegate-specific engineering policy on all managed projects through generic skills. Respect generated-file provenance: modify authoritative templates/configuration only if actually needed and regenerate through supported mechanisms. Do not introduce new runtime behavior.
- For architecture proposals and reviews, explicitly compare the ordinary competent-team workflow, additional requirements introduced by automation, concrete failure classes justifying extra machinery, and whether safe refusal/escalation is a sufficient alternative. Proportionate proof and recovery, not a promise of zero risk. Align with TASK-213/TASK-165 without changing their scope or dependencies.
- Complete the 0.5.8 changelog with concise release-level final outcomes, including integrated work since TASK-215, excluding pending or superseded intermediate mechanisms. Retain the Unreleased/date/version convention until the curator's separate release finalization. No release tag, version bump, packaging changes, publication or product code changes. If a mismatch cannot be corrected truthfully by documentation alone, record it for curator disposition rather than implement a fix under this assignment.

## Acceptance criteria

A coherent final documentation set accurately describes the frozen integrated release, its actual limitations, role boundaries and supported workflows. README retains SPQR identity and states the organized-team purpose; architecture and mandatory project context preserve it as a decision principle for future Architect/Reviewer sessions. No unimplemented G0 behavior is presented as shipped, no stale generated skill changes, no change to earlier changelog history, no new runtime mechanism or implicit release publication. The worker supplies an inventory of documents inspected, changed and deliberately unchanged, with source references supporting important changed claims. The independent reviewer verifies the exact candidate and any remaining documentation limitations.

## Required regressions

1. At the pinned freeze baseline, cross-check material CLI examples, configuration fields, lifecycle and Git/ref behavior against actual source, help and relevant tests; use disposable/read-only verification where practical. Distinguish verified facts from unavailable observations.
2. Check documentation links, supported release/version references, generated/template consistency and the project context required for Architect and Reviewer. Verify the SPQR insignia and expansion are retained and no contradictory product purpose or guarantee is introduced.
3. Review the diff for documentation-only scope and exact preservation of previous release entries and immutable control evidence; git diff --check and applicable focused validation/Ruff. Normal independent exact-checkpoint hosted CI before acceptance unless separately authorized by curator. No new tests solely for editorial prose.

## Operational end state

Documentation-only integrated change through ordinary Devlegate review and integration. Keep in backlog until explicit release freeze, then rebaseline to the actual release scope and schedule. Curator separately owns final release date/version/tag/publication; no automatic release or epic completion.
