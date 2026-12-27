# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Offline source-query experiment; optional installed Pyright protocol probe."""

from __future__ import annotations

import argparse
import ast
import json
import os
import platform
import selectors
import shutil
import subprocess
import symtable
import sys
import tempfile
import time
from pathlib import Path

import source_query as query


def timed(function):
    start = time.perf_counter()
    result = function()
    return result, round((time.perf_counter() - start) * 1000, 3)


def encoded(value):
    return len(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode())


def parse_all(snapshot):
    files = nodes = failures = 0
    for path, file in snapshot.files.items():
        if file["language"] != "python" or file["text"] is None:
            continue
        files += 1
        try:
            tree = ast.parse(file["text"], filename=path)
            nodes += sum(1 for _ in ast.walk(tree))
        except (SyntaxError, ValueError, RecursionError):
            failures += 1
    return {"files": files, "ast_nodes": nodes, "failures": failures}


def symtables(snapshot):
    scopes = identifiers = failures = 0
    for path, file in snapshot.files.items():
        if file["language"] != "python" or file["text"] is None:
            continue
        try:
            pending = [symtable.symtable(file["text"], path, "exec")]
            while pending:
                scope = pending.pop()
                scopes += 1
                identifiers += len(scope.get_identifiers())
                pending.extend(scope.get_children())
        except (SyntaxError, ValueError, RecursionError):
            failures += 1
    return {"scopes": scopes, "identifiers": identifiers, "failures": failures}


def paired_navigation():
    """Identical task: locate the definition, exact source and direct consumers.

    Counts are deterministic emulated tool calls, not model sessions. The text
    route uses glob/read/grep-equivalent operations over the same source scope.
    """
    with tempfile.TemporaryDirectory(prefix="source-query-pair-") as temp:
        root = Path(temp)
        sources = {
            "library.py": "def target(value):\n    return value + 1\n",
            "consumer.py": "from library import target\n"
                           "def use():\n    return target(2)\n",
            "dynamic.py": "from library import target as alias\n"
                          "def indirect():\n    return alias(3)\n",
            "noise.py": '# target(4) is documentation\nnote = "target(5)"\n',
            "interface.json": '{"name": "target"}\n',
        }
        for path, text in sources.items():
            (root / path).write_text(text)

        def text_route():
            listing = sorted(sources)
            matches = [{"path": path, "line": i + 1, "text": line}
                       for path, text in sorted(sources.items())
                       for i, line in enumerate(text.splitlines()) if "target" in line]
            source = (root / "library.py").read_text()
            return {"glob": listing, "grep": matches, "read": source}

        text, text_ms = timed(text_route)

        def structural_route():
            return [query.query(root, "find_symbol", name="target"),
                    query.query(root, "source", path="library.py", name="target"),
                    query.query(root, "callers", name="target")]

        structural, structural_ms = timed(structural_route)
        return {
            "task": "definition, exact source, direct consumers of target",
            "text": {"calls": {"glob": 1, "grep": 1, "read": 1, "structural": 0},
                     "returned_bytes": encoded(text), "elapsed_ms": text_ms,
                     "candidate_lines": len(text["grep"]),
                     "direct_consumer_recoverable": True,
                     "alias_requires_followup": True},
            "structural": {
                "calls": {"glob": 0, "grep": 0, "read": 0, "structural": 3},
                "returned_bytes": sum(encoded(r) for r in structural),
                "elapsed_ms": structural_ms,
                "direct_consumers": [r["caller"] for r in structural[2]["items"]],
                "missed_semantic_consumer": "dynamic.py:indirect (alias)",
                "status": structural[2]["status"],
            },
            "accuracy": "Both recover use; neither establishes exhaustive semantic "
                        "consumers without following the alias. Text includes "
                        "comments, strings and JSON; structural calls exclude these.",
            "sessions": {"provider": None, "model": None, "variant": None,
                         "tokens": None, "cache_tokens": None,
                         "reason": "deterministic offline fixture; no model requests"},
        }


