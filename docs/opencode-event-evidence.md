# OpenCode event and redundant metadata evidence

## Supported seam (2026-12-31)

Local inert checks used `/usr/bin/opencode --version` = **1.19.6**, Python
3.14.10 and Node v26.15.1. No external model requests were used. The pinned
upstream source is `anomalyco/opencode` tag `v1.19.6`, tree
`f4e363c8295fa90a03dddc451882fffe8fbce357`:

- [`cli/cmd/run.ts`](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/cli/cmd/run.ts):
  `emit` writes `{type,timestamp,sessionID,...data}` as JSONL. The subscribed
  selected session supplies completed/error tool parts, step-start/finish,
  completed text and optionally reasoning. `session.error` is mirrored as a
  top-level `error` only for the selected session. A prompt/command request error
  can use the same envelope. Auxiliary unattributed bus errors are not mirrored.
  Idle ends the loop without an emitted completion event. Do not equate
  `step_finish` with successful execution or a WorkerClaim.
- [`session/processor.ts`](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/session/processor.ts)
  and [`session/retry.ts`](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/session/retry.ts):
  temporary retries publish `session.status` with retry information, not CLI
  JSONL errors. Exhausted/final failures publish the named session error. Retry
  attempt/action/next fields are therefore **unavailable through this CLI seam**.
  No new event plugin, log scraper or provider-specific retry policy is installed.

The live local HTTP fixture proves an initial HTTP 429 can recover and finish
without any CLI error event. Repeated local 429 responses (with a 1 ms retry
header) produce exit 1 and this actual shape:

```json
{"type":"error","timestamp":1798726977810,"sessionID":"ses_d33847db7ffeSuolMvx5DSkFNr","error":{"name":"APIError","data":{"message":"inert fixture limit","statusCode":429,"isRetryable":true,"responseBody":"{\"error\": {\"type\": \"usage_limit_reached\", \"message\": \"inert fixture limit\", \"limit_window_minutes\": 300, \"resets_at\": 1798587726, \"resets_in_seconds\": 5526}}"}}}
```

The capture also had `responseHeaders` (including `retry-after-ms: 1`) and
`metadata.url` pointing at the ephemeral loopback endpoint; those fields are
omitted above. Only numeric retry headers enter the observation. This proves
the required status/retry/window/reset fields can actually reach the adapter;
the earlier session export alone did not prove that. The error envelope has no
part/message/call ID, so those identities remain unknown. The local connectivity
fixture closes the accepted TCP socket without sending a response. After actual
OpenCode retries it emits exit 1 and an attributed `APIError` with
`data.isRetryable=true`, message beginning `Cannot connect to API: ECONNRESET`,
and no status code or reset fields (capture timestamp `1798727701306`, session
`ses_d337a6992ffetFtjYKkRFAMQto`). These absent values remain unknown; no category
or delay is inferred from message text. This opt-in parameter takes roughly
80 seconds because it exercises the installed harness's retry policy.

Embedded `responseBody` is optional, independently untrusted JSON. The decoder
accepts body-derived hints only from a UTF-8-encodable body of at most 64 KiB,
with unique object keys, standard JSON constants and encodable decoded strings.
Duplicate keys (including in unused nested fields), nonstandard constants,
malformed JSON, excessive nesting, lone surrogates and oversized bodies leave
all body-derived hints unknown. Valid outer CLI session/error identity, status,
retryability and numeric retry headers remain observable; optional body failure
does not become a transport fault. The attributed-error real JSONL witness
replays these refusals, terminal attribution and subsequent successful reporting.
Outer malformed JSON, duplicate keys and nonstandard constants still fail closed.

## Original local fixture failure

The original opt-in node reproduced `invalid JSON event on stdout`, exit 0,
transport false. A separate raw pipe capture of the same fixture produced:

- a complete 249-byte `step_start` record;
- a 327,680-byte incomplete `tool_use` record, starting with timestamp
  `1798726695477`, session `ses_d3388ce2dffezRVio9uoDFvtGo`, tool `write`,
  call `call1`, completed state, short `Wrote file successfully.` output;
- diagnostics starting with alternating severity 1/2 records, rather than the
  production filter's bounded prioritized map; no stderr bytes, exit 0.

This is malformed/incomplete JSON, not an auxiliary diagnostic or a new
protocol event. It must remain a transport failure. The discarded suffix and
the internal cause of stdout ending early are not established by this capture.

