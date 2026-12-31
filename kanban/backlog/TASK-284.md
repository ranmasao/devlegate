---
"type": "devlegate.ticket"
"title": "Extract OpenCode event decoding and exact session observation"
"depends_on": ["TASK-283"]
---

## Milestone
OpenCode adapter epic, structured event and result seam; 0.5.8.

## Goal
Deliver bounded attributable OpenCode event observations (including exact session identity and trustworthy terminal errors) through the adapter to the owner without changing scheduling or semantic egress.

## Context
Current supervision decodes OpenCode JSON and reduces errors to message strings. The 2026-12-29 TASK-281 export (OpenCode 1.19.6) contains a terminal assistant APIError with statusCode=429, isRetryable=true and a JSON responseBody whose error.type=usage_limit_reached, limit_window_minutes=300, resets_at=1798587726, resets_in_seconds=5526. Earlier 429 attempts recovered in the same session; the final stream failed and no report tool was called. The next execution had a new session ID while keeping its worktree. This is export evidence, not proof the CLI stream exposes all these fields. An earlier OpenCode-hosted free-allowance incident remained indistinguishable from silence in the current transport.

A separately executed opt-in local HTTP plugin-loading fixture with installed OpenCode 1.19.6 exited 0, but the supervisor rejected stdout as `invalid JSON event on stdout` and transport_ok was false. No actual provider call was required and no root cause was established. This is a current transport-boundary proof gap, not evidence that the packaged plugin itself is broken; the normal hosted suite skips the live fixture.

## Required behavior
Move OpenCode JSON event/transport interpretation behind the extracted adapter; generic supervisor retains pipe drain/liveness/process and transport ownership, and Devlegate retains strict WorkerClaim parser/validation and exactly-once report rules. Preserve trusted bounded session ID, observed event identity and terminal/nonterminal provenance, process exit, structured error/status/retry/restoration hints if actually available in supported live CLI events or a supported integration seam. Do not trust model text, nested tool output, auxiliary errors, exported history alone or arbitrary shared log tail as terminal authority. Discover actual supported version/event shapes via inert fixtures and documented interfaces, record unsupported fields honestly; no live provider calls. Distinguish genuine terminal observation from temporary harness retries or normal completion. Pass typed observational data only; no provider-specific policy, database telemetry, session resume or new owner. Retire duplicated OpenCode decoding in generic supervision; avoid logging raw prompts/errors containing credentials.

Diagnose that exact local fixture's captured stdout/stderr and the supported OpenCode CLI JSONL contract. Distinguish malformed stdout, actual harness protocol events and auxiliary diagnostics; do not blanket ignore malformed/unattributed output or weaken strict report authority merely to make the fixture pass. If the installed supported version supplies a valid transport shape, handle it through the single adapter decoder; if the fixture or OpenCode is at fault, provide exact evidence and correct only the appropriate boundary. No external inference.

## Acceptance criteria
One production OpenCode decoder/adapter seam, exact attributable session identity and bounded terminal error observation when genuinely available, explicit unknown otherwise. Reporting semantics, process supervision, watchdog activity and lifecycle unchanged. A future normalizer/resume path can consume observations without scraping logs.

## Required regressions
Replay representative actual event shapes including step/session IDs, retry then successful continuation, terminal 429 and connectivity error, auxiliary error, malformed/unknown/nested events, invalid and duplicate reports, successful report followed by transport trouble; real JSONL supervisor path with inert process and strict egress, no invented session/error identities. Run `DEVLEGATE_LIVE_OPENCODE=1 ./dev test -q -rs tests/test_diagnostics_plugin.py::test_live_opencode_loads_hook` with the supported installed OpenCode and local HTTP model fixture; preserve its actual plugin-loading, transport and truncation assertions, and test the observed stdout failure shape without paid model requests. If the actual executable/capability is unavailable, state the remaining proof gap explicitly rather than claiming success. Final focused checks, lint and complete cumulative check; independent hosted CI.
