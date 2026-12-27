# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Optional, bounded source navigation. Never imports the inspected project."""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import platform
import re
import stat
import sys
import time
import tokenize
from pathlib import Path

SCHEMA = "devlegate.source-query.v1"
BACKENDS = {
    "python": {"name": "stdlib.ast", "version": platform.python_version()},
    "json": {"name": "stdlib.json", "version": platform.python_version()},
}
CAPABILITIES = {
    "python": {
        "outline": "definitions", "find_symbol": "definitions",
        "source": "exact", "references": "lexical-only",
        "callers": "lexical-only", "callees": "lexical-only",
        "dependencies": "import-syntax-only", "diagnostics": "syntax-only",
        "changed_symbols": "unsupported", "resolved_reference": "unsupported",
    },
    "json": {
        "outline": "top-level-properties", "find_symbol": "top-level-properties",
        "source": "exact", "references": "unsupported", "callers": "unsupported",
        "callees": "unsupported", "dependencies": "unsupported",
        "diagnostics": "syntax-only", "changed_symbols": "unsupported",
        "resolved_reference": "unsupported",
    },
}
EXCLUDED = {
    "vendor", "_vendor", "node_modules", "__pycache__", "build", "dist",
    "credentials", "secrets", "cache", "venv",
}
CONFIGS = {"pyproject.toml", "pyrightconfig.json", "tsconfig.json", "setup.cfg"}
MAX_FILE = 1_000_000
MAX_TOTAL = 32_000_000
MAX_FILES = 4000
MAX_ENTRIES = 30_000
MAX_OUTPUT = 65_536
MAX_RECORDS = 50_000


class Refused(ValueError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def allowed(name: str) -> bool:
    lower = name.lower()
    return not (
        name.startswith(".") or lower in EXCLUDED
        or any(word in lower for word in ("secret", "credential", "token", "password"))
    )


def relative(path: str) -> str:
    parts = path.split("/")
    if not path or any(p in {"", ".", ".."} or not allowed(p) for p in parts):
        raise Refused("path must be canonical, relative and within source scope")
    return path


class Snapshot:
    """Descriptor-relative reads forbid symlinks even during directory replacement."""

    def __init__(self, root: Path):
        self.root = root.absolute()
        self.files: dict[str, dict] = {}
        self.issues: list[dict] = []
        self.entries = 0
        self.total = 0
        self.deadline = time.monotonic() + 10
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self.walk(fd, "", 0)
        finally:
            os.close(fd)
        identity = {
            "root": str(self.root), "python": sys.version,
            "executable": sys.executable, "schema": SCHEMA,
            "scope": sorted(EXCLUDED),
            "files": {p: f["hash"] for p, f in sorted(self.files.items())},
            "issues": self.issues,
        }
        self.generation = digest(json.dumps(identity, sort_keys=True).encode())

    def walk(self, fd: int, prefix: str, depth: int) -> None:
        if depth > 32:
            self.issues.append({"path": prefix, "status": "depth-limit"})
            return
        # scandir iteration itself is bounded, before sorting or allocating all names.
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                self.entries += 1
                if self.entries > MAX_ENTRIES or time.monotonic() > self.deadline:
                    raise Refused("snapshot entry/time budget exceeded; narrow root")
                if allowed(entry.name):
                    names.append(entry.name)
        for name in sorted(names):
            path = prefix + name
            child = None
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    self.issues.append({"path": path, "status": "symlink-refused"})
                    continue
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(
                        name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd
                    )
                    self.walk(child, path + "/", depth + 1)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                suffix = Path(name).suffix
                if suffix not in {".py", ".json"} and name not in CONFIGS:
                    continue
                if len(self.files) >= MAX_FILES:
                    raise Refused("snapshot file budget exceeded; narrow root")
                child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                dir_fd=fd)
                before = os.fstat(child)
                if not stat.S_ISREG(before.st_mode):
                    raise Refused("source changed kind during read")
                if before.st_size > MAX_FILE:
                    self.issues.append({"path": path, "status": "file-too-large"})
                    continue
                chunks = []
                size = 0
                while chunk := os.read(child, min(65536, MAX_FILE + 1 - size)):
                    size += len(chunk)
                    if size > MAX_FILE:
                        raise Refused("source grew past file budget")
                    chunks.append(chunk)
                data = b"".join(chunks)
                after = os.fstat(child)
                if (before.st_mtime_ns, before.st_size, before.st_ino) != (
                    after.st_mtime_ns, after.st_size, after.st_ino
                ):
                    raise Refused("source changed during read")
                self.total += len(data)
                if self.total > MAX_TOTAL:
                    raise Refused("snapshot byte budget exceeded; narrow root")
                language = {".py": "python", ".json": "json"}.get(suffix)
                try:
                    encoding = (tokenize.detect_encoding(io.BytesIO(data).readline)[0]
                                if language == "python" else "utf-8")
                    text = data.decode(encoding)
                except (UnicodeError, SyntaxError) as error:
                    self.issues.append({"path": path, "status": "encoding-error",
                                        "message": str(error)[:200]})
                    text = None
                self.files[path] = {"hash": digest(data), "text": text,
                                    "language": language, "bytes": len(data)}
            except OSError:
                self.issues.append({"path": path, "status": "unavailable"})
            finally:
                if child is not None:
                    os.close(child)


