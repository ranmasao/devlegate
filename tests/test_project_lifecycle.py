# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: E501

import json
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from _project_support import project

import devlegate.cli as cli
from devlegate.ipc_client import IPCClientError
from devlegate.lifecycle_receipt import (
    read as read_lifecycle_receipt,
)
from devlegate.lifecycle_receipt import (
    write as write_lifecycle_receipt,
)
from devlegate.project_registry import (
    ProjectRegistry,
    ProjectRegistryError,
    canonical_env_path,
)
from devlegate.runtime_locator import RuntimeLocator
from devlegate.runtime_store import SQLiteRuntimeStore
from devlegate.systemd_supervisor import (
    MANAGED_MARKER,
    SystemdSupervisor,
    render_unit,
    transient_unit_path,
    unit_path,
)


def test_project_rename_preserves_runtime_identity(
    tmp_path: Path, monkeypatch, capsys
):
    env = project(tmp_path, "renameable")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    registry = ProjectRegistry()
    registered = registry.register("rslab2", env)

    assert cli._project_command(
        Namespace(
            project_action="rename",
            old_alias="rslab2",
            new_alias="ratil",
            output_format="table",
        )
    ) == 0
    renamed = registry.target_for_alias("ratil")
    assert renamed.env_file == registered.env_file
    assert renamed.repo == registered.repo
    assert renamed.locator.state_key == registered.locator.state_key
    assert renamed.locator.state_dir == registered.locator.state_dir
    assert renamed.locator.lock_path == registered.locator.lock_path
    assert renamed.locator.socket_path == registered.locator.socket_path
    assert renamed.locator.log_dir == registered.locator.log_dir
    assert f"devlegate-{renamed.locator.state_key[:8]}.service" == (
        f"devlegate-{registered.locator.state_key[:8]}.service"
    )
    assert "renamed @rslab2 to @ratil" in capsys.readouterr().out

def test_project_remove_preserves_project_and_retained_state(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "decommission")
    repo = env.parent
    (repo / ".devlegate").mkdir()
    (repo / ".devlegate" / "project.md").write_text("project\n")
    before_env = env.read_bytes()
    before_project = (repo / ".devlegate" / "project.md").read_bytes()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    registry = ProjectRegistry()
    registered = registry.register("foo", env)
    state_key = registered.locator.state_key
    retained = registered.locator.state_dir / "runtime.sqlite3"
    retained.parent.mkdir()
    retained.write_text("retained\n")

    assert cli._project_command(
        Namespace(
            project_action="remove",
            alias="@foo",
            output_format="table",
        )
    ) == 0

    assert registry.projects() == {}
    assert env.read_bytes() == before_env
    assert (repo / ".devlegate" / "project.md").read_bytes() == before_project
    assert retained.read_text() == "retained\n"
    with pytest.raises(ProjectRegistryError, match="unknown project alias"):
        registry.target_for_alias("foo")
    assert "project data preserved" in capsys.readouterr().out

    restored = registry.register("bar", env)
    assert restored.locator.state_key == state_key
    assert restored.locator.state_dir == registered.locator.state_dir

def test_project_remove_compare_and_remove_preserves_replaced_alias(
    tmp_path: Path, monkeypatch
) -> None:
    env = project(tmp_path, "compare-remove")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    registry = ProjectRegistry()
    registry.register("foo", env)
    registry.rename("foo", "bar")

    with pytest.raises(ProjectRegistryError, match="unknown project alias"):
        registry.unregister("foo", expected_env=env)
    assert registry.target_for_alias("bar").env_file == canonical_env_path(env)

