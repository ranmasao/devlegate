# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).parents[1]


def checkout(tmp_path):
    # These deliberately different packages must not enter product coverage.
    project = tmp_path / "coverage-synthetic" / "checkout"
    project.mkdir(parents=True)
    shutil.copy2(ROOT / "dev", project / "dev")
    return project


def invoke(project, *args, env=None, cwd=None):
    return subprocess.run(
        [str(project / "dev"), *args], cwd=cwd or project,
        env=env, text=True, capture_output=True,
    )


def test_run_uses_checkout_and_preserves_cwd_and_arguments(tmp_path):
    project = checkout(tmp_path)
    source = project / "src/devlegate"
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("")
    (source / "__main__.py").write_text(
        "import os, sys\nprint(os.getcwd())\nprint(*sys.argv[1:], sep='\\n')\n"
    )
    hostile = tmp_path / "hostile/devlegate"
    hostile.mkdir(parents=True)
    (hostile / "__init__.py").write_text("raise RuntimeError('wrong source')\n")
    env = {
        **os.environ, "PYTHON_BIN": sys.executable, "PYTHONPATH": str(hostile.parent),
    }
    result = invoke(project, "run", "once", "file with spaces", env=env, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(tmp_path), "once", "file with spaces"]
    assert not (project / ".venv").exists()


def test_command_routing_and_venv_precedence(tmp_path):
    project = checkout(tmp_path)
    binary = project / ".venv/bin/python"
    binary.parent.mkdir(parents=True)
    log = tmp_path / "calls"
    binary.write_text(
        f'#!/bin/sh\nif [ "$1" = "-c" ]; then exec "{sys.executable}" "$@"; fi\n'
        f'printf "%s\\n" "$*" >> "{log}"\n'
        'case "$*" in *fail*) exit 7;; esac\n'
    )
    binary.chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key != "PYTHON_BIN"}
    for args in (("test", "-q"), ("test-parallel", "-q"), ("lint", "--quiet"),
                 ("check",), ("coverage", "-q", "-rs")):
        result = invoke(project, *args, env=env)
        assert result.returncode == 0, result.stderr
    result = invoke(project, "test", "fail", env=env)
    assert result.returncode == 7
    result = invoke(project, "coverage", "-rs", "fail", env=env)
    assert result.returncode == 7
    calls = log.read_text()
    assert "-m pytest -n 4 --dist=worksteal -q" in calls
    assert "-m ruff check src tests tools --quiet" in calls
    assert "-m coverage run -m pytest -q -rs" in calls
    assert "-m coverage json" in calls
    env["PYTHON_BIN"] = str(tmp_path / "missing")
    assert invoke(project, "test", env=env).returncode != 0


def test_selection_and_missing_tools(tmp_path):
    project = checkout(tmp_path)
    env = {**os.environ, "PYTHON_BIN": str(tmp_path / "missing")}
    result = invoke(project, "run", env=env)
    assert result.returncode != 0
    assert "Python 3.12+" in result.stderr
    env["PYTHON_BIN"] = sys.executable
    env["PYTHONPATH"] = str(tmp_path / "empty")
    # -S disables site packages without modifying the host environment.
    wrapper = tmp_path / "python"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "$@"\n')
    wrapper.chmod(0o755)
    env["PYTHON_BIN"] = str(wrapper)
    result = invoke(project, "lint", env=env)
    assert result.returncode != 0
    assert "ruff is missing" in result.stderr and "./dev setup" in result.stderr
    assert not (project / ".venv").exists()


def test_real_local_environment_runs_checkout(tmp_path):
    project = checkout(tmp_path)
    source = project / "src/devlegate"
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("")
    (source / "__main__.py").write_text("import sys; print(sys.prefix)\n")
    venv.EnvBuilder(with_pip=False).create(project / ".venv")
    env = {key: value for key, value in os.environ.items() if key != "PYTHON_BIN"}
    result = invoke(project, "run", env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(project / ".venv")


def test_package_routes_arguments_without_exporting_source_path(tmp_path):
    project = checkout(tmp_path)
    (project / "tools").mkdir()
    (project / "tools/build_distribution.py").write_text(
        "import os, sys\nprint(repr(sys.argv[1:]))\n"
        "print(os.environ.get('PYTHONPATH'))\n"
    )
    env = {**os.environ, "PYTHON_BIN": sys.executable, "PYTHONPATH": "external"}
    result = invoke(project, "package", "native-install", "--help", env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["['native-install', '--help']", "external"]
