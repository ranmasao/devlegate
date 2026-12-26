---
"type": "devlegate.ticket"
"title": "Separate inference provider and model semantics from harness adapters"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. Keep provider metadata and usage normalization separate from harness and language tooling. A07 supports explicit boundary rather than generic plugin framework; TASK-275 tools consume no inference and must not be billed as model calls. Retain TASK-214 actual provider/model attribution and TASK-245 policy separation.

## Milestone

Worker adapter architecture; future model selection and Devlegate Lab foundations. Deferred in backlog, independently scheduled.

## Goal

Establish a small explicit boundary for provider-specific inference semantics so Devlegate can understand resource exhaustion, error categories and reported usage consistently across harnesses without embedding provider-specific rules in core supervision or scheduling.

## Context

Devlegate currently uses OpenCode as its harness with a configured model. The self-hosted operator uses OpenAI-backed models and OpenCode-hosted offerings including Big Pickle and SubQ Savant, with additional advertised model choices. On 2026-12-08 both historical OpenAI usage-limit failures and a newly observed OpenCode free-usage-limit incident motivated distinct resource-availability handling (TASK-245). Multiple models may share an allowance; the underlying model author, serving provider, account/subscription route and harness are not interchangeable identities. OpenAI-compatible API event metadata does not identify the model's developer or prove the quota owner.

TASK-012 already owns extraction of OpenCode-specific command/configuration/event/tool materialization from generic process supervision. TASK-014 owns layered configuration, including machine-local adapter/model selection. TASK-214 owns execution/step telemetry and Devlegate Lab inputs. Do not duplicate those scopes.

## Required behavior

- Rebaseline the actual harness configuration and event/usage contracts for at least the two presently used provider routes: OpenAI and OpenCode-hosted inference. Identify what is reliably observable about configured versus resolved provider/model, serving route, allowance scope, errors and retry/restoration hints. Preserve unknowns; do not treat advertised model IDs or OpenAI-compatible response format as proof of provider, model author or credential/account identity.
- Separate responsibilities: harness adapter launches/configures the harness, decodes its transport and events and materializes tools; provider/model-specific normalization interprets trustworthy inference metadata and errors; generic supervisor owns OS process identity, lifetime and retirement; core owns admission, suspension, recovery and lifecycle decisions. Provider-specific code cannot authorize Git/workflow effects, select a replacement model or bypass strict egress validation.
- Design the smallest useful provider adapter seam or equivalent explicit dispatch, with concrete implementations for the currently used provider routes, beginning with typed error classification and allowance-scope semantics needed by TASK-245. Model-specific overrides only for demonstrated differences; no mandatory class/adapter per advertised model. Keep unknown/unrecognized routes and evidence explicit, not falsely classified.
- Provide an extension point for provider-reported usage, token/cache/reasoning category semantics, cost/currency and limitations where genuinely exposed. Harness events supply the observations; TASK-214 owns durable telemetry schema, collection and analysis. Do not infer actual billing from token counts or provider pricing assumptions; no unsupported metadata fabrication. Preserve source and configured/resolved distinction for future Lab comparisons.
- Use a narrow seam compatible with the current configured worker, without requiring the future model selector or new configuration hierarchy. Coordinate with TASK-012 and TASK-014 to avoid competing provider selection or configuration authorities. Provider policy and normalization should be reusable with a future native harness, without implementing it here. If full separation would duplicate current code or require a premature abstraction, present a smaller demonstrable vertical slice for approval.
- No dynamic plugin marketplace, generic provider SDK framework, direct inference client, automatic fallback, credential manager, quota polling service, new mandatory dependencies or model roster registry. Runtime remains Python stdlib-only; no compatibility layer or production migrations. Do not include full raw prompts, credentials, or private provider payloads in normal diagnostics.
- Document the boundary, supported evidence and failure/unknown semantics before implementing material architectural changes. Retire replaced provider-specific logic instead of introducing a second classifier with overlapping authority.

## Acceptance criteria

- Real current provider routes use one explicit normalization seam; provider-specific interpretation is outside generic supervision and core scheduling decisions.
- Known allowance exhaustion can be delivered as a typed observation for TASK-245, while short rate limits, transient failures and unknown errors are not conflated. Neither harness output nor adapter metadata is trusted as a semantic WorkerClaim.
- Multiple models served through one provider can reuse its normalization; model selection, actual resource ownership and quota scope are not inferred from model names. Future harnesses and telemetry consumers can reuse the contract without a mandatory new architecture framework.
- Existing current configuration, strict report validation and process/owner safety contracts continue to work.

## Required regressions

- Representative real event shapes from both provider routes, including quota exhausted, throttling, nonterminal error, unsupported/malformed event and unknown route, with correct bounded classifications and no credential leakage.
- At least two model IDs on one provider route share the provider path; unknown underlying model or allowance scope remains unknown. Configured versus observed identities and contradictory evidence are handled explicitly.
- Harness-specific decoding and provider normalization are separately verifiable, with representative actual supervisor-to-owner delivery; no duplicate authorities or changes to existing process retirement and egress safety.
- Where usage normalization is implemented, preserve actual units/source, missing versus zero, cumulative versus delta and reported category semantics; no fabricated cost or token counts.
- Applicable focused regressions, lint and diff check. Independent hosted CI and curator-approved architecture remain acceptance gates.

## Related backlog and boundaries

TASK-245 owns suspension/resumption policy and bounded stall recovery; TASK-012 harness extraction; TASK-014 configuration; TASK-214 telemetry and Lab; TASK-244 semantic report correction. Coordinate sequencing when scheduled; no hard dependency is added now. Provider adapters are not a model selector. Devlegate Lab remains a separate future consumer, not an expansion of core orchestration.
