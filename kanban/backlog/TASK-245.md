---
"type": "devlegate.ticket"
"title": "Suspend and safely resume worker execution on inference quota exhaustion"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. A10 D003 never-started launch, D011 fast-exit and D004 operator retry admission are distinct from inference exhaustion after a real launch. Coordinate TASK-274/085 and TASK-246; avoid another state/duplicate receipt if existing attempt evidence suffices. No policy changes by implication; remain backlog.

## Milestone

Worker availability and recovery reliability. Backlog only; schedule independently of the current IM2a work.

## Goal

Treat proven exhaustion of an inference usage allowance as temporary unavailability of an external execution resource, not as an implementation failure, malformed semantic claim, or runtime integrity fault. Preserve work and prevent uncontrolled relaunches against the same exhausted allowance.

## Context

Earlier self-hosted OpenAI-backed executions stopped on exhausted usage limits and were treated as failed executions. On 2026-12-08, TASK-243 also demonstrated the same external condition with OpenCode's Big Pickle offering (OpenCode 1.19.6). At 21:46:00 UTC OpenCode logged `AI_APICallError: Free usage limit reached.` during a productive worker session. It remained alive without observable stdout/stderr activity; the Devlegate watchdog retired and relaunched the worker after roughly 600 seconds. At 21:56:18 and 22:06:24 the main inference requests immediately received the same error; auxiliary title requests exhausted their own retry attempts. Each new session contained only the initial prompt. The internal OpenCode log established the provider refusal; the current worker transport did not expose an actionable terminal error to the owner. Why the harness remained alive and whether a suitable structured error channel exists remain open questions.

The operator later tested DeepSeek V4.1 Flash, MiMo V2.6 Flash and SubQ Savant 1.4 through OpenCode; only Savant returned the requested answer in those probes. This does not prove that all unavailable models share one quota or that model identity alone determines allowance scope.

Current recovery already distinguishes interrupted workers from ordinary semantic failures and preserves their work through existing resource/retirement proofs. Rebaseline against the integrated product at scheduling, including the admission/cycle model. Do not assume the current in-memory or persisted schema survives unchanged.

## Required behavior

- Introduce an explicit typed resource-exhaustion classification independent of worker semantic outcome and infrastructure/protocol integrity errors. Distinguish exhausted usage allowance from short rate throttling, transient network/provider failure, authentication or configuration refusal, and unknown worker silence. HTTP 429 or a string emitted by a worker is not sufficient evidence by itself. Classify through the relevant trusted adapter boundary, not model-generated claims.
- Establish how both currently used provider routes (OpenAI and OpenCode-hosted inference) expose exhaustion to the harness and how the owner receives a bounded, trustworthy signal. Exercise actual supported event contracts with disposable reproductions. Prefer structured events/API or a supported integration hook. Do not tail arbitrary shared OpenCode text logs as the permanent authority; if no reliable signal exists, preserve unknown-stall classification and explicitly document the limitation. Coordinate the normalization seam with TASK-246.
- On established exhaustion, use existing safe worker retirement, WIP retention and owner-controlled continuation. Keep the ticket in TODO and the implementation cycle open; do not close the cycle, discard a checkpoint, invalidate existing review feedback, manufacture a worker claim, or promote to REVIEW. Keep truthful evidence of the interrupted attempt and the actual reason. Do not reinterpret unrelated failures as resource exhaustion or conceal containment/authority/transport contradictions.
- Persist the minimal operational suspension necessary to prevent repeated admission against the exhausted configured resource, including across owner/service restart. Associate it with the best supported provider/allowance scope; do not assume quota is per model or invent reset times, account IDs or provider-wide restrictions. Scope unknown must be represented honestly. No credentials in records. Reuse current authoritative state and admission/continuation contracts; do not introduce a parallel scheduler or speculative quota ledger.
- With the current single configured worker model, suspend automatic LLM launches that use the exhausted resource, not the entire service. Preserve independent safe non-LLM obligations (status/IPC, control observation, accepted integration, operator actions) under their existing authority and workspace constraints. Report a distinct actionable status with reason, affected configuration and known/unknown resumption condition.
- Resume via an explicit operator retry authorizing one controlled attempt, or an independently supported restoration time authorizing one controlled attempt, or a verified change to a configuration not covered by the suspension. Unknown reset time means no automatic repeated inference probes by default. A failed retry reinstates suspension; service restart with the same configuration does not clear it. A model change within a known shared exhausted allowance is not proof of restored access. No automatic selection/fallback to another model, live configuration reload, account rotation or quota circumvention.
- Address repeated unknown stalls separately from confirmed exhaustion: propose a bounded consecutive recovery policy that prevents indefinite blind relaunch when no progress can be established, with an actionable operator stop point and safe manual continuation. Do not infer quota exhaustion from elapsed time or a retry counter. Define progress, reset conditions, and the relationship to existing watchdog/continuation policy for curator approval; split implementation if needed.
- Before implementing material changes to persistent state, retry eligibility, admission gates or report semantics, present the concrete minimal design and precedence/race behavior for review. Preserve existing resource identity, sole mutation owner, process retirement and fail-closed guarantees. No migration/import/fallback authority; any needed self-hosting conversion is separately authorized and untracked.

## Acceptance criteria

- Confirmed exhaustion is distinguishable from serious execution/runtime failures in operator-visible diagnostics and operational/telemetry evidence, without a false successful egress.
- The exhausted resource cannot cause an uncontrolled automatic retry loop; the restriction survives restart and permits only authorized, safe continuation. Retained work and the current cycle remain usable.
- Establish a reliable provider/harness observation path for supported cases, or document unsupported cases and retain truthful bounded unknown-stall handling. No inference from untrusted tool output, arbitrary log matches, or generic HTTP status alone.
- Existing non-LLM service functions and legitimate operator recovery remain available; real safety contradictions still refuse before effects.

## Required regressions

Use disposable owner/worker fixtures and supported structured event shapes, not live paid requests:
- Proven OpenAI allowance exhaustion and OpenCode free allowance exhaustion, including before any productive output and mid-execution with dirty WIP; safe retirement, preserved evidence, unchanged TODO/open cycle, no fabricated report.
- Same exhausted configuration after restart; no relaunch. Explicit retry, trustworthy restoration deadline (if supported), configuration change and known shared quota scope; exact continuation and repeated exhaustion.
- Short rate limit, network failure, malformed report, generic silence, auxiliary/nonterminal provider error and unknown/ambiguous error remain distinct; no false suspension or successful claim. Real containment/ownership contradiction still blocks.
- Repeated unknown stalls under the approved bounded recovery policy; progress and operator retry semantics. Non-LLM obligations continue when otherwise eligible.
- Applicable focused regressions, lint and diff check, actual results reported. Independent exact-checkpoint hosted CI remains a reviewer gate.

## Related backlog and boundaries

TASK-246 owns provider-specific normalization and separation from harness-specific transport. TASK-012 owns the OpenCode harness extraction; TASK-014 owns layered configuration; TASK-214 owns telemetry and future Devlegate Lab inputs. TASK-244 owns semantic-report acknowledgement and validation correction, not provider availability. These are coordination references, not mandatory prerequisites or authorization to enlarge those tickets. Implement a narrow current-configuration solution without waiting for a future model selector, configuration redesign or Lab.