def lsp_probe():
    binary = shutil.which("pyright-langserver")
    if binary is None:
        return {"status": "unavailable", "backend": "pyright-langserver"}
    with tempfile.TemporaryDirectory(prefix="source-query-lsp-") as temp:
        root = Path(temp)
        path = root / "sample.py"
        text = ("def target(x: int) -> int:\n    return x\n\n"
                "def use():\n    return target(1)\n")
        path.write_text(text)
        (root / "pyrightconfig.json").write_text(json.dumps({
            "include": ["sample.py"], "typeCheckingMode": "basic",
            "pythonVersion": f"{sys.version_info.major}.{sys.version_info.minor}",
        }))
        # No inherited provider credentials, user config or target project modules.
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": temp,
               "XDG_CACHE_HOME": temp, "LANG": "C.UTF-8"}
        process = subprocess.Popen(
            [binary, "--stdio"], cwd=root, env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        assert process.stdin is not None and process.stdout is not None
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        buffer = bytearray()
        notices = []
        received = 0

        def send(message):
            body = json.dumps({"jsonrpc": "2.0", **message}).encode()
            process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            process.stdin.flush()

        def response(request_id):
            nonlocal received
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                while b"\r\n\r\n" in buffer:
                    header, body = buffer.split(b"\r\n\r\n", 1)
                    headers = dict(line.split(":", 1)
                                   for line in header.decode().split("\r\n"))
                    length = int(headers["Content-Length"].strip())
                    if length > 2_000_000:
                        raise ValueError("LSP response budget exceeded")
                    if len(body) < length:
                        break
                    message = json.loads(body[:length])
                    del buffer[:len(header) + 4 + length]
                    if message.get("id") == request_id and "method" not in message:
                        return message
                    if "id" in message and "method" in message:
                        params = message.get("params", {})
                        result = ([{} for _ in params.get("items", [])]
                                  if message["method"] == "workspace/configuration"
                                  else None)
                        send({"id": message["id"], "result": result})
                    elif message.get("method") == "textDocument/publishDiagnostics":
                        params = message["params"]
                        notices.append({"version": params.get("version"),
                                        "count": len(params.get("diagnostics", []))})
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    raise ValueError("LSP closed stdout")
                received += len(chunk)
                if received > 2_000_000:
                    raise ValueError("LSP session budget exceeded")
                buffer.extend(chunk)
            raise TimeoutError("LSP response timeout")

        try:
            send({"id": 1, "method": "initialize", "params": {
                "processId": os.getpid(), "rootUri": root.as_uri(),
                "workspaceFolders": [{"uri": root.as_uri(), "name": "inert"}],
                "capabilities": {"general": {"positionEncodings": ["utf-16"]}},
            }})
            initialized, init_ms = timed(lambda: response(1))
            capabilities = initialized.get("result", {}).get("capabilities", {})
            if not all(capabilities.get(key) for key in (
                "documentSymbolProvider", "referencesProvider"
            )):
                return {"status": "unsupported", "capabilities": capabilities}
            send({"method": "initialized", "params": {}})
            send({"method": "textDocument/didOpen", "params": {"textDocument": {
                "uri": path.as_uri(), "languageId": "python", "version": 1,
                "text": text,
            }}})
            send({"id": 2, "method": "textDocument/documentSymbol", "params": {
                "textDocument": {"uri": path.as_uri()},
            }})
            symbols, symbols_ms = timed(lambda: response(2))
            send({"id": 3, "method": "textDocument/references", "params": {
                "textDocument": {"uri": path.as_uri()},
                "position": {"line": 0, "character": 5},
                "context": {"includeDeclaration": False},
            }})
            references, refs_ms = timed(lambda: response(3))
            before_edit = list(notices)
            send({"method": "textDocument/didChange", "params": {
                "textDocument": {"uri": path.as_uri(), "version": 2},
                "contentChanges": [{"text": "def broken(:\n"}],
            }})
            send({"id": 4, "method": "textDocument/documentSymbol", "params": {
                "textDocument": {"uri": path.as_uri()},
            }})
            broken, broken_ms = timed(lambda: response(4))
            send({"id": 5, "method": "shutdown", "params": None})
            response(5)
            send({"method": "exit", "params": None})
            return {
                "status": "probed", "transport": "LSP stdio (no private APIs)",
                "server_info": initialized.get("result", {}).get("serverInfo"),
                "position_encoding": capabilities.get("positionEncoding", "utf-16"),
                "capabilities": {key: capabilities.get(key, False) for key in (
                    "documentSymbolProvider", "referencesProvider",
                    "definitionProvider",
                    "callHierarchyProvider", "workspaceSymbolProvider",
                    "diagnosticProvider", "textDocumentSync",
                )},
                "initialize_ms": init_ms,
                "first_symbols": {"ms": symbols_ms,
                                  "count": len(symbols.get("result") or []),
                                  "error": symbols.get("error")},
                "references": {"ms": refs_ms,
                               "count": len(references.get("result") or []),
                               "error": references.get("error")},
                "broken_symbols": {"ms": broken_ms,
                                   "count": len(broken.get("result") or []),
                                   "error": broken.get("error")},
                "diagnostics_before_edit": before_edit,
                "diagnostics_observed": notices,
                "freshness": "Document version sent; query response has no document "
                             "version/completeness receipt. No global-ready claim.",
            }
        except (OSError, ValueError, TimeoutError) as error:
            return {"status": "unavailable-or-partial", "message": str(error)}
        finally:
            selector.close()
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            process.stdin.close()
            process.stdout.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--module", default="src/devlegate/runtime.py")
    parser.add_argument("--lsp", action="store_true", help="probe installed Pyright")
    args = parser.parse_args()
    snapshot, scan_ms = timed(lambda: query.Snapshot(args.root))
    cold, cold_ms = timed(lambda: parse_all(snapshot))
    warm, warm_ms = timed(lambda: parse_all(snapshot))
    scope_result, scope_ms = timed(lambda: symtables(snapshot))
    navigation = []
    for _ in range(2):
        result, elapsed = timed(lambda: query.query(
            args.root, "outline", path=args.module, limit=10
        ))
        navigation.append({"ms": elapsed, "bytes": encoded(result),
                           "items": len(result["items"]),
                           "total_items": result["total_items"],
                           "status": result["status"]})
    file = snapshot.files[args.module]
    matches, grep_ms = timed(lambda: [
        {"line": n + 1, "text": line}
        for n, line in enumerate(file["text"].splitlines())
        if line.lstrip().startswith(("def ", "async def ", "class "))
    ])
    rg_result = {"status": "unavailable"}
    if binary := shutil.which("rg"):
        rg, rg_ms = timed(lambda: subprocess.run(
            [binary, "-n", "--no-heading", "-e", r"^\s*(async def |def |class )",
             "--"], input=file["text"].encode(), cwd=args.root,
            capture_output=True, timeout=10,
        ))
        rg_result = {"status": "measured", "ms": rg_ms,
                     "bytes": len(rg.stdout), "exit_code": rg.returncode}
    result = {
        "environment": {"python": platform.python_version(),
                        "executable": sys.executable, "platform": platform.system(),
                        "root": str(args.root.absolute()),
                        "generation": snapshot.generation},
        "scan": {"ms": scan_ms, "bytes": snapshot.total,
                 "files": len(snapshot.files), "issues": snapshot.issues[:20]},
        "full_parse": {"cold": {**cold, "ms": cold_ms},
                       "warm": {**warm, "ms": warm_ms},
                       "cache": "none; warm means repeat parse, OS pages may be warm"},
        "symtable": {**scope_result, "ms": scope_ms},
        "large_module": {"path": args.module, "bytes": file["bytes"],
                         "hash": file["hash"], "outline_cold_warm": navigation,
                         "text_search": {"ms": grep_ms, "bytes": encoded(matches),
                                         "matches": len(matches)},
                         "rg_subprocess": rg_result,
                         "full_text_bytes": len(file["text"].encode())},
        "paired_fixture": paired_navigation(),
    }
    if args.lsp:
        result["lsp"] = lsp_probe()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