def test_project_list_reports_persisted_unit_names_and_missing_projects(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    env_short = project(tmp_path, "short-list")
    env_old = project(tmp_path, "old-list")
    env_plain = project(tmp_path, "plain-list")
    env_missing = project(tmp_path, "missing-list")
    registry = ProjectRegistry()
    targets = {
        alias: registry.register(alias, env)
        for alias, env in (
            ("short", env_short),
            ("old", env_old),
            ("plain", env_plain),
            ("missing", env_missing),
        )
    }
    short_name = f"devlegate-{targets['short'].locator.state_key[:8]}.service"
    old_name = f"devlegate-{targets['old'].locator.state_key}.service"
    for alias, name in (("short", short_name), ("old", old_name)):
        target = targets[alias]
        SQLiteRuntimeStore(
            target.locator.state_dir, target.locator.state_key
        ).establish_systemd_authority(
            unit_name=name,
            state_key=target.locator.state_key,
            env_file=target.env_file,
            repository=target.repo,
        )
    env_missing.unlink()

    assert (
        cli._project_command(
            Namespace(project_action="list", output_format="table")
        )
        == 0
    )
    table = capsys.readouterr().out
    assert short_name in table
    assert old_name in table
    assert "plain-list/.env" in table
    assert "missing-list/.env" in table

    assert (
        cli._project_command(
            Namespace(project_action="list", output_format="json")
        )
        == 0
    )
    rows = json.loads(capsys.readouterr().out)["projects"]
    by_alias = {row["alias"]: row for row in rows}
    assert by_alias["short"]["unit"] == short_name
    assert by_alias["old"]["unit"] == old_name
    assert by_alias["plain"]["unit"] == "-"
    assert by_alias["missing"] == {
        "alias": "missing",
        "env": str(env_missing),
        "state": "missing",
        "unit": "-",
    }

def test_project_alias_rename_does_not_change_systemd_identity(
    tmp_path: Path, monkeypatch
) -> None:
    env = project(tmp_path, "rename-unit")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    registry = ProjectRegistry()
    target = registry.register("rslab2", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    store = SQLiteRuntimeStore(target.locator.state_dir, target.locator.state_key)
    store.establish_systemd_authority(
        unit_name=unit,
        state_key=target.locator.state_key,
        env_file=target.env_file,
        repository=target.repo,
    )

    registry.rename("rslab2", "ratil")

    assert (
        registry.target_for_alias("ratil").locator.state_key
        == target.locator.state_key
    )
    assert store.supervision_authority()["unit_name"] == unit

def test_start_systemd_reprovisions_persisted_legacy_name(tmp_path, monkeypatch):
    env = project(tmp_path, "legacy-reprovision")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("legacy", env)
    legacy = f"devlegate-{target.locator.state_key}.service"
    store = SQLiteRuntimeStore(target.locator.state_dir, target.locator.state_key)
    store.establish_systemd_authority(
        unit_name=legacy,
        state_key=target.locator.state_key,
        env_file=target.env_file,
        repository=target.repo,
    )
    calls: list[tuple[str, str | None]] = []

    class FakeSupervisor:
        def install(self, _locator, _env_file, *, name=None, allow_legacy=False):
            calls.append(("install", name))
            return tmp_path / "units" / (name or "unexpected.service")

        def start(self, _locator, *, name=None):
            calls.append(("start", name))

    monkeypatch.setattr(cli, "SystemdSupervisor", FakeSupervisor)

    assert cli._start_systemd(target) == 0
    assert calls == [("install", legacy), ("start", legacy)]
    assert store.supervision_authority()["unit_name"] == legacy

LIFECYCLE_REQUEST = "canonical-request"
OLD_INSTANCE = "old-instance"
NEW_INSTANCE = "new-instance"
OLD_PID = 4242
NEW_PID = 4343


class LifecycleSupervisor:
    """Faithful manager double for the exact-unit lifecycle boundary."""

    def __init__(
        self, locator: RuntimeLocator, unit: str, *, active: bool = True,
        failure: str | None = None,
    ) -> None:
        self.locator = locator
        self.unit = unit
        self.unit_directory = unit_path(locator).parent
        self.failure = failure
        self.calls: list[tuple[str, str | None]] = []
        self.fields = self._fields(OLD_PID if active else 0)

    @staticmethod
    def _fields(pid: int) -> dict[str, str]:
        return {
            "LoadState": "loaded",
            "ActiveState": "active" if pid else "inactive",
            "MainPID": str(pid),
            "Job": "0",
        }

    def _write(self, state: str, **extra: object) -> None:
        write_lifecycle_receipt(self.locator, {
            "request_id": LIFECYCLE_REQUEST,
            "instance_id": OLD_INSTANCE,
            "action": "restart" if state in {"retired", "handoff"} else "stop",
            "state": state,
            **extra,
        })

    def inspect(self, _locator, *, name=None, **_kwargs):
        self.calls.append(("inspect", name))
        return True

    def lifecycle_state(self, name):
        self.calls.append(("lifecycle_state", name))
        return {**self.fields, "FragmentPath": str(
            unit_path(self.locator, self.unit_directory, name=name)
        )}

    def observe_unit(self, name):
        self.calls.append(("observe_unit", name))
        fragment = getattr(self, "fragment_path", None)
        if fragment is None:
            fragment = unit_path(self.locator, self.unit_directory, name=name)
        return {**self.fields, "FragmentPath": str(fragment)}

    def stop(self, _locator, *, name=None):
        self.calls.append(("stop", name))
        if self.failure == "stop":
            raise cli.SystemdSupervisorError("systemctl stop failed")
        self.fields["ActiveState"] = "deactivating"
        self._write("completed")

    def wait_stopped(self, name):
        self.calls.append(("wait_stopped", name))
        self.fields = self._fields(0)
        self._write("completed")

    def submit_restart(self, name):
        self.calls.append(("submit_restart", name))
        self.fields = self._fields(NEW_PID)
        self._write("retired")

    def restart(self, _locator, *, name=None):
        self.calls.append(("restart", name))
        if self.failure == "restart":
            raise cli.SystemdSupervisorError("systemctl restart failed")
        self.fields = self._fields(NEW_PID)
        self._write("retired")


def _lifecycle_support(
    env: Path, unit: str, monkeypatch, *, active: bool = True,
    failure: str | None = None, socket: bool = True,
    authority: bool | None = None,
) -> tuple[RuntimeLocator, LifecycleSupervisor]:
    locator = RuntimeLocator.from_env(env)
    supervisor = LifecycleSupervisor(locator, unit, active=active, failure=failure)
    locator.socket_path.parent.mkdir(parents=True, exist_ok=True)
    if socket:
        locator.socket_path.touch()
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    present = (
        (lambda _self: authority) if authority is not None
        else (lambda _self: supervisor.fields["ActiveState"] == "active")
    )
    monkeypatch.setattr(cli.RuntimeLocator, "daemon_authority_present", present)
    return locator, supervisor


def _persist_lifecycle_authority(env: Path, unit: str) -> SQLiteRuntimeStore:
    locator = RuntimeLocator.from_env(env)
    store = SQLiteRuntimeStore(locator.state_dir, locator.state_key)
    store.establish_systemd_authority(
        unit_name=unit,
        state_key=locator.state_key,
        env_file=env.resolve(),
        repository=locator.repo,
    )
    return store


def _install_lifecycle_request(monkeypatch, supervisor: LifecycleSupervisor) -> list:
    calls: list[tuple[str, object]] = []

    def request(_path, method, payload=None, *, timeout=2.0, **_kwargs):
        calls.append((method, payload))
        if method in {"stop", "restart"}:
            result = {
                "accepted": True,
                "request_id": LIFECYCLE_REQUEST,
                "instance_id": OLD_INSTANCE,
                "pid": OLD_PID,
                "workers": {"active": 0},
                "force": payload.get("force") is True,
            }
            if supervisor.failure == "restart":
                supervisor._write("failed", error="systemctl restart failed")
            elif method == "restart":
                supervisor.submit_restart(supervisor.unit)
            return result
        assert method == "ping"
        manager_pid = int(supervisor.fields["MainPID"])
        return {
            "service": "devlegate",
            "protocol_version": 1,
            "instance_id": OLD_INSTANCE if manager_pid == OLD_PID else NEW_INSTANCE,
            "pid": manager_pid or NEW_PID,
            "ready": True,
        }

    monkeypatch.setattr(cli, "request", request)
    return calls


def _managed_registration(locator: RuntimeLocator) -> Path:
    path = unit_path(locator)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{MANAGED_MARKER}\n# state_key={locator.state_key}\n[Service]\n"
    )
    return path


def _observation(
    locator: RuntimeLocator, unit: str, *, active: bool = True,
    pid: int = OLD_PID, fragment: Path | str | None = None, job: str = "0",
) -> str:
    selected = unit_path(locator, name=unit) if fragment is None else fragment
    fields = {
        "LoadState": "loaded",
        "ActiveState": "active" if active else "inactive",
        "MainPID": str(pid),
        "Job": job,
        "FragmentPath": str(selected),
        "DropInPaths": "",
        "NeedDaemonReload": "no",
        "ExecStart": "/usr/bin/true",
        "KillMode": "mixed",
        "KillSignal": "SIGTERM",
        "TimeoutStopUSec": "infinity",
        "Restart": "no",
    }
    return "\n".join(f"{key}={value}" for key, value in fields.items())


def _manager_environment(command: list[str], value: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(command, 0, value, "")


def _real_lifecycle_supervisor(
    monkeypatch, observation, calls: list[list[str]],
) -> SystemdSupervisor:
    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "show-environment":
            return _manager_environment(command)
        if command[2] == "show":
            return subprocess.CompletedProcess(command, 0, observation(), "")
        raise AssertionError(f"unexpected manager action: {command}")

    supervisor = SystemdSupervisor(runner=runner)
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    return supervisor


def lifecycle_over_persisted_unit(
    env: Path, unit: str, monkeypatch, capsys
) -> list[tuple[str, str | None]]:
    store = _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(env, unit, monkeypatch, socket=False)
    _install_lifecycle_request(monkeypatch, supervisor)

    assert cli._stop_service(env, "table") == 0
    assert cli._restart_service(env, "table") == 0

    assert supervisor.calls == [
        ("inspect", unit),
        ("lifecycle_state", unit),
        ("lifecycle_state", unit),
        ("stop", unit),
        ("wait_stopped", unit),
        ("inspect", unit),
        ("lifecycle_state", unit),
        ("observe_unit", unit),
        ("restart", unit),
        ("lifecycle_state", unit),
    ]
    assert capsys.readouterr().out.splitlines() == [
        "service stopped",
        "service restarted",
    ]
    assert store.supervision_authority()["unit_name"] == unit
    return supervisor.calls

def test_top_level_lifecycle_uses_persisted_legacy_unit_name(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "legacy-lifecycle")
    locator = RuntimeLocator.from_env(env)
    legacy = f"devlegate-{locator.state_key}.service"
    compact = f"devlegate-{locator.state_key[:8]}.service"

    calls = lifecycle_over_persisted_unit(env, legacy, monkeypatch, capsys)

    assert legacy != compact
    assert compact not in {name for _action, name in calls}

def test_top_level_lifecycle_uses_persisted_compact_unit_name(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "compact-lifecycle")
    locator = RuntimeLocator.from_env(env)
    compact = f"devlegate-{locator.state_key[:8]}.service"

    calls = lifecycle_over_persisted_unit(env, compact, monkeypatch, capsys)

    assert all(name == compact for _action, name in calls)

@pytest.mark.parametrize("action", ["stop", "restart"])
def test_top_level_lifecycle_systemd_failure_is_concise_cli_error(
    tmp_path, monkeypatch, capsys, action
) -> None:
    env = project(tmp_path, f"failing-{action}")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("failing", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    if action == "stop":
        _locator, supervisor = _lifecycle_support(
            env, unit, monkeypatch, failure="stop",
        )
        _install_lifecycle_request(monkeypatch, supervisor)
    else:
        _locator, supervisor = _lifecycle_support(
            env, unit, monkeypatch, active=False, failure="restart", socket=False,
        )
        monkeypatch.setattr(
            cli, "request",
            lambda *_args, **_kwargs: pytest.fail("restart failure used service IPC"),
        )
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), action]
    )

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert f"systemctl {action} failed" in captured.err
    assert "Traceback" not in captured.err
    assert "Traceback" not in captured.out
    assert "service restarted" not in captured.out