def point(text: str, offset: int) -> list[int]:
    breaks = list(re.compile(r"\r\n|\r|\n").finditer(text, 0, offset))
    return [len(breaks), offset - breaks[-1].end() if breaks else offset]


def source_lines(text: str) -> list[str]:
    # str.splitlines also splits form feeds and Unicode separators inside literals;
    # those are not physical Python/JSON line endings.
    return re.findall(r"[^\r\n]*(?:\r\n|\r|\n|$)", text)[:-1]


def ast_span(node: ast.AST, lines: list[str]) -> dict:
    def convert(line: int, byte: int) -> list[int]:
        return [line - 1, len(lines[line - 1].encode("utf-8")[:byte].decode("utf-8"))]
    return {
        "start": convert(node.lineno, node.col_offset),
        "end": convert(node.end_lineno, node.end_col_offset),
    }


def record(path: str, file: dict, **fields) -> dict:
    language = file["language"]
    return {"language": language, "path": path, "content_hash": file["hash"],
            "backend": BACKENDS[language], "local": None, "qualified": None,
            "kind": "edge" if "edge" in fields else "file",
            "signature": None, "metadata": {}, **fields}


def python_records(path: str, file: dict) -> tuple[list[dict], list[dict]]:
    text = file["text"]
    deadline = time.monotonic() + 5
    try:
        tree = ast.parse(text, filename=path)
    except (SyntaxError, ValueError, RecursionError) as error:
        diagnostic = {"status": "invalid", "message": str(error)[:300],
                      "partial_cst": "unavailable"}
        if isinstance(error, SyntaxError):
            diagnostic["span"] = {
                "start": [max(0, (error.lineno or 1) - 1),
                          max(0, (error.offset or 1) - 1)],
                "end": [max(0, (error.end_lineno or error.lineno or 1) - 1),
                        max(0, (error.end_offset or error.offset or 1) - 1)],
            }
        return [], [record(path, file, **diagnostic)]
    rows = []
    lines = source_lines(text)

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope = []

        def visit(self, node):
            if len(rows) >= MAX_RECORDS or time.monotonic() > deadline:
                raise Refused("analysis record/time budget exceeded; narrow path")
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qualified = ".".join([*self.scope, node.name])
                rows.append(record(
                    path, file, local=node.name, qualified=qualified,
                    kind="class" if isinstance(node, ast.ClassDef) else "function",
                    span=ast_span(node, lines), signature=None,
                    metadata={"async": isinstance(node, ast.AsyncFunctionDef)},
                    confidence="syntactic", provenance="definition",
                ))
                # Decorators/defaults execute in an outer scope, so do not ascribe
                # them to the function body. Lexical ownership is all we promise.
                for field in ("decorator_list", "bases", "keywords", "args", "returns"):
                    value = getattr(node, field, None)
                    for child in value if isinstance(value, list) else [value]:
                        if isinstance(child, ast.AST):
                            self.visit(child)
                self.scope.append(node.name)
                for child in node.body:
                    self.visit(child)
                self.scope.pop()
                return
            fields = None
            if isinstance(node, ast.Call):
                fields = {"edge": "lexical_call_site", "local": ast.unparse(node.func),
                          "caller": ".".join(self.scope) or "<module>",
                          "target": None}
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                fields = {"edge": "lexical_reference", "local": node.id}
            elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                fields = {"edge": "lexical_reference", "local": node.attr}
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                fields = {"edge": "import", "local": ast.unparse(node),
                          "target": None}
            if fields is not None:
                rows.append(record(path, file, **fields, span=ast_span(node, lines),
                                   confidence="syntactic", provenance="stdlib.ast"))
            self.generic_visit(node)

    try:
        Visitor().visit(tree)
    except RecursionError:
        return [], [record(path, file, status="partial", message="AST depth limit")]
    return rows, []


