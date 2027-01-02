# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

"""Read-only fleet admission, including a disposable installed schema boundary."""

import fcntl
import json
import os
import re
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

MANAGER_HASH = "ab" * 32
INSTALLED_READER = (
    Path("/home/operator/.local/lib/devlegate") / MANAGER_HASH / "devlegate"
)
MANAGER_EVIDENCE = 'unmatched candidate (not authority): ' + json.dumps({
    "LoadState": "not-found", "Job": "123",
    "FragmentPath": "/full/foreign/unit.service", "sha256": MANAGER_HASH,
})


def assert_bounded_human_output(output, width):
    # Grids and ordinary prose must fit. Only a single exact token on an
    # attributed evidence line may overflow, never padded cells or borders.
    indentation = None
    for line in output.splitlines():
        label = re.match(r"^  [A-Za-z][A-Za-z 0-9_]*: ", line)
        if label:
            indentation = " " * label.end()
            value = line[label.end():]
        elif indentation and line.startswith(indentation):
            value = line[len(indentation):]
        else:
            indentation = None
            value = None
        if len(line) > width:
            assert value and len(value.split()) == 1, line
        if line.startswith(("│", "┌", "├", "└")):
            assert len(line) <= width, line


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
            f"STATE_DIR={tmp_path / '.local/state/devlegate'}\nSECRET=do-not-print\n",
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


@pytest.mark.parametrize(("blocked", "options", "width"), [
    (True, [], 80), (True, ["--plan"], 80), (True, ["--plan", "--json"], 80),
    (False, [], 45), (False, [], 100),
    (False, ["--plan"], 45), (False, ["--plan", "--json"], 100),
])
def test_dev_helper_fleet_output_routes_are_read_only(fleet, blocked, options, width):
    fleet.add("prepared-one")
    fleet.add("prepared-two")
    if blocked:
        old = fleet.add("old")
        with sqlite3.connect(database_path(old)) as db:
            db.execute("PRAGMA user_version=20")
        db.close()
    checkout = Path(__file__).parents[1]
    # The real shell helper and argument parser run in a separate process.
    # Replace host discovery: no installed package or user service is used.
    # Healthy ordinary invocation reaches a sentinel at the source/build
    # preflight boundary. The full disposable install/inventory witness
    # lives in test_native_install; it previously missed the shell output route.
    shim = fleet.root / "shim"
    shim.mkdir()
    (shim / "sitecustomize.py").write_text(
        "from pathlib import Path\n"
        "from types import SimpleNamespace\n"
        "import native_install as u\n"
        "u.os.getuid = u.os.geteuid = lambda: 1234\n"
        "u.installed = lambda: SimpleNamespace(\n"
        f"    kind='deb', executable=Path({str(INSTALLED_READER)!r}))\n"
        "def observe(target, _):\n"
        "    if target.alias == 'prepared-one':\n"
        "        return u.Service(target,\n"
        f"            u.Unit('managed.service', {MANAGER_HASH!r}, 42, False),\n"
        "            u.ProcessHost(u.ProcessIdentity(42, 'fixture', 1234),\n"
        "                          'external', str(target.env_file)))\n"
        "    return u.Service(target, None)\n"
        "u.observe = observe\n"
        f"u.manager_candidate = lambda *_: {MANAGER_EVIDENCE!r}\n"
        "u._tool_exists = lambda _: True\n"
        "def source_preflight(_):\n"
        "    print('installation progress sentinel')\n"
        "    raise SystemExit(0)\n"
        "original = u.native_install\n"
        "def install(args, *, preflight, build):\n"
        "    return original(args, preflight=source_preflight, build=build)\n"
        "u.native_install = install\n",
    )
    before = files_beneath(fleet.root)
    result = subprocess.run([
        str(checkout / "dev"), "package", "native-install", *options,
    ], cwd=checkout, env={
        **os.environ, "PYTHON_BIN": sys.executable,
        "PYTHONPATH": os.pathsep.join(map(str, (
            shim, checkout / "src", checkout / "tools",
        ))),
        "PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": str(width),
    }, capture_output=True, text=True, check=False)
    assert result.returncode == int(blocked), result.stderr
    if "--json" in options:
        value = json.loads(result.stdout)
        assert len(value["projects"]) == (3 if blocked else 2)
        assert len(value["blockers"]) == int(blocked)
        running = next(p for p in value["projects"] if p["alias"] == "prepared-one")
        assert running["manager"].startswith("managed.service:")
    elif not blocked and not options:
        assert result.stdout == "installation progress sentinel\n"
    else:
        assert ("Native-install fleet preflight" in result.stdout) == bool(options)
        for alias in ("prepared-one", "prepared-two"):
            assert (f"@{alias}" in result.stdout) == bool(options)
            assert f"@{alias} details" not in result.stdout
            target = fleet.registry.target_for_alias(alias)
            assert str(database_path(target)) not in result.stdout
        if blocked:
            assert "BLOCKED:" in result.stdout
            assert "20 / 24" in result.stdout
            assert str(database_path(old)) in result.stdout
            assert MANAGER_HASH in result.stdout
            assert str(INSTALLED_READER) in result.stdout
            combined = result.stdout + result.stderr
            assert combined.count("acknowledgement is not evidence") == 1
        else:
            assert "Preflight admitted" not in result.stdout
            assert "systemd" in result.stdout and "stopped" in result.stdout
            assert MANAGER_HASH not in result.stdout
            assert str(INSTALLED_READER) not in result.stdout
        assert '{"' not in result.stdout
        assert_bounded_human_output(result.stdout, width)
    if not blocked or options:
        assert result.stderr == ""
    assert files_beneath(fleet.root) == before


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
@pytest.mark.parametrize("boundary", ["inactive-presence", "ping"])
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
        if boundary == "inactive-presence":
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