The fixture assumed `a-inject.js`/`z-diagnostics.js` filenames established hook
order. That assumption is inappropriate for directory discovery. The corrected
fixture puts both files outside the discovered `plugins` directory and explicitly
lists the injector followed by the packaged resource in the supported
1.19.6 `plugin` array. The plugin loader's
[`Plugin.trigger`](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/plugin/index.ts)
executes registered hooks sequentially. The corrected fixture retains the actual
write, transport, 64 KiB truncation, touched-file and framing assertions. Its
1,789,546-byte injected diagnostic map becomes exactly 65,536 bytes; largest
observed JSONL event was 66,329 bytes. This establishes loading and correct fixture
ordering, not a general claim that OpenCode cannot produce incomplete stdout.

## Metadata producer/consumer closure

The same upstream tag's `tool/apply_patch.ts` produces combined `metadata.diff`
and `metadata.files[].patch`, together with absolute/relative paths, move target,
change type and additions/deletions. `tool/edit.ts` produces `diff` plus
`filediff.{file,patch,additions,deletions}`. `tool/write.ts` result metadata has
diagnostics, filepath and existence; it has no redundant result patch to remove.
Permission prompts precede `tool.execute.after` and retain their original data.

`session/processor.ts` stores completed result metadata in the session part.
`session/summary.ts::computeDiff` uses step snapshots and `snapshot.diffFull`,
not tool metadata patches. The CLI's `cli/cmd/run/tool.ts` uses file paths/types
for patch summaries, and diff/patch strings for rich edit/patch snapshots;
empty patches suppress those snapshots and allow its summary fallback. The
session UI's `packages/session-ui/src/components/apply-patch-file.ts::patchFile`
also treats an empty patch without before/after content as unavailable, omitting
that inline diff panel. Small metadata retains its original UI semantics. Large
omitted patches are not fabricated empty-file changes or incomplete unified diffs.
Exact file identity/counts remain in metadata and the genuine output/title;
the omission marker names the affected fields and serialized bytes removed.
Use Change Explorer/worktree tooling for exact large code evidence, not the
redundant session tool panels. This change does not modify OpenCode itself.

## One packaged policy and proof

The existing `diagnostics_plugin.mjs` hook still retains only touched-file LSP
diagnostics, prioritizes errors and caps their compact UTF-8 JSON at 64 KiB.
It then measures **the aggregate input plus result**, including output, title,
diagnostics and metadata, against 768 KiB, leaving 256 KiB below the existing
1 MiB raw framing guard for session/control/envelope data. Normal small patches
are untouched. When over budget it empties only the known redundant patch fields
and records `devlegateMetadataOmitted.{serializedBytes,fields}`. It never sets
OpenCode's `truncated` output flag. File identity/type/counts, genuine errors,
tool output, report tools and unknown fields are not shortened. If essential
data still exceeds the aggregate budget the hook raises a fixed bounded error
which warns that effects may already be present in the worktree. The supervisor
framing guard independently refuses any remaining oversize event; no potential
report is converted into success.

Reproduce the focused effect and live loading witnesses:

```sh
./dev test -q -s tests/test_diagnostics_plugin.py::test_redundant_deletion_metadata_through_real_supervisor
DEVLEGATE_LIVE_OPENCODE=1 ./dev test -q -rs tests/test_diagnostics_plugin.py::test_live_opencode_loads_hook
```

The first witness synthesizes two copies of five large deleted-file patches,
empty diagnostics and short genuine output. Its negative control streams the
old event followed by a valid report through a real inert worker: exit 0 and
valid egress coexist with the expected framing failure (1,701,596 raw bytes in
the non-ASCII synthetic witness, reduced to 1,311 bytes after the hook). The filtered event on
the same supervisor path followed by exactly one report succeeds. The live
`large_patch` parameter selects a local `gpt-fixture` model ID because the
supported tool registry exposes `apply_patch` for `gpt-` IDs, performs five real
temporary deletions and emits a filtered event of roughly 3.2 KiB. All HTTP
requests go to the fixture, independent of the model's label.

Existing small-patch/LSP/move/deletion/non-ASCII witnesses remain. New hook proof
also covers edit's duplicate patch, aggregate essential-output and unknown-field
refusals. Worker egress tests retain invalid/duplicate report and hard-framing
proof and add selected-session/error provenance, nested/auxiliary refusal and
the incomplete-tool-frame shape through a real inert process. There is no
claim of a real remote provider incident or graphical UI execution; UI behavior
is supported-source analysis, while the error captures use local HTTP/TCP only.
