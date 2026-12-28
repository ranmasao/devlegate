# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

"""Read-only fleet admission, including a disposable installed schema boundary."""

import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from git_support import git

import devlegate
from devlegate.project_registry import ProjectRegistry
from devlegate.runtime_store import SQLiteRuntimeStore
from tools import build_distribution as graph
from tools import native_install as update


def database_path(target):
    return SQLiteRuntimeStore(
        target.locator.state_dir, target.locator.state_key,
    ).path


@pytest.fixture
def fleet(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    registry = ProjectRegistry()

    def add(alias, *, initialize=True):
        repo = tmp_path / alias
        repo.mkdir()
        git(repo, "init", "-b", "main")
        (repo / ".env").write_text(
            f"STATE_DIR={tmp_path / 'state'}\nSECRET=do-not-print\n",
        )
        target = registry.register(alias, repo / ".env")
        if initialize:
            SQLiteRuntimeStore(
                target.locator.state_dir, target.locator.state_key,
            ).probe()
        return target

    return SimpleNamespace(add=add, registry=registry, root=tmp_path)


def files_beneath(root):
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*") if path.is_file()
    }


@pytest.mark.parametrize("state", [
    "idle", "review", "schema", "argument", "failure", "uncertain",
    "missing", "malformed", "minimal", "wrong-exit",
])
def test_restore_uses_real_current_cli_status(
    git_fixture, tmp_path, monkeypatch, state,
):
    from _cli_support import ticket

    from devlegate import service_diagnostics
    from devlegate.runtime import ServiceEngine

    engine = ServiceEngine(git_fixture["config"])
    assert engine.control_init() == 0
    target = ProjectRegistry().target_for_alias("test")
    if state == "review":
        (engine.control_worktree / "kanban/review/T-1.md").write_text(ticket())
        (engine.control_worktree / "kanban/todo/T-2.md").write_text(
            ticket("Waiting on review", depends=["T-1"]),
        )
        git(engine.control_worktree, "add", "-A")
        git(engine.control_worktree, "commit", "-m", "await review")
        # Waiting workflow plus ordinary retained product WIP blocks scheduler
        # admission, not service startup. Review alone currently plans "none".
        (target.repo / "retained-wip.txt").write_text("pending human review\n")
    if state == "schema":
        with sqlite3.connect(database_path(target)) as db:
            db.execute("PRAGMA user_version=20")
    if state == "failure":
        service_diagnostics.write(target.locator, service_diagnostics.create(
            "runtime", RuntimeError("actual terminal service failure"),
        ))
    if state == "uncertain":
        path = service_diagnostics.path_for(target.locator)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("invalid diagnostic")
    executable = tmp_path / "current-cli"
    # Disposable executable runs the actual parser and guarded status producer.
    # Native artifact publication is covered independently in test_native_install.
    executable.write_text(
        f"#!{sys.executable}\n"
        "import sys\nfrom devlegate.cli import main\n"
        + ("sys.argv.append('--invalid-option')\n" if state == "argument" else "")
        + "raise SystemExit(main())\n",
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1] / "src"))
    service = update.Service(target, None, update.ProcessHost(
        update.ProcessIdentity(os.getpid(), "retired", os.getuid()),
        "internal", str(target.env_file),
    ), "old-instance")
    result = subprocess.run(
        service.argv(executable, "status", "--json"), cwd=target.repo,
        capture_output=True, text=True, check=False,
    )
    valid = state in {"idle", "review"}
    if valid:
        assert result.returncode == int(state == "review"), result.stderr
        assert json.loads(result.stdout)["service"] == {"state": "stopped"}
    if state in {"idle", "review", "failure", "uncertain", "argument", "schema"}:
        assert update.stopped_reader_response(result) is valid
    original_run = subprocess.run

    def run(command, **kwargs):
        if command[0] != str(executable):
            return original_run(command, **kwargs)
        assert command == service.argv(executable, "status", "--json")
        response = original_run(command, **kwargs)
        if state in {"missing", "malformed", "minimal", "wrong-exit"}:
            response.stdout = {
                "missing": "", "malformed": "{",
                "minimal": json.dumps({
                    "service": {"state": "stopped"}, "plan": {"action": "blocked"},
                }),
                "wrong-exit": response.stdout,
            }[state]
            response.returncode = 1
        return response

    monkeypatch.setattr(update.subprocess, "run", run)
    expected = object()
    checks = []
    monkeypatch.setattr(
        update, "installed", lambda: checks.append(expected) or expected,
    )
    monkeypatch.setattr(update, "stop_proof", lambda *_: "exact-completed-proof")
    starts = []
    monkeypatch.setattr(update, "restart", lambda *args: starts.append(args))
    assert update.restore(
        [service], {service.alias: SimpleNamespace(poll=lambda: 0)}, executable,
        update.Journal(tmp_path), expected,
    ) is valid
    assert bool(starts) is valid
    assert len(checks) == (2 if valid else 1)