@pytest.mark.parametrize(("options", "width"), [
    pytest.param([], 100, id="options0-100"),
    pytest.param(["--plan"], 45, id="options1-45"),
    pytest.param(["--plan", "--json"], 100, id="options3-100"),
])
def test_complete_plan_aggregates_without_initialization_or_service_effects(
    fleet, monkeypatch, capsys, options, width,
):
    compatible = fleet.add("compatible")
    fleet.add("prepared-second")
    active = fleet.add("active")
    old = fleet.add("old")
    absent = fleet.add("absent", initialize=False)
    partial = fleet.add("partial", initialize=False)
    corrupt = fleet.add("corrupt", initialize=False)
    missing = fleet.add("missing")
    missing.env_file.unlink()
    old_path = database_path(old)
    with sqlite3.connect(old_path) as db:
        db.execute("PRAGMA user_version=20")
    db.close()
    partial_path = database_path(partial)
    with sqlite3.connect(partial_path) as db:
        db.execute("PRAGMA user_version=24")
    db.close()
    corrupt_path = database_path(corrupt)
    corrupt_path.write_bytes(b"not a SQLite database")
    # A missing registry lock is also not created by planning.
    fleet.registry.lock_path.unlink()
    monkeypatch.setattr(
        update, "observe", lambda target, _: update.Service(
            target, None, update.ProcessHost(
                update.ProcessIdentity(os.getpid(), "fixture", os.getuid()),
                "internal", str(target.env_file),
            ) if target == active else None,
        ),
    )
    monkeypatch.setattr(
        update, "manager_candidate", lambda *_: MANAGER_EVIDENCE,
    )
    monkeypatch.setattr(
        update, "installed",
        lambda: SimpleNamespace(executable=INSTALLED_READER),
    )
    monkeypatch.setattr(update.os, "getuid", lambda: 1234)
    monkeypatch.setattr(update.os, "geteuid", lambda: 1234)
    monkeypatch.setattr(
        update.shutil, "get_terminal_size",
        lambda **_: os.terminal_size((width, 24)),
    )
    before = files_beneath(fleet.root)
    monkeypatch.setattr(sys, "argv", [
        "./dev package", "native-install", *options, "--leave-offline", "old",
    ])

    def forbidden(*_args, **_kwargs):
        pytest.fail("plan invoked build or source/build preflight")

    monkeypatch.setattr(graph, "preflight", forbidden)
    monkeypatch.setattr(graph, "package", forbidden)
    assert graph.main() == 1
    captured = capsys.readouterr()
    output = captured.out
    if "--json" not in options:
        plain = " ".join(output.replace("│", " ").split())
        assert ("Native-install fleet preflight" in output) == ("--plan" in options)
        assert ("Schema: disk / target" in output) == ("--plan" in options)
        assert "BLOCKED:" in output
        for target in (compatible, active):
            assert (f"@{target.alias}" in output) == ("--plan" in options)
            assert f"@{target.alias} details" not in output
            assert str(database_path(target)) not in output
        assert ("stop and restore" in plain) == ("--plan" in options)
        assert "unmatched candidate (not authority)" in plain
        assert "Manager Job" in output and "/full/foreign/unit.service" in output
        assert str(old_path) in output and str(old.repo) in output
        assert len(old.locator.state_key) == 64
        assert MANAGER_HASH in output and str(INSTALLED_READER) in output
        assert_bounded_human_output(output, width)
        assert "matched-reader retirement admission" in plain
        assert "acknowledgement is not evidence" in plain
        assert (output + captured.err).count("acknowledgement is not evidence") == 1
        for alias in ("absent", "corrupt", "missing", "old", "partial"):
            assert f"@{alias} [" in plain
        assert '{"' not in output and "{'" not in output
        assert "do-not-print" not in output
        assert files_beneath(fleet.root) == before
        return
    value = json.loads(output)
    assert len(value["blockers"]) == 5
    rows = value["projects"]
    assert len(rows) == 8
    by_alias = {row["alias"]: row for row in rows}
    states = {alias: row["compatibility"]["state"] for alias, row in by_alias.items()}
    assert states == {
        "compatible": "target-compatible", "old": "incompatible", "absent": "absent",
        "partial": "partially-initialized", "corrupt": "corrupt",
        "missing": "unprovable",
        "prepared-second": "target-compatible", "active": "target-compatible",
    }
    assert by_alias["compatible"]["disposition"] == "remain-stopped"
    assert by_alias["old"]["compatibility"]["observed"] == 20
    assert by_alias["old"]["compatibility"]["required"] == 24
    assert by_alias["old"]["database"] == str(old_path)
    assert by_alias["old"]["repository"] == str(old.repo)
    assert by_alias["old"]["manager"] == MANAGER_EVIDENCE
    assert str(INSTALLED_READER) in by_alias["old"]["next_action"]
    assert str(INSTALLED_READER) in value["blockers"][3]
    assert by_alias["old"]["phase"] == "matched-reader retirement admission"
    assert "no matched operational reader" in by_alias["old"]["reader"]
    assert "acknowledgement is not evidence" in output
    assert "do-not-print" not in output
    assert files_beneath(fleet.root) == before
    assert not database_path(absent).exists()
    assert not compatible.locator.lock_path.exists()


