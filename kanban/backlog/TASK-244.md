---
"type": "devlegate.ticket"
"title": "Investigate and correct misleading worker report acknowledgement and recoverable validation failures"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. TASK-279 owns the small truthful local acknowledgement correction. The remaining session-local retry/validation protocol remains here, with causal evidence and explicit policy approval; no duplicate implementation of wording fix. A10 D004 receipt/dispatch is a different operator boundary; do not conflate report-tool acknowledgement with worker success or operator command receipt.

## Milestone

Worker egress reliability and agent feedback. Deferred in backlog for independent curator scheduling; not part of TASK-243 or the current runtime information-model replacement.

## Goal

Prevent an invalid semantic report from being presented to the worker as accepted, and determine a safe way for the worker to correct a rejected report while its session can still act, without weakening Devlegate's authoritative structured egress validation.

## Context

Observed on 2026-12-08 during TASK-243, integrated product baseline c54771dea5f74be3eb6eeabb9d31203c6bc90e46. The Big Pickle worker's execution at 21:14:31 UTC produced an implementation checkpoint and a completed OpenCode tool invocation whose displayed output was `devlegate_report accepted`. Devlegate nevertheless correctly classified the execution as failed with `devlegate_report remaining must be list[string]`, retaining the checkpoint and leaving the ticket in TODO. The canonical failed execution report is retained in control history.

The operator inspected the local OpenCode SQLite session database read-only: the stored tool part for this invocation had `state.status = completed`, `state.input.outcome = completed`, and both `state.input.remaining` and `state.input.questions` had JSON type text and value `[]` (strings, not arrays). A preceding Big Pickle session at 20:42:16 UTC and earlier sessions had genuine arrays. This is direct evidence of the persisted OpenCode representation, not a capture of the raw stdout event or the original provider request. The cause (model, provider adapter, schema handling, serialization or another layer) is not yet established.

`worker_supervisor.py` generates an OpenCode custom tool with declared string-array schemas but an unconditional `execute()` result of `devlegate_report accepted`. Its stdout reader passes decoded JSONL events to `WorkerEgressParser` and renders tool output to the operational log; original arguments are not preserved in that log. `worker_egress.py` independently validates exact fields and types, accepts exactly one valid claim, and retains a protocol error once encountered. A successful local tool response is not authoritative acceptance by the runtime. The same reporting machinery must remain safe for abandonment analysis.

## Required behavior

- Rebaseline against the then-current integrated release. Trace the actual generated tool schema, tool execution, event input/output, parser and lifecycle consumers. Determine experimentally which arguments reach the tool implementation versus the persisted part and emitted event; distinguish observed facts from hypotheses. Prefer a small disposable reproduction using the supported OpenCode version, without requiring paid-model retries or access to production session data. If a provider-specific cause cannot be reproduced, record the limitation.
- Correct misleading acknowledgement: tool-local receipt/validation must never be described as authoritative Devlegate acceptance. The worker must receive truthful, actionable feedback on invalid arguments where the adapter permits it. The authoritative Python parser remains strict; do not parse JSON strings as arrays, silently default missing fields, relax type checks or infer a claim from conversational output.
- Investigate a safe session-local correction protocol for a rejected submission, distinguishing a rejected attempt from a valid final claim. Preserve the invariant that exactly one valid final semantic claim can authorize ordinary successful egress, and that duplicate valid claims, malformed/ambiguous protocol events, transport failures and missing final claims cannot authorize review. Do not allow a locally rejected invocation to be mistaken for an authoritative successful claim. Specify how a retry is correlated with the actual validated submission and how truthful tool feedback is delivered before the session ends.
- The recovery handshake and changes to the current exactly-once protocol are material design choices. Present the concrete source-grounded proposal, its trade-offs and failure semantics for Architect/Curator approval before adopting a changed protocol. A minimal truthful acknowledgement correction may be considered separately if recoverable feedback needs a larger design. Do not introduce a second admission/egress authority, new persistence subsystem, broad telemetry collection or permanent compatibility path.
- Keep diagnostics bounded and avoid recording raw prompts, report bodies, secrets or entire event streams by default. If reproduction needs raw events, use explicitly scoped disposable diagnostics, not a new permanent transcript requirement. Coordinate with existing telemetry work where appropriate without absorbing it.

## Acceptance criteria

- Establish the exact cause or bounded unresolved cause of the observed discrepancy, with reproducible evidence and known limitations.
- Define a truthful distinction between local submission, local validation and authoritative egress acceptance, including the observable message the worker receives.
- Provide a bounded design for in-session correction (or evidence that the existing adapter cannot support it safely), preserving strict typing, exactly-one-valid-claim semantics, lifecycle ownership and fail-closed behavior. Any implementation changing this protocol requires the approved design; split follow-up implementation if necessary.
- Preserve existing worker and abandonment report contracts and evidence retention. No implicit normalization, permissive fallback or unrelated runtime changes. Any implemented changes have applicable focused checks, lint and diff check; report actual results.

## Required regressions

For a subsequently approved implementation, cover the actual tool-to-parser boundary rather than only a synthetic parser fixture:
- Genuine empty string arrays and nonempty lists of strings produce a valid claim, with truthful acknowledgement.
- Strings containing JSON arrays, missing fields, nulls and arrays with non-string elements are rejected with actionable feedback; no successful egress from an invalid submission.
- If correction is supported, a rejected attempt followed by exactly one valid submission in the same session succeeds only under the approved correlation/validation rules. Two valid claims, no valid claim, contradictory tool/event data or transport failure refuse successful egress.
- Invalid egress retains implementation evidence and does not move the ticket to REVIEW; valid egress retains ordinary lifecycle behavior. Abandonment analysis retains its additional claim checks.
- Demonstrate that tool-local acknowledgement cannot falsely imply runtime acceptance. Preserve privacy and bounded diagnostics.

Backlog only. No current release commitment, dependency or authorization to alter the installed runtime.