def test_plain_managed_restart_does_not_require_service_ipc(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "plain-restart")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("plain", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(
        env, unit, monkeypatch, active=False, socket=False,
    )
    ipc_calls = []

    def ping_only(_path, method, payload=None, **_kwargs):
        ipc_calls.append((method, payload))
        assert method == "ping"
        return {
            "service": "devlegate",
            "protocol_version": 1,
            "instance_id": NEW_INSTANCE,
            "pid": NEW_PID,
            "ready": True,
        }

    monkeypatch.setattr(cli, "request", ping_only)
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart"]
    )

    assert cli.main() == 0
    assert supervisor.calls == [
        ("inspect", unit),
        ("lifecycle_state", unit),
        ("observe_unit", unit),
        ("restart", unit),
        ("lifecycle_state", unit),
    ]
    assert ipc_calls == [("ping", None)]
    assert capsys.readouterr().out == "service restarted\n"

def test_forced_managed_restart_admits_then_restarts_exact_unit(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "forced-restart")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("forced", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(env, unit, monkeypatch)
    ipc_calls = _install_lifecycle_request(monkeypatch, supervisor)
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart", "--force"]
    )

    assert cli.main() == 0
    assert ("restart", {
        "force": True,
        "expected_instance_id": OLD_INSTANCE,
        "expected_pid": OLD_PID,
    }) in ipc_calls
    assert supervisor.calls == [
        ("inspect", unit),
        ("lifecycle_state", unit),
        ("submit_restart", unit),
        ("lifecycle_state", unit),
    ]
    assert capsys.readouterr().out == "service restarted\n"


