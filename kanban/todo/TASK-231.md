---
"type": "devlegate.ticket"
"title": "G0-E: bound a positive ordinary Git hook refusal predicate"
"depends_on": ["TASK-226", "TASK-220"]
---

## Milestone
TASK-213 / G0-E — narrowly resolve the remaining B3 attribution blocker.

## Goal
Identify a conservative supported positive predicate for ordinary veto-capable project hook refusal or a precise technical limitation; do not repeat broad hook experiments.

## Context
B3 TASK-226 observed direct pre-commit exit 7/commit-msg exit 9 -> Git exit 1, same child_exit code 143 for normal exit 143 and SIGTERM, extra outer Trace2 error on reviewer Git 2.47.3 signal case, missing interpreter code -1, nested session/child ID ambiguity and possible HEAD movement, missing/truncated trace. B4 TASK-220 confirmed in-place normal commit and left general positive classifier UNKNOWN. Project hooks trusted good-faith project code; malicious trace tampering out of scope. Need not classify every hook failure; ambiguous/technical outcomes remain UNKNOWN, no budget spend/refill or overwrite prior known report. Existing post-hook source consistency and latest report boundaries established, no repeat.

## Required behavior
- Inspect actual supported Git Trace2 event semantics/version and concrete discriminating event pattern: exact top-level session/direct child_id, veto-capable hook start/exit and outer completion/error, normal process exit distinction plus actual HEAD/effect observation. Use only a few real disposable cases that discriminate positive predicate from SIGTERM, launch failure and nested/partial/contradictory effects. A deliberately restricted normal nonzero exit range or incomplete-event refusal is acceptable if justified; do not pretend absent event alone proves normal exit or parse arbitrary stderr as authority. Preserve actual post-hook WIP, no assumption veto leaves index/files unchanged. Explicitly identify supported versions/limits and UNKNOWN. Do not demand proof against malicious project hooks or custom wrapper/ptrace/kernel subsystem.
- Give exact decision table/pseudocode for known refusal, technical failure and UNKNOWN, independent settlement and diagnostics binding; positive cases after valid worker claim only. Successful inconsistent commit remains separate, no rerun. Identify minimal owner observation/capture change and relevant existing consumer/test boundary, not new QA implementation.

Research only, actual admitted product. Disposable repositories/SQLite and external bare remotes as applicable, outside assigned product workspace. Trust documented primitives; test Devlegate's use and discriminating assumptions. No production/test/config/managed state/control changes, retained harness, migration, new owner, service or framework. Complete substantive deliverable in structured devlegate_report report field, not conversational output. Provide exact reproducible commands, results, limitations/UNKNOWN and source locations. No repeat of A/B experiments, no full local suite: relevant focused checks, ./dev lint and git diff --check; exact-checkpoint hosted CI. Zero delta valid. No implementation authorization.

## Acceptance criteria
Concrete positive predicate with discriminating evidence and conservative limits, or specific remaining impossibility/technical blocker, not a universal classifier or a repetition of B3. No synthetic veto.

## Required regressions
1. Known direct normal veto versus signal/launch/technical failure, nested or incomplete attribution; actual outer/child events and effect evidence.
2. Explicit UNKNOWN preserves prior report and WIP, no automatic rework on unsettled/inconsistent effect.
3. Exact commands/results, relevant focused checks/lint/diff/exact CI.

## Operational end state
Report only; Architect determines minimal classifier and subsequent QA scope.