def json_records(path: str, file: dict) -> tuple[list[dict], list[dict]]:
    text = file["text"]
    deadline = time.monotonic() + 5
    decoder = json.JSONDecoder()
    try:
        value = decoder.decode(text)
        rows = [record(path, file, local="", qualified="", kind="document",
                       span={"start": [0, 0], "end": point(text, len(text))},
                       signature=None, metadata={}, confidence="syntactic",
                       provenance="json-document")]
        if isinstance(value, dict):
            offset = text.index("{") + 1
            while True:
                if len(rows) >= MAX_RECORDS or time.monotonic() > deadline:
                    raise Refused("analysis record/time budget exceeded; narrow path")
                while offset < len(text) and text[offset].isspace():
                    offset += 1
                if text[offset] == "}":
                    break
                start = offset
                key, offset = decoder.raw_decode(text, offset)
                while text[offset].isspace() or text[offset] == ":":
                    offset += 1
                _, offset = decoder.raw_decode(text, offset)
                rows.append(record(
                    path, file, local=key,
                    qualified="/" + key.replace("~", "~0").replace("/", "~1"),
                    kind="property", span={"start": point(text, start),
                                           "end": point(text, offset)},
                    signature=None, metadata={}, confidence="syntactic",
                    provenance="json-top-level-property",
                ))
                while text[offset].isspace():
                    offset += 1
                if text[offset] == "}":
                    break
                offset += 1
        return rows, []
    except Refused:
        raise
    except (ValueError, RecursionError) as error:
        diagnostic = {"status": "invalid", "message": str(error)[:300],
                      "partial_cst": "unavailable"}
        if isinstance(error, json.JSONDecodeError):
            diagnostic["span"] = {"start": point(text, error.pos),
                                  "end": point(text, error.pos)}
        return [], [record(path, file, **diagnostic)]


def exact_source(text: str, span: dict) -> str:
    lines = source_lines(text)
    def offset(pos):
        line, column = pos
        if line < 0 or line > len(lines) or column < 0:
            raise Refused("invalid source span")
        if line == len(lines):
            if column != 0:
                raise Refused("invalid end-of-file column")
        elif column > len(lines[line].rstrip("\r\n")):
            raise Refused("column outside line")
        return sum(map(len, lines[:line])) + column
    start, end = offset(span["start"]), offset(span["end"])
    if start > end or end - start > 16384:
        raise Refused("source span reversed or exceeds 16384 characters")
    return text[start:end]