def test_managed_restart_refuses_idle_unit_with_live_ipc_owner(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "idle-with-ipc")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("idle", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(
        env, unit, monkeypatch, active=False,
    )
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: pytest.fail("idle restart used service IPC"),
    )
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart"]
    )

    assert cli.main() == 1
    assert "not proved quiescent" in capsys.readouterr().err
    assert ("observe_unit", unit) not in supervisor.calls
    assert ("restart", unit) not in supervisor.calls


def test_managed_restart_refuses_live_owner_without_ipc(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "live-without-ipc")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("live", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(
        env, unit, monkeypatch, socket=False, authority=False,
    )
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: pytest.fail("live restart used service IPC"),
    )
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart"]
    )

    assert cli.main() == 1
    assert "retirement is unproven" in capsys.readouterr().err
    assert ("restart", unit) not in supervisor.calls
    assert ("submit_restart", unit) not in supervisor.calls


def test_managed_restart_refuses_busy_owner_without_signal(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "busy-owner")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("busy", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(env, unit, monkeypatch)
    supervisor.fields["Job"] = "install"
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: pytest.fail("busy restart used service IPC"),
    )
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart"]
    )

    assert cli.main() == 1
    assert "state is busy" in capsys.readouterr().err
    assert ("restart", unit) not in supervisor.calls


