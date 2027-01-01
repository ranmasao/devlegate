# Current provider observations

`provider_observation.normalize_provider` is the single pure normalization seam.
The OpenCode decoder extracts a bounded allowlist from the CLI JSONL envelope,
proves terminal attribution on settled nonzero exit with valid transport, and
hands the resulting `HarnessObservation` plus the configured worker model to
this seam. The typed result is attached to the returned observation; it is not
a WorkerClaim, retry admission, scheduler policy, durable telemetry or permission
for Git/lifecycle effects. No provider requests are made.

## Supported evidence

Only explicit `openai/<model>` and `opencode/<model>` configured routes select
rules. The suffix does not select an allowance pool. Configured model is retained
verbatim; observed model, serving provider, account and allowance scope remain
unknown because the supported CLI envelope does not supply them. Session conflicts
are rejected by decoding; missing/mismatched terminal event identity or an auxiliary
source cannot establish an inference refusal. Continuation makes an error
nonterminal, regardless of report contents.

For OpenAI, the sanitized TASK-281 observation and the existing inert OpenCode
1.19.6 HTTP fixture supply HTTP 429 with `error.type=usage_limit_reached`,
`limit_window_minutes=300`, `resets_at=1798587726` and
`resets_in_seconds=5526`. That explicit limit type plus HTTP 429 proves exhausted
allowance on the attributed terminal OpenAI APIError route. A usable structured
reset additionally classifies it as `temporary-allowance`; without a usable reset
it is `allowance-exhausted` with unknown restoration, not a guessed duration. Absolute reset
hints carry Unix-seconds units; relative hints carry seconds, including zero.
Each retains its exact field source. A window length or Retry-After header alone
does not prove an allowance reset. Malformed/duplicate/ambiguous optional JSON
cannot establish exhaustion. A malformed reset field preserves a trustworthy
explicit type but makes both reset hints unusable. Hints beyond representable UTC
Unix seconds (year 9999) are unusable. The first-return owner anchors relative
hints to observation once, uses the later of both hints, and floors continuation
at 60 seconds after observation. This makes stale/past/immediate hints bounded
without an early launch. No shared-pool inference is made.

There is **no available supported structured OpenCode-hosted free allowance
capture**. Big Pickle names, watchdog silence, retries and copied OpenAI quota
fields cannot establish hosted allowance exhaustion. This case is explicitly
unknown. No fixture here claims to be an observed hosted quota response.

Both routes support ordinary APIError 429 throttles, HTTP 408/500/502/503/504
communication/outage errors, and the captured APIError with no status and
`isRetryable=true` (local ECONNRESET fixture). The latter describes a retryable
communication/provider error, not a diagnosis of the underlying network.
Auth/config statuses and structured hard quota (`insufficient_quota` type or
code) are permanent refusals. Unrecognized errors remain unknown; a generic
retryable flag never proves allowance exhaustion. These are observational
categories, not retry instructions.

## Proof and retention

`test_worker_egress.py` retains real JSONL attribution, malformed optional-body,
continuation and strict claim witnesses; its provider rule witness adds only
local deterministic classification and identity refusals. HTTP status variants
are synthetic, not additional real provider captures. `test_worker_protocol.py`
checks the configured model handoff from the existing worker. No overlapping
production classifier existed to retire; provider body interpretation now lives
only in the seam. The decoder remains responsible solely for structural decoding
and terminal transport attribution. Existing usage/telemetry behavior is unchanged;
this seam does not collect usage, infer actual billing, or persist observations.
