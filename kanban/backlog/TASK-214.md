---
"type": "devlegate.ticket"
"title": "Collect and persist bounded worker execution telemetry"
"depends_on": ["TASK-284","TASK-246"]
---

## Milestone
OpenCode adapter epic, 0.5.8. Small operational collection/storage slice, independent of any external laboratory or analysis application.

## Goal
Collect actual attributable worker time, tool usage and token statistics from the existing supervisor/adapter seam, retaining evidence across interrupted attempts without examining logs manually.

## Context
The TASK-281 exported sessions showed 140 read calls, 76 grep calls, repeated test execution, and separate cached/uncached token counts; 67.8 million cumulative observed tokens were mostly cache reads, not subscription usage. These exports establish useful metrics, not that every live event exposes all of them. The adapter and provider normalizer own decoding/semantics. No raw-session or research infrastructure is required.

## Required behavior
- Record one observation per actual admitted native launch attempt, linked to exact project/ticket/execution/launch/generation and session where available, configured/observed harness/model/provider/variant, start/end and monotonic elapsed time (partial if loss), terminal outcome as observed, and separate semantic report status if available. A resumed execution can have multiple attempts; retain all, including failure, quota, cancellation and missing report. Do not equate worker claim with accepted integration.
- Record attributable per-step token categories (input/output/reasoning/cache reads/writes; cost only if genuinely reported), with source and delta/cumulative semantics that avoid double-counting. Count logical tool calls by name and available stable identity, status and measured/reported duration; retain compact per-attempt/per-step aggregates or bounded typed observations necessary to make them accurate. Distinguish tool-time sum from wall time when overlapping; do not infer unavailable timing, actual billing or quota consumption. Code Explorer through bash is distinguishable only if actual safe typed evidence supports attribution, otherwise leave it as bash. Do not retain prompts, arguments, result bodies, reasoning text, raw provider payloads or credentials.
- Persist incremental observations in a separate local SQLite telemetry database outside Git and authoritative runtime WAL. Use simple indexed attempt/step/tool representation with idempotent writes and bounded buffering, no new daemon, generic metrics framework or authority. Nonblocking observation failures/loss remain explicit and cannot delay pipe drain, lifecycle, owner/egress or integration; missing data is not zero or permission. Keep unfinished/partial observations on restart; no new runtime schema migration or historical backfill. Define minimal documented retention/location and bounded read-only store methods by execution, ticket and local project, for the later inspect slice. Measure inexpensive collection overhead on inert fixtures; no dashboard, UI, public command, network exporter, benchmark runner or real provider calls.

## Acceptance criteria
Actual decoded inert/recorded event sequence yields matching attempt/step/tool/time and usage facts, including failed/partial attempts and missing versus zero. Independent SQLite reopen/read proves retained observations; collector failure cannot alter workflow authority. Runtime remains stdlib-only and usable independently of the inspect slice.

## Required regressions
Representative real JSONL supervision/adapter fixture with multiple steps, repeated tool events, cache token categories, missing fields and terminal report/error; distinct launches for one execution and different models, process/boot interruption and overlapping tool times; injected SQLite busy/write failure and bounded burst with worker drain/egress unchanged. Verify exact counts/attribution, read methods and no raw payload retention. Applicable focused checks, lint, complete cumulative check, independent hosted CI.