def test_managed_restart_refuses_foreign_manager_unit(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "foreign-unit")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("foreign", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(
        env, unit, monkeypatch, active=False, socket=False,
    )
    supervisor.fragment_path = tmp_path / "units" / unit
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart"]
    )

    assert cli.main() == 1
    assert "not proved quiescent" in capsys.readouterr().err
    assert ("restart", unit) not in supervisor.calls


@pytest.mark.parametrize("stale", ["pid", "fragment"])
def test_systemd_stop_refuses_stale_manager_observation_without_signal(
    tmp_path, monkeypatch, capsys, stale
) -> None:
    env = project(tmp_path, f"stale-{stale}")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register(stale, env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _managed_registration(locator)
    calls: list[list[str]] = []
    shows = {"count": 0}
    fragment = unit_path(locator, name=unit)
    foreign = tmp_path / "units" / unit

    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "show-environment":
            return _manager_environment(command)
        if command[2] == "show":
            shows["count"] += 1
            if shows["count"] == 1:
                return subprocess.CompletedProcess(
                    command, 0, _observation(locator, unit, fragment=fragment), "",
                )
            pid = 777 if stale == "pid" else OLD_PID
            selected = foreign if stale == "fragment" else fragment
            return subprocess.CompletedProcess(
                command, 0, _observation(
                    locator, unit, pid=pid, fragment=selected,
                ),
                "",
            )
        raise AssertionError(f"manager signal after stale observation: {command}")

    supervisor = SystemdSupervisor(runner=runner)
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: {
            "accepted": True,
            "service": "devlegate",
            "protocol_version": 1,
            "request_id": LIFECYCLE_REQUEST,
            "instance_id": OLD_INSTANCE,
            "pid": OLD_PID,
            "workers": {"active": 0},
        },
    )
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "stop"])

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert f"admitted ({LIFECYCLE_REQUEST})" in captured.err
    assert "systemd outcome uncertain" in captured.err
    assert "service stopped" not in captured.out
    assert not any(call[0] in {"stop", "--no-block"} for call in calls)