@pytest.mark.parametrize("change", ["lock", "locator"])
@pytest.mark.parametrize("boundary", ["presence", "inactive-presence", "ping"])
def test_health_race_never_creates_lock_or_runtime_directory(
    fleet, monkeypatch, change, boundary,
):
    target = fleet.add("race")
    lock = target.locator.lock_path
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch()
    other = fleet.root / "never-created" / "state"
    original_presence = update.authority_present

    def mutate():
        if change == "lock":
            lock.unlink()
            lock.parent.rmdir()
        else:
            target.env_file.write_text(f"STATE_DIR={other}\n")

    def presence(selected):
        result = original_presence(selected)
        if boundary in {"presence", "inactive-presence"}:
            mutate()
        return result

    def ping(path, method):
        assert path == target.locator.socket_path and method == "ping"
        assert boundary == "ping"
        mutate()
        return {"service": "devlegate", "protocol_version": 1}

    monkeypatch.setattr(update, "observe_unit", lambda *_: None)
    monkeypatch.setattr(update, "authority_present", presence)
    monkeypatch.setattr(update, "request", ping)
    with lock.open("rb") as owner:
        if boundary != "inactive-presence":
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(update.UpdateError, match="changed during health"):
            update.observe(target, Path("/installed/devlegate"))
    assert not other.parent.exists()
    if change == "lock":
        assert not lock.parent.exists()
    else:
        assert lock.read_bytes() == b""


def test_complete_plan_aggregates_without_initialization_or_service_effects(
    fleet, monkeypatch, capsys,
):
    compatible = fleet.add("compatible")
    old = fleet.add("old")
    absent = fleet.add("absent", initialize=False)
    partial = fleet.add("partial", initialize=False)
    corrupt = fleet.add("corrupt", initialize=False)
    missing = fleet.add("missing")
    missing.env_file.unlink()
    old_path = database_path(old)
    with sqlite3.connect(old_path) as db:
        db.execute("PRAGMA user_version=20")
    partial_path = database_path(partial)
    with sqlite3.connect(partial_path) as db:
        db.execute("PRAGMA user_version=23")
    corrupt_path = database_path(corrupt)
    corrupt_path.write_bytes(b"not a SQLite database")
    # A missing registry lock is also not created by planning.
    fleet.registry.lock_path.unlink()
    monkeypatch.setattr(
        update, "observe", lambda target, _: update.Service(target, None),
    )
    monkeypatch.setattr(
        update, "manager_candidate", lambda *_: "unmatched manager candidate",
    )
    monkeypatch.setattr(
        update, "installed",
        lambda: SimpleNamespace(executable=Path("/installed/devlegate")),
    )
    monkeypatch.setattr(update.os, "getuid", lambda: 1234)
    monkeypatch.setattr(update.os, "geteuid", lambda: 1234)
    before = files_beneath(fleet.root)
    args = graph.parser().parse_args([
        "native-install", "--plan", "--leave-offline", "old",
    ])

    def forbidden(*_args, **_kwargs):
        pytest.fail("plan invoked build or source/build preflight")

    assert update.native_install(args, preflight=forbidden, build=forbidden) == 1
    output = capsys.readouterr().out
    rows = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    assert len(rows) == 6
    by_alias = {row["alias"]: row for row in rows}
    states = {alias: row["compatibility"]["state"] for alias, row in by_alias.items()}
    assert states == {
        "compatible": "target-compatible", "old": "incompatible", "absent": "absent",
        "partial": "partially-initialized", "corrupt": "corrupt",
        "missing": "unprovable",
    }
    assert by_alias["compatible"]["disposition"] == "remain-stopped"
    assert by_alias["old"]["compatibility"]["observed"] == 20
    assert by_alias["old"]["compatibility"]["required"] == 23
    assert by_alias["old"]["database"] == str(old_path)
    assert by_alias["old"]["repository"] == str(old.repo)
    assert by_alias["old"]["phase"] == "matched-reader retirement admission"
    assert "no matched operational reader" in by_alias["old"]["reader"]
    assert "acknowledgement is not evidence" in output
    assert "do-not-print" not in output
    assert files_beneath(fleet.root) == before
    assert not database_path(absent).exists()
    assert not compatible.locator.lock_path.exists()


