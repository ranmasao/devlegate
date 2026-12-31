---
"type": "devlegate.ticket"
"title": "Normalize provider inference errors and allowance evidence outside the harness"
"depends_on": ["TASK-284"]
---

## Milestone
OpenCode adapter epic, provider semantics; 0.5.8. Narrow current-provider vertical slice of the earlier provider/model separation.

## Goal
Normalize supported trustworthy terminal inference observations independently of harness-specific decoding and core scheduling so recovery can distinguish temporary allowance exhaustion, transient communication errors and permanent/unknown refusal.

## Context
The current OpenAI route and OpenCode-hosted offerings (including the earlier Big Pickle free allowance incident) may differ in evidence. The TASK-281 terminal export records HTTP 429 plus explicit usage_limit_reached and a reset timestamp; retries before that recovered without a fresh session. The adapter extraction and structured observation seam precede this work. Configured model, observed model, serving provider, account and allowance scope are not interchangeable. No provider requests are authorized.

## Required behavior
Use one small explicit provider-normalization seam with concrete supported route rules, outside generic supervisor and owner. Preserve source, configured/observed distinction and honest unknown. Typed results distinguish proven temporary allowance exhaustion (only reliable reset hints with units/source), ordinary rate throttle, transient connectivity/provider outage, auth/config/permanent or hard quota refusal, and unrecognized/nonterminal evidence. HTTP 429 alone is insufficient. Work with present configured worker, no mandatory class per model, no provider-specific Git or lifecycle effects, no credentials. For the OpenCode-hosted free route use a reliable supported structured observation only; if unavailable document unsupported/unknown, never reinterpret watchdog silence as quota. Preserve reported usage category/source metadata where already supplied, without durable telemetry or actual billing inference; telemetry remains separate. No plugin marketplace, direct inference SDK, dynamic fallback or new dependencies. Retire overlapping classifiers.

## Acceptance criteria
Current supported provider routes flow through one typed seam with clear supported/unknown evidence, independent of report authority and owner policy. No model-name inference of shared quota; no false exhaustion from a temporary throttle or unsupported error.

## Required regressions
Sanitized real observed shapes from both provider routes where available, including the structured OpenAI quota error, generic 429, temporary network/5xx, permanent/auth/hard quota refusal, auxiliary/nonterminal, malformed/unknown and conflicting identity; at least two model IDs on one route; adapter-to-normalizer handoff and strict WorkerClaim unchanged. Preserve unavailable/zero and usage source semantics if exercised. Focused checks, lint, cumulative check and independent hosted CI.