@pytest.mark.parametrize("action", ["stop", "restart"])
@pytest.mark.parametrize("force", [False, True])
def test_managed_lifecycle_refuses_wrong_ipc_recipient_before_mutation(
    tmp_path, monkeypatch, capsys, action, force
):
    env = project(tmp_path, f"wrong-recipient-{action}-{force}")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register(action, env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(env, unit, monkeypatch)
    ipc_calls = []

    def request(_path, method, payload=None, **_kwargs):
        ipc_calls.append((method, payload))
        assert method == "ping"
        return {
            "service": "devlegate",
            "protocol_version": 1,
            "instance_id": NEW_INSTANCE,
            "pid": 777,
            "ready": True,
        }

    monkeypatch.setattr(cli, "request", request)
    argv = ["devlegate", "--env", str(env), action]
    if force:
        argv.append("--force")
    monkeypatch.setattr(sys, "argv", argv)

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert "not the live service owner" in captured.err
    assert "Traceback" not in captured.err
    assert [method for method, _payload in ipc_calls] == ["ping"]
    assert not any(
        call[0] in {"stop", "restart", "submit_restart"} for call in supervisor.calls
    )


def test_managed_lifecycle_binds_exact_recipient_and_keeps_canonical_request(
    tmp_path, monkeypatch, capsys
):
    env = project(tmp_path, "bound-recipient")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register("bound", env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(env, unit, monkeypatch)
    ipc_calls = []

    def request(_path, method, payload=None, **_kwargs):
        ipc_calls.append((method, payload))
        if method == "ping":
            return {
                "service": "devlegate",
                "protocol_version": 1,
                "instance_id": OLD_INSTANCE,
                "pid": OLD_PID,
                "ready": True,
            }
        assert method == "stop"
        return {
            "accepted": True,
            "request_id": LIFECYCLE_REQUEST,
            "instance_id": OLD_INSTANCE,
            "pid": OLD_PID,
            "workers": {"active": 0},
            "force": True,
        }

    monkeypatch.setattr(cli, "request", request)
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "stop", "--force"])

    assert cli.main() == 0
    assert capsys.readouterr().out == "service stopped\n"
    assert ipc_calls == [
        ("ping", None),
        ("stop", {
            "force": True,
            "expected_instance_id": OLD_INSTANCE,
            "expected_pid": OLD_PID,
        }),
    ]
    assert ("stop", unit) in supervisor.calls
    receipt = read_lifecycle_receipt(
        locator, instance_id=OLD_INSTANCE, request_id=LIFECYCLE_REQUEST,
    )
    assert receipt["state"] == "completed"


def test_idle_registered_unit_uses_live_direct_owner_without_manager_signal(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "idle-direct-owner")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register("idle-direct", env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _managed_registration(locator)
    locator.socket_path.parent.mkdir(parents=True, exist_ok=True)
    locator.socket_path.touch()
    calls: list[list[str]] = []

    def observation():
        return _observation(
            locator, unit, active=False, pid=0,
            fragment=unit_path(locator, name=unit),
        )

    _real_lifecycle_supervisor(monkeypatch, observation, calls)
    monkeypatch.setattr(
        cli.RuntimeLocator, "daemon_authority_present", lambda _self: True,
    )
    waited = []
    monkeypatch.setattr(
        cli, "_wait_for_service_stop",
        lambda _locator, request_id, instance_id: waited.append(
            (request_id, instance_id)
        ),
    )
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: {
            "accepted": True,
            "request_id": LIFECYCLE_REQUEST,
            "instance_id": OLD_INSTANCE,
            "pid": 999,
            "workers": {"active": 0},
        },
    )
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "stop"])

    assert cli.main() == 0
    assert capsys.readouterr().out == "service stopped\n"
    assert waited == [(LIFECYCLE_REQUEST, OLD_INSTANCE)]
    assert not any(
        call[0] in {"restart", "stop", "--no-block"} for call in calls
    )


@pytest.mark.parametrize("identity", ["foreign", "unavailable"])
def test_managed_systemd_owner_requires_loaded_identity_from_real_manager(
    tmp_path, monkeypatch, capsys, identity
) -> None:
    env = project(tmp_path, f"real-{identity}")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register(identity, env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _managed_registration(locator)
    fragment = tmp_path / "units" / unit if identity == "foreign" else ""
    calls: list[list[str]] = []

    def observation():
        return _observation(locator, unit, fragment=fragment)

    _real_lifecycle_supervisor(monkeypatch, observation, calls)
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: pytest.fail("lifecycle admitted without identity"),
    )
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "restart"])

    assert cli.main() == 1
    captured = capsys.readouterr()
    if identity == "foreign":
        assert f"points at {fragment}" in captured.err
    else:
        assert "not a verified live unit" in captured.err
    assert "Traceback" not in captured.err
    assert not any(
        call[0] in {"restart", "stop", "--no-block"} for call in calls
    )