@pytest.mark.parametrize("choice", ["unknown", "@old", "compatible"])
def test_offline_choices_are_exact_and_cannot_bypass_admission(
    fleet, monkeypatch, choice,
):
    fleet.add("compatible")
    monkeypatch.setattr(
        update, "observe", lambda target, _: update.Service(target, None),
    )
    plan = update.fleet_preflight(Path("/installed/devlegate"), [choice])
    assert any(
        "inapplicable" in b or "unknown registered alias" in b for b in plan.blockers
    )
    with pytest.raises(update.UpdateError):
        plan.require_admitted()


def test_incompatible_owner_and_unprovable_access_are_not_acknowledgeable(
    fleet, monkeypatch,
):
    old = fleet.add("old")
    denied = fleet.add("denied")
    path = SQLiteRuntimeStore(old.locator.state_dir, old.locator.state_key).path
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=20")
    old.locator.lock_path.parent.mkdir()
    actual = update.compatibility

    def inspect(target):
        if target == denied:
            return update.Compatibility(
                "inaccessible", None, detail="database/WAL access denied",
            )
        return actual(target)

    monkeypatch.setattr(update, "compatibility", inspect)
    monkeypatch.setattr(
        update, "manager_candidate", lambda *_: "unmatched pending Job=17",
    )
    with old.locator.lock_path.open("w") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        plan = update.fleet_preflight(Path("/installed/devlegate"), ["old", "denied"])
    assert len(plan.blockers) == 2
    assert "owner present; no automatic stop" in plan.blockers[1]
    assert plan.projects[1].manager == "unmatched pending Job=17"
    assert all(p.disposition == "blocked" for p in plan.projects)


@pytest.mark.parametrize("kind", ["empty", "directory", "orphan-wal", "denied"])
def test_invalid_or_unreadable_state_never_becomes_compatible(fleet, monkeypatch, kind):
    target = fleet.add("project", initialize=False)
    path = database_path(target)
    path.parent.mkdir(exist_ok=True)
    if kind == "empty":
        path.touch()
        expected = "partially-initialized"
    elif kind == "directory":
        path.mkdir()
        expected = "unprovable"
    elif kind == "orphan-wal":
        Path(f"{path}-wal").write_bytes(b"orphaned evidence")
        expected = "unprovable"
    else:
        path.touch()

        def denied(*_args, **_kwargs):
            raise PermissionError("fixture access denial")

        monkeypatch.setattr(update.shutil, "copyfile", denied)
        expected = "inaccessible"
    before = files_beneath(fleet.root)
    assert update.compatibility(target).state == expected
    assert files_beneath(fleet.root) == before


def test_changing_snapshot_is_unprovable_not_a_compatibility_fallback(
    fleet, monkeypatch,
):
    target = fleet.add("project")
    copy = update.shutil.copyfile

    def changed(source, destination):
        result = copy(source, destination)
        info = source.stat()
        os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns + 1))
        return result

    monkeypatch.setattr(update.shutil, "copyfile", changed)
    assert update.compatibility(target).state == "unprovable"


def test_schema_in_wal_is_read_without_creating_original_shm(fleet):
    target = fleet.add("project")
    path = database_path(target)
    copy_dir = fleet.root / "copy"
    copy_dir.mkdir()
    with sqlite3.connect(path) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("PRAGMA user_version=20")
        writer.commit()
        for item in (path, Path(f"{path}-wal")):
            shutil.copyfile(item, copy_dir / item.name)
        copied = replace(target, locator=replace(target.locator, state_dir=copy_dir))
        before = files_beneath(copy_dir)
        state = update.compatibility(copied)
        assert state.state == "incompatible"
        assert state.observed == 20
        assert files_beneath(copy_dir) == before
        assert not Path(f"{database_path(copied)}-shm").exists()


