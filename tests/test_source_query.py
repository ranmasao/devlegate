# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "source_query", Path(__file__).parents[1] / "tools/source_query.py"
)
QUERY = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(QUERY)


@pytest.fixture
def mixed(tmp_path):
    # This would fail immediately if the backend imported its target.
    (tmp_path / "app.py").write_text(
        'raise RuntimeError("never execute")\n'
        'from library import run as invoke\n'
        'def target(x):\n    return x\n'
        'def consumer():\n    return target("雪")\n'
        'def indirect():\n    return invoke()\n', encoding="utf-8"
    )
    (tmp_path / "interface.json").write_text(
        '{"entry/point": "target", "languages": ["python", "json"]}\n'
    )
    return tmp_path


def test_mixed_boundary_exact_source_and_unsupported(mixed):
    result = QUERY.query(mixed, "outline")
    assert result["status"] == "complete"
    symbols = {(r["language"], r["qualified"], r["kind"]) for r in result["items"]}
    assert ("python", "consumer", "function") in symbols
    assert ("json", "/entry~1point", "property") in symbols
    source = QUERY.query(mixed, "source", path="app.py", name="consumer")
    assert source["items"][0]["text"] == 'def consumer():\n    return target("雪")'
    source = QUERY.query(mixed, "source", path="interface.json", name="/entry~1point")
    assert source["items"][0]["text"] == '"entry/point": "target"'
    calls = QUERY.query(mixed, "callers", name="target")
    assert calls["status"] == "partial"
    assert calls["items"][0]["caller"] == "consumer"
    assert calls["items"][0]["target"] is None
    assert calls["unsupported_count"] == 1
    assert calls["capabilities"]["python"]["resolved_reference"] == "unsupported"
    # The JSON spelling never creates a cross-language link.
    refs = QUERY.query(mixed, "references", name="target")
    assert [r["path"] for r in refs["items"]] == ["app.py"]
    unsupported = QUERY.query(mixed, "changed_symbols")
    assert unsupported["status"] == "unsupported"
    assert unsupported["unsupported_count"] == 2


def test_import_and_lexical_callee_scope(mixed):
    deps = QUERY.query(mixed, "dependencies", path="app.py")
    assert deps["items"][0]["edge"] == "import"
    assert deps["items"][0]["target"] is None
    callees = QUERY.query(mixed, "callees", path="app.py", name="indirect")
    assert [r["local"] for r in callees["items"]] == ["invoke"]


def test_dirty_add_delete_rename_and_config_invalidate(mixed):
    first = QUERY.query(mixed, "outline")
    (mixed / "app.py").write_text("def replacement(): pass\n")
    dirty = QUERY.query(mixed, "outline")
    assert first["generation"] != dirty["generation"]
    assert "consumer" not in [r["local"] for r in dirty["items"]]
    (mixed / "new.py").write_text("def added(): pass\n")
    added = QUERY.query(mixed, "outline")
    assert added["generation"] != dirty["generation"]
    (mixed / "new.py").rename(mixed / "renamed.py")
    renamed = QUERY.query(mixed, "outline")
    assert renamed["generation"] != added["generation"]
    assert "renamed.py" in [r["path"] for r in renamed["items"]]
    (mixed / "renamed.py").unlink()
    deleted = QUERY.query(mixed, "outline")
    assert deleted["generation"] != renamed["generation"]
    (mixed / "pyproject.toml").write_text('[tool.pyright]\npythonVersion = "3.12"\n')
    configured = QUERY.query(mixed, "outline")
    assert configured["generation"] != deleted["generation"]
    (mixed / "pyproject.toml").write_text('[tool.pyright]\npythonVersion = "3.13"\n')
    assert QUERY.query(mixed, "outline")["generation"] != configured["generation"]


def test_same_size_same_mtime_edits_are_hashed(tmp_path):
    path = tmp_path / "dirty.py"
    path.write_text("def before(): pass\n")
    before = path.stat()
    first = QUERY.query(tmp_path, "outline")
    path.write_text("def after_(): pass\n")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    result = QUERY.query(tmp_path, "outline")
    assert result["generation"] != first["generation"]
    assert result["items"][0]["qualified"] == "after_"


def test_broken_syntax_does_not_reuse_prior_tree(mixed):
    QUERY.query(mixed, "outline")
    (mixed / "app.py").write_text("def broken(:\n")
    result = QUERY.query(mixed, "outline")
    assert result["status"] == "partial"
    assert all(r["language"] == "json" for r in result["items"])
    diagnostic = result["diagnostics"][0]
    assert diagnostic["span"]["start"] == [0, 11]
    assert diagnostic["partial_cst"] == "unavailable"
    source = QUERY.query(mixed, "source", path="app.py",
                         span={"start": [0, 0], "end": [0, 12]})
    assert source["items"][0]["text"] == "def broken(:"


def test_unicode_crlf_and_encoding_conversion(tmp_path):
    path = tmp_path / "unicode.py"
    path.write_bytes('é = "雪"; result = print(é)\r\n'.encode())
    result = QUERY.query(tmp_path, "references", name="print")
    row = result["items"][0]
    assert row["span"] == {"start": [0, 18], "end": [0, 23]}
    source = QUERY.query(tmp_path, "source", path=path.name, span=row["span"])
    assert source["items"][0]["text"] == "print"
    path.write_bytes(b"# coding: latin-1\r\ndef caf\xe9(): pass\r\n")
    result = QUERY.query(tmp_path, "source", path=path.name, name="café")
    assert result["items"][0]["text"] == "def café(): pass"