def test_managed_live_restart_reports_admitted_uncertainty_after_real_observation(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "real-live-restart")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register("live-restart", env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _managed_registration(locator)
    calls: list[list[str]] = []
    admitted = {"value": False}

    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "show-environment":
            return _manager_environment(command)
        if command[2] == "show":
            if admitted["value"]:
                raise subprocess.TimeoutExpired(command, kwargs.get("timeout", 5))
            return subprocess.CompletedProcess(
                command, 0,
                _observation(locator, unit, pid=OLD_PID, fragment=unit_path(
                    locator, name=unit,
                )),
                "",
            )
        raise AssertionError(f"unexpected manager action: {command}")

    supervisor = SystemdSupervisor(runner=runner)
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    monkeypatch.setattr(
        cli.RuntimeLocator, "daemon_authority_present", lambda _self: True,
    )

    def lifecycle_request(_path, method, *_args, **_kwargs):
        if method == "restart":
            admitted["value"] = True
            write_lifecycle_receipt(locator, {
                "request_id": LIFECYCLE_REQUEST,
                "instance_id": OLD_INSTANCE,
                "action": "restart",
                "state": "retired",
            })
            return {
                "accepted": True,
                "request_id": LIFECYCLE_REQUEST,
                "instance_id": OLD_INSTANCE,
                "pid": OLD_PID,
            }
        assert method == "ping"
        return {
            "service": "devlegate",
            "protocol_version": 1,
            "instance_id": NEW_INSTANCE if admitted["value"] else OLD_INSTANCE,
            "pid": NEW_PID if admitted["value"] else OLD_PID,
            "ready": True,
        }

    monkeypatch.setattr(cli, "request", lifecycle_request)
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "restart"])

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert f"admitted ({LIFECYCLE_REQUEST})" in captured.err
    assert "systemd outcome uncertain" in captured.err
    assert "Traceback" not in captured.err
    assert "service restarted" not in captured.out
    assert not any(
        call[0] in {"restart", "stop", "--no-block"} for call in calls
    )


def test_managed_live_restart_accepts_exact_transient_identity(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "transient-restart")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "runtime"))
    ProjectRegistry().register("transient", env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    transient = transient_unit_path(unit)
    assert transient is not None
    _persist_lifecycle_authority(env, unit)
    _managed_registration(locator)
    calls: list[list[str]] = []
    admitted = {"value": False}

    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "show-environment":
            return _manager_environment(command)
        if command[2] == "show":
            pid = NEW_PID if admitted["value"] else OLD_PID
            return subprocess.CompletedProcess(
                command, 0, _observation(
                    locator, unit, pid=pid, fragment=transient,
                ),
                "",
            )
        raise AssertionError(f"unexpected manager action: {command}")

    supervisor = SystemdSupervisor(runner=runner)
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    monkeypatch.setattr(
        cli.RuntimeLocator, "daemon_authority_present", lambda _self: True,
    )

    def lifecycle_request(_path, method, *_args, **_kwargs):
        if method == "restart":
            admitted["value"] = True
            write_lifecycle_receipt(locator, {
                "request_id": LIFECYCLE_REQUEST,
                "instance_id": OLD_INSTANCE,
                "action": "restart",
                "state": "retired",
            })
            return {
                "accepted": True,
                "request_id": LIFECYCLE_REQUEST,
                "instance_id": OLD_INSTANCE,
                "pid": OLD_PID,
            }
        assert method == "ping"
        return {
            "service": "devlegate",
            "protocol_version": 1,
            "instance_id": NEW_INSTANCE if admitted["value"] else OLD_INSTANCE,
            "pid": NEW_PID if admitted["value"] else OLD_PID,
            "ready": True,
        }

    monkeypatch.setattr(cli, "request", lifecycle_request)
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "restart"])

    assert cli.main() == 0
    assert capsys.readouterr().out == "service restarted\n"
    assert not any(
        call[0] in {"restart", "stop", "--no-block"} for call in calls
    )


def test_managed_quiescent_restart_reports_uncertainty_after_real_submission(
    tmp_path, monkeypatch, capsys
) -> None:
    env = project(tmp_path, "real-quiescent-restart")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ProjectRegistry().register("quiescent", env)
    locator = RuntimeLocator.from_env(env)
    unit = cli.unit_name(locator)
    _persist_lifecycle_authority(env, unit)
    _managed_registration(locator)
    calls: list[list[str]] = []
    submitted = {"value": False}

    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "show-environment":
            return _manager_environment(command)
        if command[2] == "show":
            if submitted["value"]:
                raise subprocess.TimeoutExpired(command, kwargs.get("timeout", 5))
            return subprocess.CompletedProcess(
                command, 0, _observation(
                    locator, unit, active=False, pid=0,
                    fragment=unit_path(locator, name=unit),
                ),
                "",
            )
        if command[2] == "restart":
            submitted["value"] = True
            return subprocess.CompletedProcess(command, 0, "", "")
        raise AssertionError(f"unexpected manager action: {command}")

    supervisor = SystemdSupervisor(runner=runner)
    supervisor.wait_ready = lambda *_args, **_kwargs: None
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    monkeypatch.setattr(
        cli.RuntimeLocator, "daemon_authority_present", lambda _self: False,
    )
    monkeypatch.setattr(
        cli, "request",
        lambda *_args, **_kwargs: {
            "service": "devlegate", "instance_id": NEW_INSTANCE,
            "pid": NEW_PID, "ready": True,
        },
    )
    monkeypatch.setattr(sys, "argv", ["devlegate", "--env", str(env), "restart"])

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert "service restart systemd outcome uncertain" in captured.err
    assert "admitted" not in captured.err
    assert "Traceback" not in captured.err
    assert "service restarted" not in captured.out
    assert [call for call in calls if call[0] == "restart"] == [["restart", unit]]

