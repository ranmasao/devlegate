# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Local workspace observations and shared reset/prune fixtures, using real Git."""

import json
import subprocess
import time
from pathlib import Path

import pytest
from _control_support import Devlegate, control_fixture, git, invoke
from runtime_helpers import run_test_iteration

from devlegate.inspection import inspect_local_workspace
from devlegate.worker_egress import WorkerClaim, WorkerRunResult


@pytest.fixture
def owner(tmp_path, monkeypatch, request):
    repo, config, _state = control_fixture(tmp_path)
    if getattr(request, "param", None) in {"submodule", "nested", "named"}:
        dependency = tmp_path / "dependency"
        dependency.mkdir()
        git(dependency, "init", "-b", "main")
        git(dependency, "config", "user.name", "Fixture")
        git(dependency, "config", "user.email", "fixture@example.com")
        (dependency / "data").write_text("dependency\n")
        git(dependency, "add", ".")
        git(dependency, "commit", "-m", "dependency fixture")
        monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
        if request.param == "nested":
            leaf = tmp_path / "leaf"
            git(tmp_path, "clone", str(dependency), str(leaf))
            git(dependency, "submodule", "add", str(leaf), "nested")
            git(dependency, "commit", "-am", "nested fixture")
        if request.param == "named":
            git(repo, "submodule", "add", "--name", "nanoyaml", str(dependency),
                "src/devlegate/_vendor/nanoyaml")
        else:
            git(repo, "submodule", "add", str(dependency), "dependency")
        git(repo, "commit", "-am", "submodule fixture")
        git(repo, "push", "origin", "main")
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    engine = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("implementation\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    return engine


def snapshot(root):
    # Native read-only SQLite connections can update transient WAL read marks.
    # Durable database/WAL bytes and all other filesystem evidence remain checked.
    return {
        str(p.relative_to(root)): (
            p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino,
        )
        for p in root.rglob("*") if p.is_file() and not p.is_symlink()
        and not p.name.endswith(".sqlite3-shm")
    }


def test_fresh_observation_read_only(owner):
    before_store = owner._runtime_store.observe()
    before = snapshot(owner.repo.parent)
    first = inspect_local_workspace(owner, "T-1")
    assert first == inspect_local_workspace(owner, "T-1")
    assert first["observation"]["resources"]["dirty"] is False, first["blockers"]
    assert first["mutation_authorized"] is False
    assert not {"identity", "digest", "snapshot_complete"} & first.keys()
    assert snapshot(owner.repo.parent) == before
    assert owner._runtime_store.observe() == before_store


def test_workspace_read_cost(owner, monkeypatch):
    from devlegate import workflow_index

    calls = []
    original = subprocess.Popen

    def popen(args, *positional, **kwargs):
        calls.append(args)
        return original(args, *positional, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(Path, "rglob", lambda *_a, **_kw: pytest.fail("evidence walk"))
    monkeypatch.setattr(workflow_index, "observe",
                        lambda *_a, **_kw: pytest.fail("full workflow reconstruction"))
    started = time.monotonic()
    result = owner.submit_inspect("workspace", "T-1", request_id="measure")
    print("workspace cost", len(calls), "remote", sum(
        "ls-remote" in args or "fetch" in args for args in calls
    ), "bytes", len(json.dumps(result).encode()), "elapsed", time.monotonic() - started)
    assert result["observation"]["resources"]["dirty"] is False
    assert not any("ls-remote" in args or "fetch" in args or "log" in args
                   or "rev-list" in args for args in calls)
    baseline = len(calls)
    control = owner.control_worktree
    for ticket in ("T-1", "unrelated"):
        directory = control / "executions" / ticket
        directory.mkdir(parents=True, exist_ok=True)
        for index in range(10):
            (directory / f"historical-{index}.json").write_text("not a report\n")
    git(control, "add", ".")
    git(control, "commit", "-m", "historical fixture")
    calls.clear()
    assert owner.submit_inspect("workspace", "T-1", request_id="history")[
        "observation"]["resources"]["dirty"] is False
    assert len(calls) == baseline
    assert not any("executions" in str(arg) or "reviews" in str(arg)
                   for args in calls for arg in args)


@pytest.mark.parametrize("change", ["dirty", "locked", "symlink", "missing-ref",
                                   "changed-ref", "recreated", "foreign", "absent",
                                   "admin", "foreign-git", "fifo-git",
                                   "branch-elsewhere"])
def test_resource_conflicts_are_read_only(owner, monkeypatch, change):
    manager = owner.recovery_workspace_manager("T-1")
    path = manager.path
    if change == "dirty":
        (path / "implementation.txt").write_text("dirty\n")
    elif change == "locked":
        git(owner.repo, "worktree", "lock", str(path))
    elif change == "symlink":
        moved = path.with_name("moved")
        path.rename(moved)
        path.symlink_to(moved, target_is_directory=True)
    elif change == "missing-ref":
        git(owner.repo, "update-ref", "-d", f"refs/heads/{manager.branch}")
    elif change == "changed-ref":
        git(owner.repo, "update-ref", f"refs/heads/{manager.branch}", "main")
    elif change == "admin":
        admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
        (admin / "CHERRY_PICK_HEAD").write_text("f" * 40)
    elif change == "foreign-git":
        (path / ".git").unlink()
        git(path, "init")
    elif change == "fifo-git":
        import os

        (path / ".git").unlink()
        os.mkfifo(path / ".git")
    else:
        git(owner.repo, "worktree", "remove", str(path))
        if change == "recreated":
            git(owner.repo, "worktree", "add", str(path), manager.branch)
        elif change == "foreign":
            path.mkdir()
            git(path, "init")
        elif change == "branch-elsewhere":
            git(owner.repo, "worktree", "add", str(path.with_name("elsewhere")),
                manager.branch)
    before = snapshot(owner.repo.parent)
    if change in {"foreign", "foreign-git", "fifo-git"}:
        import devlegate.inspection as inspection

        original = inspection._workspace_git

        def guarded(repo, *args, **kwargs):
            assert repo != path, "must not run Git in a foreign repository"
            return original(repo, *args, **kwargs)

        monkeypatch.setattr(inspection, "_workspace_git", guarded)
    result = inspect_local_workspace(owner, "T-1")
    resources = result["observation"]["resources"]
    if change == "dirty":
        assert resources["dirty"] is True
    elif change in {"locked", "symlink", "foreign", "foreign-git", "fifo-git", "admin",
                    "missing-ref", "branch-elsewhere"}:
        assert resources["dirty"] == "unknown"
        assert result["blockers"]
        if change in {"foreign", "foreign-git", "fifo-git"}:
            assert resources["topology"] == "foreign"
    elif change == "absent":
        assert resources["path_state"] == "absent"
    elif change == "changed-ref":
        assert resources["dirty"] is True
    else:
        assert resources["dirty"] is False  # Current topology, not historical custody.
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("scope,active,driver,owner", [
    ("local", False, "clean", "submodule"),
    ("local", True, "clean", None),
    ("global", True, "process", None),
    ("system", True, "clean", None),
    ("include", True, "process", "nested"),
], indirect=["owner"])
def test_effective_filter_gate(owner, tmp_path, monkeypatch, driver, active, scope):
    target = owner.recovery_workspace_manager("T-1").path
    if (target / "dependency").exists():
        target /= "dependency"
        if (target / "nested").exists():
            target /= "nested"
    sentinel = tmp_path / "FILTER-RAN"
    command = f'touch "{sentinel}"; cat'
    if scope == "local":
        git(target, "config", f"filter.fixture.{driver}", command)
    else:
        config = tmp_path / "filter-config"
        git(tmp_path, "config", "--file", str(config),
            f"filter.fixture.{driver}", command)
        if scope == "include":
            git(target, "config", "include.path", str(config))
        else:
            monkeypatch.setenv(f"GIT_CONFIG_{scope.upper()}", str(config))
            if scope == "system":
                monkeypatch.delenv("GIT_CONFIG_NOSYSTEM", raising=False)
    attributes = Path(git(
        target, "rev-parse", "--path-format=absolute", "--git-path", "info/attributes",
    ).stdout.strip())
    attributes.parent.mkdir(exist_ok=True)
    attributes.write_text(
        "* filter=fixture\n" if active else "nonexistent/** filter=fixture\n",
    )
    before_store = owner._runtime_store.observe()
    before = snapshot(owner.repo.parent)
    first = inspect_local_workspace(owner, "T-1")
    assert (first["observation"]["resources"]["dirty"] is False) == (not active), first
    if active:
        assert any("active Git clean/process filter" in b for b in first["blockers"])
    assert not sentinel.exists()
    assert snapshot(owner.repo.parent) == before
    assert owner._runtime_store.observe() == before_store


@pytest.mark.parametrize("source", ["worktree", "global", "index"])
def test_effective_attribute_sources_refuse_without_running_filter(
    owner, tmp_path, source,
):
    target = owner.recovery_workspace_manager("T-1").path
    sentinel = tmp_path / "FILTER-RAN"
    attributes = target / ".gitattributes"
    attributes.write_text("[attr]danger filter=fixture\n*.txt danger\n")
    if source == "global":
        global_attributes = tmp_path / "global-attributes"
        attributes.rename(global_attributes)
        git(target, "config", "core.attributesFile", str(global_attributes))
    elif source == "index":
        git(target, "add", ".gitattributes")
        attributes.unlink()
    git(target, "config", "filter.fixture.clean", f'touch "{sentinel}"; cat')
    before = snapshot(owner.repo.parent)
    result = inspect_local_workspace(owner, "T-1")
    assert result["observation"]["resources"]["dirty"] == "unknown"
    assert any("active Git clean/process filter" in b for b in result["blockers"])
    assert not sentinel.exists()
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("owner", ["submodule"], indirect=True)
@pytest.mark.parametrize("change", ["pristine", "dirty", "filter"])
def test_recursive_submodule_observation_is_read_only(owner, change):
    dependency = owner.recovery_workspace_manager("T-1").path / "dependency"
    if change == "dirty":
        (dependency / "data").write_text("changed\n")
    elif change == "filter":
        git(dependency, "config", "filter.fixture.clean", "touch FILTER-RAN")
        admin = Path(git(dependency, "rev-parse", "--absolute-git-dir").stdout.strip())
        (admin / "info").mkdir(exist_ok=True)
        (admin / "info/attributes").write_text("* filter=fixture\n")
    before = snapshot(owner.repo.parent)
    result = inspect_local_workspace(owner, "T-1")
    assert (result["observation"]["resources"]["dirty"] is False) == (
        change == "pristine"
    )
    assert snapshot(owner.repo.parent) == before
    assert not (dependency / "FILTER-RAN").exists()


@pytest.mark.parametrize("driver", ["set", "unset", "unspecified"])
def test_filter_names_colliding_with_attribute_states_fail_closed(owner, driver):
    target = owner.recovery_workspace_manager("T-1").path
    (target / ".gitattributes").write_text(f"*.txt filter={driver}\n")
    git(target, "config", f"filter.{driver}.clean", "touch FILTER-RAN")
    before = snapshot(owner.repo.parent)
    result = inspect_local_workspace(owner, "T-1")
    assert result["observation"]["resources"]["dirty"] == "unknown"
    assert any("active Git clean/process filter" in b for b in result["blockers"])
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("failure", ["config", "attributes", "drift"])
def test_unknown_conversion_observation_is_unproven(owner, monkeypatch, failure):
    import devlegate.inspection as inspection

    target = owner.recovery_workspace_manager("T-1").path
    git(target, "config", "filter.fixture.clean", "false")
    original = inspection._workspace_git
    configs = 0

    def observe(repo, *args, **kwargs):
        nonlocal configs
        if repo == target:
            if "config" in args and "--list" in args:
                configs += 1
                if failure == "config":
                    return original(repo, "show", "missing-proof")
                if failure == "drift" and configs % 2 == 0:
                    result = original(repo, *args, **kwargs)
                    result.stdout += "filter.changed.clean\nfalse\0"
                    return result
            if "check-attr" in args and failure == "attributes":
                return subprocess.CompletedProcess(args, 0, "malformed", "")
            if "status" in args:
                pytest.fail("unsafe status observation")
        return original(repo, *args, **kwargs)

    monkeypatch.setattr(inspection, "_workspace_git", observe)
    before = snapshot(owner.repo.parent)
    result = inspect_local_workspace(owner, "T-1")
    assert result["observation"]["resources"]["dirty"] == "unknown"
    assert result["blockers"]
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("change", ["delete", "ref"])
def test_concurrent_local_change_real_ipc(owner, short_state_dir, monkeypatch, change):
    import threading

    import devlegate.inspection as inspection
    from devlegate.ipc_client import request
    from devlegate.ipc_server import UnixIPCServer

    entered, release = threading.Event(), threading.Event()
    manager = owner.recovery_workspace_manager("T-1")
    target = manager.path
    original = inspection._workspace_git

    def held(repo, *args, **kwargs):
        result = original(repo, *args, **kwargs)
        if repo == target and "status" in args:
            entered.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(inspection, "_workspace_git", held)
    server = UnixIPCServer(owner, short_state_dir / "workspace-race.sock")
    server.start()
    results = []
    thread = threading.Thread(target=lambda: results.append(request(
        server.path, "inspect", {"object_type": "workspace", "object_id": "T-1"},
    )))
    try:
        thread.start()
        assert entered.wait(5)
        if change == "delete":
            git(owner.repo, "worktree", "remove", str(target))
        else:
            git(owner.repo, "update-ref", f"refs/heads/{manager.branch}", "main")
        before = snapshot(owner.repo.parent)
        release.set()
        thread.join(5)
        assert not thread.is_alive()
        assert results[0]["observation"]["resources"]["dirty"] == "unknown"
        assert results[0]["blockers"]
        assert snapshot(owner.repo.parent) == before
    finally:
        release.set()
        thread.join(5)
        server.stop()


def test_absent_unexecuted_ticket_and_unsafe_identity(owner):
    from devlegate.abandonment_evidence import EvidenceError

    control = owner.control_worktree
    path = control / owner.todo_path / "T-2.md"
    path.write_bytes((control / owner.review_path / "T-1.md").read_bytes())
    git(control, "add", ".")
    git(control, "commit", "-m", "unexecuted ticket")
    result = inspect_local_workspace(owner, "T-2")["observation"]["resources"]
    assert result["path_state"] == "absent" and result["local_state"] == "absent"
    assert result["registration_state"] == "absent" and result["dirty"] == "unknown"
    path.unlink()
    path.symlink_to("T-1.md")
    git(control, "add", ".")
    git(control, "commit", "-m", "nonregular requested identity")
    with pytest.raises(EvidenceError, match="non-regular canonical evidence"):
        inspect_local_workspace(owner, "T-2")
