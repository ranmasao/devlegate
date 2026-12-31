# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import json
import os
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

import pytest
from _worker_support import report, run_jsonl_worker

from devlegate.opencode_adapter import OpenCodeAdapter
from devlegate.worker_egress import WorkerEgressParser
from devlegate.worker_supervisor import _run_opencode

PLUGIN = files("devlegate").joinpath("diagnostics_plugin.mjs")
NODE = shutil.which("node")


def run_hook(tool, args, result):
    assert NODE is not None, "Node is required to exercise the diagnostics plugin"
    script = """
const {default: plugin} = await import(process.argv[1]);
let data = ''; for await (const c of process.stdin) data += c;
const [input, result] = JSON.parse(data);
await (await plugin({directory: '/work'}))['tool.execute.after'](input, result);
process.stdout.write(JSON.stringify(result));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, str(PLUGIN)],
        input=json.dumps([{"tool": tool, "args": args}, result]),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout)


def diagnostics():
    return {
        f"/work/file{i}.py": [
            {"severity": 1 + j % 2, "message": f"error {j} " + "x" * 320}
            for j in range(1000)
        ]
        for i in range(5)
    }


def byte_size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


@pytest.mark.parametrize("count", [2, 5])
def test_large_diagnostics_bounded(count):
    source = diagnostics()
    assert byte_size(source) > 1048576
    result = {
        "output": "LSP errors detected: visible feedback",
        "title": "title",
        "metadata": {
            "diagnostics": source,
            "diff": "diff",
            "files": [{"filePath": f"/work/file{i}.py"} for i in range(count)],
        },
    }
    actual = run_hook("apply_patch", {}, result)
    output = actual["metadata"]["diagnostics"]
    assert byte_size(output) <= 65536
    assert actual["metadata"]["devlegateDiagnosticsTruncated"] is True
    assert set(output) <= set(list(source)[:count])
    assert all(d["severity"] == 1 for v in output.values() for d in v)
    assert actual["output"] == result["output"]
    assert actual["title"] == result["title"]
    assert actual["metadata"]["diff"] == "diff"
    assert actual["metadata"]["files"] == result["metadata"]["files"]


def test_moves_deletions_unknown_and_unicode():
    source = {
        f"/work/{n}": [{"severity": 1, "message": "\u00e9" * 40000}]
        for n in ("old", "new", "deleted", "other")
    }
    source["/work/deleted"] = [{"severity": 2, "message": "warning"}]
    result = {
        "metadata": {
            "diagnostics": source,
            "files": [
                {"filePath": "/work/old", "movePath": "/work/new", "type": "move"},
                {"filePath": "/work/deleted", "type": "delete"},
            ],
        }
    }
    metadata = run_hook("apply_patch", {}, result)["metadata"]
    output = metadata["diagnostics"]
    assert byte_size(output) <= 65536
    assert metadata["devlegateDiagnosticsTruncated"] is True
    assert output == {
        "/work/deleted": source["/work/deleted"],
    }
    result["metadata"]["files"] = [{"filePath": "relative"}]
    metadata = run_hook("apply_patch", {}, result)["metadata"]
    assert metadata["diagnostics"] == {}
    assert metadata["devlegateDiagnosticsTruncated"] is True


def test_exact_utf8_budget_and_severity_priority():
    diagnostic = {"severity": 1, "message": '\u00e9"\\\n'}
    source = {"/work/\u00e9": [diagnostic]}
    diagnostic["message"] += "x" * (65536 - byte_size(source))
    warning = {"severity": 2, "message": "warning"}
    result = {"metadata": {"diagnostics": {"/work/\u00e9": [warning, diagnostic]}}}
    metadata = run_hook("write", {"filePath": "/work/\u00e9"}, result)["metadata"]
    assert metadata["diagnostics"] == source
    assert byte_size(metadata["diagnostics"]) == 65536
    assert metadata["devlegateDiagnosticsTruncated"] is True


@pytest.mark.parametrize("tool", ["edit", "write"])
def test_single_file_and_malformed(tool):
    result = {
        "metadata": {
            "diagnostics": {"/work/a": [{"severity": 1}], "/work/b": []},
            "other": 3,
        }
    }
    assert run_hook(tool, {"filePath": "a"}, result)["metadata"] == {
        "diagnostics": {"/work/a": [{"severity": 1}]},
        "other": 3,
    }
    assert run_hook(tool, {}, {"metadata": {"diagnostics": None}})["metadata"] == {
        "diagnostics": {},
        "devlegateDiagnosticsTruncated": True,
    }
    assert run_hook(tool, {}, {"metadata": None}) == {"metadata": None}
    assert run_hook("devlegate_report", {}, result) == result


def test_redundant_deletion_metadata_through_real_supervisor(tmp_path):
    # The earlier LSP witness has large diagnostics but tiny patches. This
    # incident has empty diagnostics and two full copies of five deleted files.
    patch = "--- old\n+++ new\n@@ -1,2000 +0,0 @@\n" + ("-é" + "x" * 80 + "\n") * 2000
    files = [{"filePath": f"/work/temporary{i}.py", "relativePath": f"temporary{i}.py",
              "type": "delete", "patch": patch, "additions": 0, "deletions": 2000}
             for i in range(5)]
    original = {"title": "delete five files", "output": "Success. Deleted five files.",
                "metadata": {"diff": patch * 5, "files": files, "diagnostics": {},
                             "truncated": False}}
    args = {"patchText": "*** Begin Patch\n" + "".join(
        f"*** Delete File: temporary{i}.py\n" for i in range(5)) + "*** End Patch"}
    def frame(result):
        return (json.dumps({
            "type": "tool_use", "sessionID": "ses_d3388ce2dffezRVio9uoDFvtGo",
            "part": {"type": "tool", "tool": "apply_patch", "callID": "call1",
                     "state": {"status": "completed", "input": args, **result}},
        }, ensure_ascii=False) + "\n").encode()
    assert len(frame(original)) > 1048576
    # Negative control: same real path and report, with the old unfiltered event.
    old = run_jsonl_worker(tmp_path, frame(original) + report())
    assert old.process_returncode == 0 and old.egress_ok
    assert old.transport_error == "stdout event exceeds maximum size"
    filtered = run_hook("apply_patch", args, original)
    assert byte_size({"input": args, **filtered}) <= 768 * 1024
    assert len(frame(filtered)) < 1048576
    assert filtered["output"] == original["output"]
    assert filtered["title"] == original["title"]
    metadata = filtered["metadata"]
    assert metadata["diagnostics"] == {} and metadata["truncated"] is False
    assert metadata["diff"] == ""
    assert metadata["files"] == [{**file, "patch": ""} for file in files]
    assert metadata["devlegateMetadataOmitted"] == {
        "serializedBytes": byte_size(patch * 5) + 5 * byte_size(patch),
        "fields": ["diff", "files[].patch"],
    }
    actual = run_jsonl_worker(tmp_path, frame(filtered) + report())
    assert actual.process_returncode == 0 and actual.transport_ok and actual.egress_ok
    assert actual.observation.session_id == "ses_d3388ce2dffezRVio9uoDFvtGo"
    print("deletion JSONL bytes before/after:",
          len(frame(original)), len(frame(filtered)))
    essential = {**filtered, "output": "essential-output" * 100000}
    refused = run_jsonl_worker(tmp_path, frame(essential) + report())
    assert refused.process_returncode == 0 and refused.egress_ok
    assert refused.transport_error == "stdout event exceeds maximum size"


def test_edit_patch_budget_and_essential_refusal():
    small = {"output": "unchanged", "metadata": {
        "diff": "small", "filediff": {"file": "/work/a", "patch": "small",
                                     "additions": 3, "deletions": 2}}}
    assert run_hook("edit", {"filePath": "/work/a"}, small) == small
    large = json.loads(json.dumps(small))
    large["metadata"]["diff"] = large["metadata"]["filediff"]["patch"] = "é" * 300000
    result = run_hook("edit", {"filePath": "/work/a"}, large)
    assert result["metadata"]["diff"] == result["metadata"]["filediff"]["patch"] == ""
    assert result["metadata"]["filediff"]["additions"] == 3
    assert result["metadata"]["filediff"]["deletions"] == 2
    reserved = {"output": "recorded", "metadata": {"report": "x" * 1048576}}
    assert run_hook("devlegate_report", {}, reserved) == reserved
    for field in ("output", "unknown"):
        essential = {"output": "keep", "metadata": {"diagnostics": {}}}
        if field == "output":
            essential["output"] = "essential-secret" * 100000
        else:
            essential["metadata"][field] = "essential-secret" * 100000
        with pytest.raises(subprocess.CalledProcessError) as caught:
            run_hook("write", {"filePath": "/work/a"}, essential)
        assert "essential payload exceeds byte budget" in caught.value.stderr
        assert "essential-secret" not in caught.value.stderr


# The genuine high-volume LSP-to-JSONL acceptance check is deliberately excluded
# from GitHub Actions: external OpenCode and LSP orchestration require substantial
# setup and runtime, so it is performed locally. The hook unit tests run in CI.
@pytest.mark.skipif(
    not os.environ.get("DEVLEGATE_LIVE_OPENCODE"),
    reason=("requires DEVLEGATE_LIVE_OPENCODE=1 and installed OpenCode "
            "(local HTTP fixture)"),
)
@pytest.mark.parametrize("mode", [
    "success", "retry", "terminal", "large_patch", "connectivity", "continuation",
])
def test_live_opencode_loads_hook(tmp_path, mode):
    model = "gpt-fixture" if mode == "large_patch" else "test"
    config_dir = tmp_path / "worker-config"
    plugins = config_dir / "fixture-plugins"
    plugins.mkdir(parents=True)
    (plugins / "z-diagnostics.js").write_bytes(PLUGIN.read_bytes())
    if mode == "large_patch":
        for i in range(5):
            (tmp_path / f"temporary{i}.py").write_text(("# é" + "x" * 80 + "\n") * 2000)

    # Explicit ordering puts the test injector before the production plugin.
    class Handler(BaseHTTPRequestHandler):
        calls = 0
        requests = []
        failures = 0
        resumed = False

        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            Handler.requests.append(request)
            if (request.get("tools") and mode == "continuation"
                    and Handler.calls and not Handler.resumed):
                Handler.failures += 1
                body = b'{"error":{"message":"inert transient outage"}}'
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.send_header("retry-after-ms", "1")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if request.get("tools") and mode == "connectivity":
                Handler.failures += 1
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            if (request.get("tools") and mode in {"retry", "terminal"}
                    and (mode == "terminal" or not Handler.failures)):
                Handler.failures += 1
                body = json.dumps({"error": {
                    "type": "usage_limit_reached", "message": "inert fixture limit",
                    "limit_window_minutes": 300, "resets_at": 1798587726,
                    "resets_in_seconds": 5526,
                }}).encode()
                self.send_response(429)
                self.send_header("Content-Type", "application/json")
                self.send_header("retry-after-ms", "1")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if request.get("tools"):
                Handler.calls += 1
            delta = (
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call1",
                            "type": "function",
                            "function": {
                                "name": "write",
                                "arguments": json.dumps(
                                    {
                                        "filePath": str(tmp_path / "hello.py"),
                                        "content": 'value: int = "wrong"\n',
                                    }
                                ),
                            },
                        }
                    ]
                }
                if Handler.calls == 1 and request.get("tools")
                else {"content": "done"}
            )
            if mode == "large_patch" and "tool_calls" in delta:
                delta["tool_calls"][0]["function"] = {
                    "name": "apply_patch", "arguments": json.dumps({"patchText":
                        "*** Begin Patch\n" + "".join(
                            f"*** Delete File: {tmp_path}/temporary{i}.py\n"
                            for i in range(5)
                        ) + "*** End Patch"}),
                }
            if (mode == "continuation" and Handler.resumed
                    and Handler.calls == 2 and request.get("tools")):
                delta = {"tool_calls": [{
                    "index": 0, "id": "call-current-report", "type": "function",
                    "function": {"name": "devlegate_report", "arguments": json.dumps({
                        "outcome": "completed", "summary": "inert exact session",
                        "remaining": [], "questions": [],
                    })},
                }]}
            chunk = {
                "id": "test",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "test",
                "choices": [
                    {
                        "index": 0,
                        "delta": delta,
                        "finish_reason": "tool_calls"
                        if "tool_calls" in delta
                        else "stop",
                    }
                ],
            }
            body = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            values = list(diagnostics().values())
            snapshot = {str(tmp_path / "hello.py"): values[0]}
            snapshot.update(
                {str(tmp_path / f"other{i}"): v for i, v in enumerate(values[1:])}
            )
            body = json.dumps(snapshot).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (plugins / "a-inject.js").write_text(f"""export default async () => ({{
      'tool.execute.after': async (input, result) => {{
        if (input.tool !== 'write') return;
        result.metadata.diagnostics = await (await fetch('http://127.0.0.1:{server.server_port}/')).json();
      }}
    }})""")
    config = {
        "$schema": "https://opencode.ai/config.json",
        "enabled_providers": ["test"],
        "small_model": f"test/{model}",
        "plugin": [
            (plugins / "a-inject.js").as_uri(),
            (plugins / "z-diagnostics.js").as_uri(),
        ],
        "provider": {
            "test": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "test",
                "options": {"baseURL": f"http://127.0.0.1:{server.server_port}/v1"},
                "models": {model: {"name": model}},
            }
        },
    }
    if os.environ.get("DEVLEGATE_LSP_BIN"):
        config["lsp"] = {
            "test-lsp": {
                "command": [os.environ["DEVLEGATE_LSP_BIN"], "--stdio"],
                "extensions": [".py"],
            }
        }
    env = {
        **os.environ,
        "OPENCODE_CONFIG_DIR": str(config_dir),
        "OPENCODE_CONFIG_CONTENT": json.dumps(config),
    }
    events = []
    result = _run_opencode(
        [
            "opencode",
            "run",
            "--dir",
            str(tmp_path),
            "--format",
            "json",
            "--model",
            f"test/{model}",
        ],
        "Use the write tool to create hello.py. Then stop.",
        cwd=tmp_path,
        env=env,
        event_handler=events.append,
        show_worker_output=False,
    )
    if mode == "continuation":
        try:
            assert result.process_returncode == 1 and result.transport_ok
            assert result.observation.last_error.terminal is True
            assert result.observation.last_error.status_code == 503
            session = result.observation.session_id
            assert session and (tmp_path / "hello.py").is_file()
            Handler.resumed = True
            current = []
            parser = WorkerEgressParser()
            adapter = OpenCodeAdapter("opencode", f"test/{model}", "")
            with adapter.prepare(tmp_path, session_id=session) as prepared:
                # The adapter stages fresh production tools and compaction policy;
                # the fixture contributes only the isolated loopback provider.
                continued_config = {**config, **json.loads(
                    prepared.environment["OPENCODE_CONFIG_CONTENT"],
                )}
                continued = _run_opencode(
                    prepared.command, "Finish with devlegate_report exactly once.",
                    cwd=tmp_path, env={**prepared.environment,
                        "OPENCODE_CONFIG_CONTENT": json.dumps(continued_config)},
                    expected_session=session,
                    event_handler=lambda event: (
                        current.append(event), parser.consume(event),
                    ),
                    show_worker_output=False,
                )
            assert continued.process_returncode == 0 and continued.transport_ok
            assert continued.observation.session_id == session
            assert parser.finish()[1] is None
            assert parser.claim.outcome == "completed"
            assert parser.report_invoked
            old_ids = {event.get("part", {}).get("id") for event in events} - {None}
            new_ids = {event.get("part", {}).get("id") for event in current} - {None}
            assert old_ids and new_ids and old_ids.isdisjoint(new_ids)
            assert sum(event.get("part", {}).get("tool") == "devlegate_report"
                       for event in current) == 1
            assert all(event.get("sessionID") == session for event in current)
            calls_before_missing = len(Handler.requests)
            with adapter.prepare(
                tmp_path, session_id="ses_missing_fixture_only",
            ) as prepared:
                missing = _run_opencode(
                    prepared.command, "This exact missing session must refuse.",
                    cwd=tmp_path, env={**prepared.environment,
                        "OPENCODE_CONFIG_CONTENT": json.dumps({**config, **json.loads(
                            prepared.environment["OPENCODE_CONFIG_CONTENT"],
                        )})},
                    expected_session="ses_missing_fixture_only",
                    show_worker_output=False,
                )
            assert missing.process_returncode != 0
            assert missing.observation.session_id is None
            assert len(Handler.requests) == calls_before_missing
            return
        finally:
            server.shutdown()
            server.server_close()
    server.shutdown()
    server.server_close()
    if mode in {"terminal", "connectivity"}:
        assert result.process_returncode == 1
        assert result.transport_ok, result.transport_error
        error = result.observation.last_error
        assert error is not None and error.terminal is True
        assert error.identity.session_id == events[-1]["sessionID"]
        if mode == "connectivity":
            assert Handler.failures > 1
            print("connectivity CLI error:", json.dumps(events[-1]))
            assert error.name == "APIError"
            assert error.status_code is None
            assert error.retryable is True
            return
        assert error.status_code == 429
        assert error.retryable is True
        assert error.retry_after_ms == 1
        assert error.response_error_type == "usage_limit_reached"
        assert (error.limit_window_minutes, error.resets_at,
                error.resets_in_seconds) == (300, 1798587726, 5526)
        print("terminal CLI error:", json.dumps(events[-1]))
        return
    assert result.process_returncode == 0
    assert result.transport_ok, result.transport_error
    assert result.observation.session_id == events[0]["sessionID"]
    assert result.observation.last_error is None
    if mode == "retry":
        assert Handler.failures == 1
        assert not any(event["type"] == "error" for event in events)
    if mode == "large_patch":
        patches = [event["part"]["state"] for event in events
                   if event["type"] == "tool_use"
                   and event["part"]["tool"] == "apply_patch"]
        assert len(patches) == 1 and patches[0]["status"] == "completed"
        metadata = patches[0]["metadata"]
        assert metadata["devlegateMetadataOmitted"]["serializedBytes"] > 1048576
        assert metadata["diff"] == ""
        assert len(metadata["files"]) == 5
        assert all(file["type"] == "delete" and file["patch"] == "" and
                   file["additions"] == 0 and file["deletions"] == 2001
                   for file in metadata["files"])
        assert all(not (tmp_path / f"temporary{i}.py").exists() for i in range(5))
        assert all(byte_size(event) < 1048576 for event in events)
        print("live filtered deletion event bytes:",
              max(byte_size(event) for event in events))
        return
    writes = [
        event["part"]
        for event in events
        if event.get("type") == "tool_use"
        and event.get("part", {}).get("tool") == "write"
    ]
    assert writes
    filtered = writes[-1]["state"]["metadata"]["diagnostics"]
    assert writes[-1]["state"]["metadata"]["devlegateDiagnosticsTruncated"]
    assert set(filtered) == {str(tmp_path / "hello.py")}
    assert byte_size(filtered) <= 65536
    assert all(byte_size(event) < 1048576 for event in events)
    print(
        "synthetic snapshot bytes:",
        byte_size(diagnostics()),
        "filtered bytes:",
        byte_size(filtered),
        "largest JSONL event bytes:",
        max(byte_size(event) for event in events),
    )
    if os.environ.get("DEVLEGATE_LSP_BIN"):
        assert "LSP errors detected" in writes[-1]["state"]["output"]
        assert "LSP errors detected" in json.dumps(Handler.requests)