def test_source_and_installed_same_version_schema_boundary_preserves_fleet(
    fleet, tmp_path,
):
    # Historical Arch payloads are not required or fetched. Install a real wheel
    # with a deliberately different schema number, retaining the current version
    # and declarations. It is not a historical decoder or migration fixture.
    synthetic = tmp_path / "coverage-synthetic"
    source = synthetic / "source"
    source.mkdir(parents=True)
    package = source / "src" / "devlegate"
    shutil.copytree(Path(devlegate.__file__).parent, package,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    store_source = package / "runtime_store.py"
    store_source.write_text(store_source.read_text().replace(
        "schema_version = 23", "schema_version = 21",
    ))
    (source / "pyproject.toml").write_text(
        '[build-system]\nrequires=["setuptools>=77.0.3"]\n'
        'build-backend="setuptools.build_meta"\n'
        f'[project]\nname="devlegate"\nversion="{devlegate.__version__}"\n'
        '[tool.setuptools.packages.find]\nwhere=["src"]\n'
    )
    installed = synthetic / "installed"
    install = subprocess.run([
        sys.executable, "-m", "pip", "install", "--no-deps", "--no-build-isolation",
        "--target", str(installed), str(source),
    ], text=True, capture_output=True, check=False)
    assert install.returncode == 0, install.stdout + install.stderr
    prepared = fleet.add("prepared")
    offline = fleet.add("offline", initialize=False)
    absent = fleet.add("absent", initialize=False)
    env = {**os.environ, "PYTHONPATH": str(installed)}
    reader = subprocess.run([
        sys.executable, "-c",
        "import devlegate; from pathlib import Path; "
        "from devlegate.runtime_store import SQLiteRuntimeStore as S; "
        "import sys; s=S(Path(sys.argv[1]), sys.argv[2]); s.probe(); "
        "print(devlegate.__version__, S.schema_version)",
        str(offline.locator.state_dir), offline.locator.state_key,
    ], env=env, cwd=synthetic, text=True, capture_output=True, check=False)
    assert reader.returncode == 0, reader.stderr
    assert reader.stdout.strip() == f"{devlegate.__version__} 21"
    # The installed reader really refuses the externally prepared target.
    rejected = subprocess.run([
        sys.executable, "-c",
        "import sqlite3,sys; "
        "from devlegate.runtime_store import SQLiteRuntimeStore as S; "
        "S._validate_schema(sqlite3.connect(sys.argv[1]))",
        str(database_path(prepared)),
    ], env=env, cwd=synthetic, text=True, capture_output=True, check=False)
    assert rejected.returncode != 0
    assert "unsupported runtime database schema version: 23" in rejected.stderr
    (offline.repo / "pending-workflow.md").write_text(
        "pending review and dormant workflow\n",
    )
    git(offline.repo, "add", "pending-workflow.md")
    git(offline.repo, "-c", "user.name=Fixture",
        "-c", "user.email=fixture@example.test",
        "commit", "-m", "preserved workflow")
    git(offline.repo, "branch", "preserved-wip")
    (offline.repo / "pending-workflow.md").write_text("dirty WIP must survive\n")
    path = SQLiteRuntimeStore(offline.locator.state_dir, offline.locator.state_key).path
    with sqlite3.connect(path) as wal_owner:
        wal_owner.execute("PRAGMA journal_mode=WAL")
        wal_owner.execute("PRAGMA wal_autocheckpoint=0")
        wal_owner.execute("INSERT INTO runtime_state VALUES (1, ?, 1)",
                          ('{"phase":"implementation","pending":"fixture WIP"}',))
        wal_owner.commit()
        # Planning cannot create the original WAL index if it was absent.
        # The live connection retains it here; exact bytes/mtime are preserved.
        before = files_beneath(fleet.root / "state")
        git_before = files_beneath(offline.repo)
        registry_before = files_beneath(fleet.root / "config")
        script = (
            "from pathlib import Path; from tools import native_install as u; "
            "p=u.fleet_preflight(Path('/installed/devlegate'), ['offline']); "
            "p.display(); "
            "raise SystemExit(bool(p.blockers))"
        )
        checkout = Path(__file__).parents[1]
        observed = subprocess.run([
            sys.executable, "-c", script,
        ], cwd=checkout, env={**os.environ, "PYTHONPATH": str(checkout / "src")},
            text=True, capture_output=True, check=False)
        assert observed.returncode == 1, observed.stderr
        rows = [json.loads(line) for line in observed.stdout.splitlines()
                if line.startswith("{")]
        assert {p["alias"]: p["compatibility"]["state"] for p in rows} == {
            "prepared": "target-compatible", "offline": "incompatible",
            "absent": "absent",
        }
        old = next(p for p in rows if p["alias"] == "offline")
        assert old["database"] == str(path)
        assert old["compatibility"]["observed"] == 21
        assert old["compatibility"]["required"] == 23
        assert old["disposition"] == "blocked"
        assert (
            "installed CLI has no supported read-only comprehensive" in observed.stdout
        )
        assert files_beneath(fleet.root / "state") == before
        assert files_beneath(offline.repo) == git_before
        assert files_beneath(fleet.root / "config") == registry_before
        assert not database_path(absent).exists()
