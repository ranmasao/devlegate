---
"type": "devlegate.ticket"
"title": "Make the durable worker report contract unambiguous in prompts and tool descriptions"
---

## Milestone

Devlegate 0.5.8 — independent, small protocol-instruction correctness fix; not a new reporting subsystem or a G0 implementation slice.

## Goal

Ensure workers in any managed project understand that the structured devlegate_report result, particularly its report field, must carry the complete substantive deliverable required for independent review. An ordinary conversational final response or unpublished transcript is not a substitute. Keep the existing semantic claim and publication protocol.

## Context

TASK-223 execution d39e76a4b65d447abda748a78c94686c published a 1257-byte summary referring to a separate execution response instead of the required source inventory. TASK-225 execution 43195e40e8b146bfa1be40e2e159ae96 published a 133-byte placeholder referring to a final report. Both required a repeat execution despite completed claims. Model-specific behavior is suspected but the published execution records do not establish provider/model identity; fix the shared instructions, not a particular model.

At admitted reference e8c10273e20a6b709d9b789d2b9b60b9df04feb7, src/devlegate/default_templates/prompts/core_contract.txt calls report "optional detail"; src/devlegate/worker_prompt.py renders that contract into every normal worker prompt, and src/devlegate/worker_supervisor.py materializes devlegate_report.ts with detailed summary guidance but little report guidance. The self-host project uses .devlegate/project.md to include .devlegate/worker.md. Recheck actual admitted source and the actual template/materialization paths before editing.

## Required behavior

- Clarify the common packaged worker contract, the actual materialized devlegate_report tool description (including argument guidance where supported), and Devlegate's own tracked worker instructions. Keep them consistent: summary is concise; remaining and questions retain their distinct meanings; report carries the substantive durable report required by the assignment, including research findings, reproducible evidence, commands and actual validation results, limitations/unknowns and other required deliverables not otherwise published through the authorized protocol. A reference to ordinary final output, an unpublished transcript or a promised later report does not deliver those results. Before submitting the single claim, ensure its structured content is complete enough for the independent reviewer to assess the assignment.
- Apply the common instruction to every normal worker directive and project, including newly initialized and already configured projects through the existing packaged prompt/template path. Inspect the actual project bootstrap/materialization flow and update the applicable base template(s), not just the current self-host prompt. Do not copy generic protocol into every generated project-specific document unnecessarily or overwrite existing project configuration. Ensure any other existing materialized worker-report instruction in the same tool path does not contradict the clarified contract; preserve special evidence-worker rules.
- Preserve the existing exactly-once claim, optional report field in the schema/parser, outcomes and separate summary/remaining/questions semantics. A simple assignment that needs no additional details may omit report; a required report-only deliverable may not be omitted or replaced by a pointer to conversational output. Do not require repeating product files, inventing evidence, padding reports, leaking secrets, or reading private control data. Keep instructions concise and provider-neutral.
- No new storage, alternate report channel, automatic transcript extraction, length heuristic, model-specific workaround, telemetry, runtime migration or modified historical evidence. Do not expand scope into TASK-214 or unrelated development-tooling defects.

## Acceptance criteria

The shared rendered prompt and the actual generated tool communicate the same explicit durable-report obligation; Devlegate's project-owned worker instructions reinforce it. Required research deliverables and check evidence belong in the structured report itself, not only in the final conversational response. Existing valid minimal implementation claims remain supported, and the transport/publication schema and role authority are unchanged. Existing and newly initialized projects receive the clarified common contract through normal operation.

## Required regressions

1. Focused prompt tests for all existing normal directives, shared packaged template and project instruction composition; remove/update the assertion of the old ambiguous wording. Check semantic instructions without broad brittle prose snapshots.
2. Focused tool-materialization/protocol test confirms the actual devlegate_report description gives durable-report guidance while preserving the existing argument schema and exactly-once semantics.
3. Existing report parsing/publication or relevant protocol regressions preserve optional report support, distinct summary/remaining/questions and substantive report text without truncation introduced by this change. Reuse existing fixtures and avoid new provider/model calls as test requirements.
4. Report exact focused test commands/results, ./dev lint and git diff --check; exact-checkpoint hosted CI remains required. Do not rerun unrelated full local suites. Report remaining model-behavior uncertainty honestly; do not claim wording guarantees compliance by nondeterministic agents.

## Operational end state

Small instruction/template/tool-description and focused test changes through normal independent review. No automatic self-host installation, no production data conversion or changes to prior execution reports.
