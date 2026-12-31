# Manual OpenCode diagnostics acceptance

This high-volume check is intentionally outside CI: it needs an external
OpenCode process, a local model endpoint, and LSP protocol orchestration.
The small Node hook tests remain mandatory in CI.

The maintained local HTTP regression is:

```sh
DEVLEGATE_LIVE_OPENCODE=1 ./dev test -q -rs tests/test_diagnostics_plugin.py::test_live_opencode_loads_hook
```

It loads the injector and packaged hook using an explicit ordered plugin list;
do not infer hook ordering from discovered filenames. It also checks recovered
and terminal local HTTP 429 responses, local socket-reset failures and actual
large `apply_patch` deletions.
See [event evidence](opencode-event-evidence.md) for the diagnosed earlier fixture
failure, supported CLI fields and aggregate metadata policy. The optional LSP
setup below supplies the stronger genuine LSP-to-model feedback check.

Use a disposable workspace and configuration, not a Devlegate execution
workspace. Record the OpenCode, Python, and Node versions used for each run:

1. Start a Python stdlib HTTP server implementing an OpenAI-compatible
   streaming chat completion. On the first request with tools, return a
   `write` tool call for an absolute `file0.py` path; on the next request
   return `done`. Save requests in memory to inspect tool feedback.
2. Start a stdlib LSP server over stdio from OpenCode. Read JSON-RPC messages
   using `Content-Length` framing, answer `initialize` with
   `{"capabilities":{"textDocumentSync":1}}`, and on `didOpen` or
   `didChange` publish diagnostics for five absolute file URIs. Generate each
   file's diagnostics in memory with this recipe:

   ```python
   diagnostics = [
       {"range": {"start": {"line": 0, "character": 0},
                  "end": {"line": 0, "character": 1}},
        "severity": 1 + j % 2, "message": f"diagnostic {j} " + "x" * 320}
       for j in range(1000)
   ]
   ```

3. Set `OPENCODE_CONFIG_DIR` to an empty temporary directory and
   `OPENCODE_CONFIG_CONTENT` to a JSON config with an OpenAI-compatible
   provider `test/test` pointing at the HTTP server and an `lsp` entry with
   `command: [python, server_script, "lsp"]` and `extensions: [".py"]`.
   Run `opencode run --dir "$WORK" --format json --model test/test` with a
   prompt requesting the write. Capture and parse every stdout JSONL line.
   Repeat with the installed `diagnostics_plugin.mjs` bytes copied to
   `$OPENCODE_CONFIG_DIR/plugins/diagnostics.js`. Compare the completed
   tool's `state.output` byte-for-byte and inspect the model requests.
4. Repeat each run using `devlegate.worker_supervisor._run_opencode` with
   the same command and environment to exercise the actual transport cap.
   Check every raw line is below 1,048,576 bytes in the filtered run, and
   serialize `state.metadata.diagnostics` as compact UTF-8 JSON to check the
   65,536-byte limit.

Require the filtered transport to succeed within both limits. The agent-visible
tool output must remain byte-identical, include LSP errors, and appear in the
model's next request. Record baseline and filtered diagnostic-map sizes and
largest JSONL event sizes; these vary with paths and OpenCode versions.

For distribution verification, build using `python -m build --outdir DIST`,
install the resulting wheel and sdist into separate clean virtual environments,
and compare `importlib.resources.files("devlegate").joinpath(
"diagnostics_plugin.mjs").read_bytes()` with the source resource. Intercept
the worker's `_run_opencode` call and compare those bytes with the generated
`OPENCODE_CONFIG_DIR/plugins/diagnostics.js` before the temporary directory is
removed. Require identical source, installed resource, and generated worker
plugin bytes for both installation forms.