def query(root: Path, operation: str, *, path: str | None = None,
          name: str = "", offset: int = 0, limit: int = 30,
          span: dict | None = None) -> dict:
    if not 1 <= limit <= 100 or not 0 <= offset <= 100000 or len(name) > 200:
        raise Refused("query bounds exceeded")
    if path is not None:
        relative(path)
    snapshot = Snapshot(root)
    if path is not None and path not in snapshot.files:
        raise Refused("path unavailable, excluded, unsupported or symlink")
    files = {p: f for p, f in snapshot.files.items()
             if (path is None or path == p) and f["language"] is not None}
    rows, diagnostics, unsupported = [], [], []
    for p, file in sorted(files.items()):
        if time.monotonic() > snapshot.deadline:
            raise Refused("analysis time budget exceeded; narrow root")
        language = file["language"]
        if operation == "project_tree":
            rows.append(record(p, file, bytes=file["bytes"]))
            continue
        if CAPABILITIES[language].get(operation, "unsupported") == "unsupported":
            unsupported.append({"path": p, "language": language,
                                "capability": operation, "status": "unsupported"})
            continue
        if file["text"] is None:
            continue
        if operation == "source" and span is not None:
            rows.append(record(p, file, span=span,
                               text=exact_source(file["text"], span)))
            continue
        found, errors = (python_records(p, file) if language == "python"
                         else json_records(p, file))
        if time.monotonic() > snapshot.deadline:
            raise Refused("analysis time budget exceeded; narrow root")
        diagnostics.extend(errors)
        for row in found:
            edge = row.get("edge")
            match operation:
                case "outline" | "find_symbol" | "source":
                    include = row["qualified"] is not None and (
                        not name or (row["qualified"] == name if operation == "source"
                                     else name in row["qualified"]))
                case "references":
                    include = edge == "lexical_reference" and row["local"] == name
                case "callers":
                    include = edge == "lexical_call_site" and row["local"] == name
                case "callees":
                    include = edge == "lexical_call_site" and row["caller"] == name
                case "dependencies":
                    include = edge == "import"
                case _:
                    include = False
            if include:
                if operation == "source":
                    row["text"] = exact_source(file["text"], row["span"])
                rows.append(row)
                if len(rows) > MAX_RECORDS:
                    raise Refused("result budget exceeded; narrow path")
    if operation == "diagnostics":
        rows = diagnostics
    rows.sort(key=lambda r: (r["path"], r.get("span", {}).get("start", []),
                             r.get("qualified") or r.get("local") or ""))
    # Re-observe contents and membership, including config, additions and deletes.
    current = Snapshot(root)
    changed = current.generation != snapshot.generation
    status = "changed-during-query" if changed else (
        "partial" if diagnostics or snapshot.issues or unsupported else "complete"
    )
    if not changed and operation != "project_tree" and all(
        caps.get(operation, "unsupported") == "unsupported"
        for caps in CAPABILITIES.values()
    ):
        status = "unsupported"
    if operation in {"references", "callers", "callees", "dependencies"}:
        status = "partial" if not changed else status
    selected = rows[offset:offset + limit]
    response = {
        "schema": SCHEMA, "operation": operation,
        "generation": snapshot.generation, "status": status,
        "consistency": "content sampled twice; not an atomic filesystem snapshot",
        "coordinates": "zero-based Unicode code points; half-open; original newlines",
        "capabilities": CAPABILITIES, "items": selected,
        "next_offset": offset + len(selected) if offset + len(selected) < len(rows)
        else None,
        "total_items": len(rows), "diagnostics": diagnostics[:20],
        "unsupported": unsupported[:20], "issues": snapshot.issues[:20],
        "issue_count": len(snapshot.issues), "unsupported_count": len(unsupported),
        "diagnostic_count": len(diagnostics),
        "analysis": "syntactic; semantic analysis not requested/available",
    }
    while len(json.dumps(response, ensure_ascii=True).encode()) > MAX_OUTPUT:
        if not selected:
            raise Refused("response metadata exceeds output budget; narrow root")
        selected.pop()
        response["next_offset"] = offset + len(selected)
    if rows and not selected and offset < len(rows):
        raise Refused("item exceeds output budget; request a smaller source span")
    return response


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=[
        "project_tree", "outline", "find_symbol", "source", "references",
        "callers", "callees", "dependencies", "diagnostics", "changed_symbols",
    ])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--path")
    parser.add_argument("--name", default="")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--span", type=int, nargs=4, metavar=("SL", "SC", "EL", "EC"))
    args = parser.parse_args()
    try:
        if args.operation == "source" and (not args.path or
                                           not (args.name or args.span)):
            raise Refused("source requires --path and --name or --span")
        span = ({"start": args.span[:2], "end": args.span[2:]}
                if args.span else None)
        result = query(args.root, args.operation, path=args.path, name=args.name,
                       offset=args.offset, limit=args.limit, span=span)
    except (Refused, OSError) as error:
        print(json.dumps({"schema": SCHEMA, "status": "refused",
                          "message": str(error)}))
        return 2
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