def test_physical_line_endings_not_unicode_separators(tmp_path):
    (tmp_path / "lines.py").write_bytes(
        'note = "a\u2028b"; print(note)\rdef next_(): pass\r'.encode()
    )
    refs = QUERY.query(tmp_path, "references", name="print")
    source = QUERY.query(tmp_path, "source", path="lines.py",
                         span=refs["items"][0]["span"])
    assert source["items"][0]["text"] == "print"
    result = QUERY.query(tmp_path, "source", path="lines.py", name="next_")
    assert result["items"][0]["span"]["start"] == [1, 0]
    assert result["items"][0]["text"] == "def next_(): pass"
    (tmp_path / "lines.json").write_bytes(b'{\r"key": 1\r}\r')
    result = QUERY.query(tmp_path, "source", path="lines.json", name="/key")
    assert result["items"][0]["span"] == {"start": [1, 0], "end": [1, 8]}
    assert result["items"][0]["text"] == '"key": 1'


def test_symlink_and_outside_refusal_and_exclusions(mixed, tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside.py")
    outside.write_text("def outside(): pass\n")
    try:
        (mixed / "linked.py").symlink_to(outside)
        (mixed / "linked_dir").symlink_to(tmp_path.parent, target_is_directory=True)
        (mixed / ".env").write_text("SECRET=never-read")
        (mixed / "secrets.json").write_text('{"secret": "never-read"}')
        (mixed / "vendor").mkdir()
        (mixed / "vendor" / "bad.py").write_text("def vendored(): pass")
        result = QUERY.query(mixed, "project_tree")
        assert {r["path"] for r in result["items"]} == {"app.py", "interface.json"}
        assert result["issue_count"] == 2
        for path in ("../outside.py", str(outside), "linked.py", "linked_dir/a.py",
                     "secrets.json", ".env", "vendor/bad.py", "./app.py"):
            with pytest.raises(QUERY.Refused):
                QUERY.query(mixed, "outline", path=path)
    finally:
        outside.unlink()


def test_change_during_query_is_not_current(mixed, monkeypatch):
    original = QUERY.python_records

    def editing(path, file):
        result = original(path, file)
        (mixed / path).write_text("def changed(): pass\n")
        return result

    monkeypatch.setattr(QUERY, "python_records", editing)
    result = QUERY.query(mixed, "outline")
    assert result["status"] == "changed-during-query"


def test_pagination_and_budgets(mixed, monkeypatch):
    result = QUERY.query(mixed, "outline", limit=1)
    assert len(result["items"]) == 1 and result["next_offset"] == 1
    next_page = QUERY.query(mixed, "outline", limit=1, offset=1)
    assert next_page["generation"] == result["generation"]
    assert next_page["items"] != result["items"]
    with pytest.raises(QUERY.Refused):
        QUERY.query(mixed, "outline", limit=101)
    monkeypatch.setattr(QUERY, "MAX_FILE", 10)
    result = QUERY.query(mixed, "outline")
    assert result["status"] == "partial" and result["items"] == []
    assert result["issue_count"] == 2


def test_cli_json_and_shell_metacharacters(mixed):
    result = subprocess.run(
        [sys.executable, SPEC.origin, "find_symbol", "--root", str(mixed),
         "--name", "target; $(exit 19)"], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == 0
    assert json.loads(result.stdout)["items"] == []
    result = subprocess.run(
        [sys.executable, SPEC.origin, "source", "--root", str(mixed),
         "--path", "../outside.py", "--name", "target"],
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 2
    assert json.loads(result.stdout)["status"] == "refused"


def test_json_invalid_and_resource_refusal(tmp_path, monkeypatch):
    path = tmp_path / "data.json"
    path.write_text('{"a": }')
    result = QUERY.query(tmp_path, "diagnostics")
    assert result["status"] == "partial"
    assert result["items"][0]["span"]["start"] == [0, 6]
    path.write_text('{"a": 1, "b": 2}')
    monkeypatch.setattr(QUERY, "MAX_RECORDS", 1)
    with pytest.raises(QUERY.Refused, match="budget"):
        QUERY.query(tmp_path, "outline")


def test_output_budget_and_entry_budget(mixed, monkeypatch):
    (mixed / "many.py").write_text("\n".join(
        f"def function_{i}(): pass" for i in range(100)
    ))
    monkeypatch.setattr(QUERY, "MAX_OUTPUT", 4000)
    result = QUERY.query(mixed, "outline", path="many.py", limit=100)
    assert 0 < len(result["items"]) < 100
    assert result["next_offset"] == len(result["items"])
    assert len(json.dumps(result).encode()) <= 4000
    monkeypatch.setattr(QUERY, "MAX_ENTRIES", 1)
    with pytest.raises(QUERY.Refused, match="budget"):
        QUERY.query(mixed, "outline")


def test_missing_analyzer_keeps_offline_navigation_available(mixed):
    measurement = Path(SPEC.origin).with_name("measure_source_query.py")
    result = subprocess.run(
        [sys.executable, str(measurement), "--root", str(mixed),
         "--module", "app.py", "--lsp"],
        env={"PATH": "", "HOME": str(mixed)},
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["lsp"]["status"] == "unavailable"
    assert output["large_module"]["outline_cold_warm"][0]["items"] == 3
    assert output["paired_fixture"]["structural"]["direct_consumers"] == ["use"]
    empty = mixed / "empty"
    empty.mkdir()
    assert QUERY.query(empty, "changed_symbols")["status"] == "unsupported"