@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            IPCClientError(
                "service error: restart payload fields are invalid",
                application=True,
                code="invalid_request",
            ),
            "installed CLI and daemon protocol versions differ",
        ),
        (
            IPCClientError(
                "service error: restart conflicts with an active stop",
                application=True,
                code="application_error",
            ),
            "restart conflicts with an active stop",
        ),
    ],
)
def test_forced_managed_restart_reports_skew_without_kill_fallback(
    tmp_path, monkeypatch, capsys, error, expected
) -> None:
    env = project(tmp_path, "forced-restart-error")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = ProjectRegistry().register("forced", env)
    unit = f"devlegate-{target.locator.state_key[:8]}.service"
    _persist_lifecycle_authority(env, unit)
    _locator, supervisor = _lifecycle_support(env, unit, monkeypatch)
    def reject_lifecycle(_path, method, *_args, **_kwargs):
        if method == "ping":
            return {
                "service": "devlegate",
                "protocol_version": 1,
                "instance_id": OLD_INSTANCE,
                "pid": OLD_PID,
                "ready": True,
            }
        raise error

    monkeypatch.setattr(cli, "request", reject_lifecycle)
    monkeypatch.setattr(
        sys, "argv", ["devlegate", "--env", str(env), "restart", "--force"]
    )

    assert cli.main() == 1
    assert expected in capsys.readouterr().err
    assert ("restart", unit) not in supervisor.calls
    assert ("submit_restart", unit) not in supervisor.calls

def test_project_remove_refuses_unmanaged_unit_and_keeps_alias(
    tmp_path: Path, monkeypatch
) -> None:
    env = project(tmp_path, "unmanaged")
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    registry = ProjectRegistry()
    target = registry.register("foo", env)
    path = unit_path(target.locator)
    path.parent.mkdir(parents=True)
    path.write_text("[Service]\nExecStart=other\n")

    with pytest.raises(cli.DevlegateError, match="unmanaged"):
        cli._project_command(
            Namespace(project_action="remove", alias="@foo", output_format="table")
        )
    assert registry.target_for_alias("foo").env_file == canonical_env_path(env)

def test_project_remove_unit_failure_keeps_alias(tmp_path: Path, monkeypatch) -> None:
    env = project(tmp_path, "unit-failure")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    registry = ProjectRegistry()
    registry.register("foo", env)

    class FailingSupervisor:
        def inspect(self, _locator, **_kwargs):
            return True

        def status(self, _locator):
            return False

        def remove(self, _locator, **_kwargs):
            raise cli.SystemdSupervisorError("remove failed")

    monkeypatch.setattr(cli, "SystemdSupervisor", FailingSupervisor)
    with pytest.raises(cli.DevlegateError, match="remove failed"):
        cli._project_command(
            Namespace(project_action="remove", alias="@foo", output_format="table")
        )
    assert registry.target_for_alias("foo").env_file == canonical_env_path(env)

def test_project_remove_removes_only_managed_unit_and_keeps_other_project(
    tmp_path: Path, monkeypatch
) -> None:
    env_a = project(tmp_path, "unit-a")
    env_b = project(tmp_path, "unit-b")
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    registry = ProjectRegistry()
    target_a = registry.register("a", env_a)
    target_b = registry.register("b", env_b)
    unit_a = unit_path(target_a.locator)
    unit_b = unit_path(target_b.locator)
    unit_a.parent.mkdir(parents=True)
    unit_a.write_text(render_unit(target_a.locator, env_a))
    unit_b.write_text(render_unit(target_b.locator, env_b))

    calls: list[list[str]] = []

    def runner(command: list[str], **_: object):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(
        cli, "SystemdSupervisor", lambda: SystemdSupervisor(runner=runner)
    )
    assert cli._project_command(
        Namespace(project_action="remove", alias="@a", output_format="table")
    ) == 0

    assert not unit_a.exists()
    assert unit_b.exists()
    assert registry.target_for_alias("b").env_file == canonical_env_path(env_b)
    assert any(call[-1] == "daemon-reload" for call in calls)