@pytest.mark.parametrize("choice", ["unknown", "compatible"])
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
    path.parent.mkdir(parents=True, exist_ok=True)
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
        "schema_version = 24", "schema_version = 21",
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
    assert "unsupported runtime database schema version: 24" in rejected.stderr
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
        before = files_beneath(offline.locator.state_dir)
        git_before = files_beneath(offline.repo)
        registry_before = files_beneath(fleet.root / "config")
        script = (
            "from pathlib import Path; from tools import native_install as u; "
            "p=u.fleet_preflight(Path('/installed/devlegate'), ['offline']); "
            "p.display(structured=True); "
            "raise SystemExit(bool(p.blockers))"
        )
        checkout = Path(__file__).parents[1]
        observed = subprocess.run([
            sys.executable, "-c", script,
        ], cwd=checkout, env={**os.environ, "PYTHONPATH": str(checkout / "src")},
            text=True, capture_output=True, check=False)
        assert observed.returncode == 1, observed.stderr
        rows = json.loads(observed.stdout)["projects"]
        assert {p["alias"]: p["compatibility"]["state"] for p in rows} == {
            "prepared": "target-compatible", "offline": "incompatible",
            "absent": "absent",
        }
        old = next(p for p in rows if p["alias"] == "offline")
        assert old["database"] == str(path)
        assert old["compatibility"]["observed"] == 21
        assert old["compatibility"]["required"] == 24
        assert old["disposition"] == "blocked"
        assert (
            "installed CLI has no supported read-only comprehensive" in observed.stdout
        )
        assert files_beneath(offline.locator.state_dir) == before
        assert files_beneath(offline.repo) == git_before
        assert files_beneath(fleet.root / "config") == registry_before
        assert not database_path(absent).exists()
