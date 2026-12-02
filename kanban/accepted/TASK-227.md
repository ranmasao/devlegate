---
"type": "devlegate.ticket"
"title": "Teach Devlegate self-hosted workers to retire obsolete test obligations"
---

## Milestone

Devlegate 0.5.8 / TASK-213 — small project-owned worker instruction correction; reopened TASK-227, second implementation cycle.

## Goal

Prevent tests for superseded architecture from perpetuating technical debt in Devlegate itself.

## Context

The first TASK-227 cycle was integrated at 43311b02af6c6ab34eed37c66f2d1a3ccec6ed0c and its durable report improvements remain complete. TASK-206 exposed obsolete inspection test obligations after an approved architecture replacement. The curator explicitly limits this new cycle to Devlegate's self-hosting worker instructions, not the general distributed worker contract. The existing .devlegate/project.md worker section includes .devlegate/worker.md.

## Required behavior

Add a short, provider-neutral instruction to .devlegate/worker.md, equivalent to:

> Tests verify current requirements; they are not requirements themselves. When changing a contract or replacing an implementation, inspect affected existing tests: remove obsolete or redundant checks, adapt tests of still-valid invariants, and add only missing coverage. Do not retain or restore obsolete code merely to satisfy old tests, or remove or weaken valid regression checks to make changes pass.

Use current approved requirements and architecture as authority; when uncertain whether a requirement still applies, report the uncertainty rather than silently dropping it. No mandatory test inventory/report template, numerical reduction target, or general test-suite audit. Preserve all prior durable-report and validation instructions. Change only .devlegate/worker.md; do not change shared/default templates, generated tools, generic role protocols, product behavior, or TASK-206 itself.

## Acceptance criteria

A concise instruction is present in Devlegate's project-owned worker context, distinguishes legitimate regression protection from obsolete implementation obligations, and encourages retirement rather than accumulation. General worker instructions for other projects remain unchanged.

## Required regressions

Verify the existing .devlegate/project.md inclusion and actual worker prompt composition path; run the existing focused project-instruction composition test (adapt no tests merely to freeze the new wording), ./dev lint and git diff --check. Report exact commands and results. No new test for prose alone, broad local suite, runtime change or migration. Exact-checkpoint hosted CI remains required through normal review.

## Operational end state

One project-owned instruction change. Prior TASK-227 execution evidence and integrated behavior remain intact. No automatic self-host installation.
