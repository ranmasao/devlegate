---
"type": "devlegate.ticket"
"title": "Optionally reuse an exact OpenCode session for a newly admitted REWORK execution"
"depends_on": ["TASK-285"]
---

## Milestone
OpenCode adapter follow-up; deferred BACKLOG until explicitly scheduled after reliable interruption continuation. Optional policy, not a prerequisite for transient or quota recovery.

## Goal
Allow opt-in continuation of the exact prior conversation when a normal reviewed REWORK starts, avoiding unnecessary reconstruction of implementation and test context. Reuse the same harness continuation seam as interruption recovery, not a second supervisor or recovery engine.

## Context
Interruption recovery retains one Devlegate execution and creates a new native launch attempt. A REWORK follows a distinct authoritative review disposition and creates a new execution under the existing cycle/workspace/transfer policy. Its previous report remains immutable. Session continuity is conversational context only, never evidence of authority or a substitute for the current assignment/review. Session reuse may help preserve recently learned code/test context, but stale prior assumptions can be harmful.

## Required behavior
- Default remains normal fresh-session REWORK; provide one explicit documented opt-in at project/worker policy boundary (exact CLI/config surface to be agreed before implementation). Apply solely to genuine admitted REWORK, not RESET, reopen after DONE, arbitrary ticket selection, unrelated executions, ordinary retry or reassignment.
- At new REWORK admission, resolve exact verified predecessor report, review, execution/generation/session identity and current authorized subject using existing workflow/owner proof. Confirm prior native attempt/process/containment fully retired, conversation and configuration compatible with current workspace and harness/provider/model/tool context. Reuse the exact explicit session argument and prepared scoped tool/config contract from interruption continuation, with freshly generated execution authority, prompt, current review/current change-explorer bounds, Blackboard and report endpoint. No latest-session guessing, old launch grant, reuse of stale tool credentials, replay of prior events as new evidence or new process owner. No change to current reviewed transfer/installation and single-worker admission rules.
- New execution and new report remain distinct even if the OpenCode session ID equals its admitted predecessor's. Record explicit attributable lineage (and fresh-vs-reused selection), respect strict once-per-current-execution report semantics; ignore or refuse historical/replayed report events, distinguish newly issued valid report from old transcript. Reset interruption attempt budget only under new admitted subject, never transfer quota authorization or bypass actual exhausted-allowance policy. Current specification and REWORK feedback supersede obsolete history; preserve report/provenance/telemetry semantics, no retroactive evidence reassignment.
- If predecessor/session unavailable, incompatible, wrong or uncertain, never guess. Preserve ordinary fresh REWORK where existing exact authority permits it, with explicit observable reuse-not-available reason; uncertainty about owner/retirement/workspace must still refuse ordinary dispatch. Do not fail an otherwise eligible rework solely because optional conversational context is missing. No provider fallback, migration or raw conversation retention. Use existing store/adapter owner boundaries; do not introduce a separate scheduler or generic session registry. Decide support of changed base/workspace only based on demonstrated safe exact scope, not assumptions.

## Acceptance criteria
Opt-out is unchanged fresh REWORK; opted-in verified predecessor session is reused through normal new execution admission and same launch seam, with current review/prompt and fresh scoped tools, no duplicate process, old report or resource authority. Reopen preserves exact attribution. Incompatible/missing session produces truthful safe fresh rework or authoritative hold as applicable. Interruption recovery remains same-execution; RESET remains fresh and invalidates old authority. No mandatory external model calls.

## Required regressions
Disposable inert harness/real JSONL and Git/SQLite REWORK path: valid predecessor report and feedback, new execution ID and exact continued session, old report replay refused and fresh current report accepted; compatible vs absent/foreign/changed-context session, opt-out, stale review, physical reopen, prior-retirement uncertainty, occupied slot, forced lifecycle/RESET, independent current workspace transfer, and no reuse for unrelated ticket. Preserve ordinary rework and same-execution continuation proof; focused validation, lint, cumulative check and independent hosted CI.
