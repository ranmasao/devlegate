# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import devlegate.cli as cli
from devlegate.host_installation import (
    HostInstallation,
    HostInstallationError,
    installation_path,
    read,
    write,
)
from devlegate.launcher import LaunchCommand
from devlegate.project_registry import ProjectRegistry
from devlegate.runtime_locator import RuntimeLocator
from devlegate.runtime_store import SQLiteRuntimeStore
from devlegate.systemd_supervisor import (
    MANAGED_MARKER,
    SystemdSupervisor,
    render_unit,
    unit_name,
)


def test_installation_record_round_trips_and_is_private(tmp_path: Path):
    path = tmp_path / "config" / "devlegate" / "installation.json"

    write(path, HostInstallation("internal"))

    assert read(path) == HostInstallation("internal")
    assert path.stat().st_mode & 0o777 == 0o600
    assert json.loads(path.read_text()) == {"version": 1, "supervisor": "internal"}


@pytest.mark.parametrize(
    "value",
    [
        {"version": 2, "supervisor": "internal"},
        {"version": 1, "supervisor": "unknown"},
        {"version": 1, "supervisor": "internal", "extra": True},
        [],
    ],
)
def test_invalid_installation_record_fails_closed(tmp_path: Path, value):
    path = tmp_path / "installation.json"
    path.write_text(json.dumps(value))

    with pytest.raises(HostInstallationError):
        read(path)


def test_top_level_install_and_uninstall_are_not_commands(monkeypatch):
    parser = cli.build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["install", "--supervisor", "internal"])
    with pytest.raises(SystemExit):
        parser.parse_args(["uninstall"])


def test_host_install_internal_is_idempotent_and_rejects_change(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["devlegate", "host", "install", "--supervisor", "internal"],
    )

    assert cli.main() == 0
    assert cli.main() == 0
    assert "already installed" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["devlegate", "host", "install", "--supervisor", "systemd"],
    )
    assert cli.main() == 1
    assert read() == HostInstallation("internal")


def test_systemd_preflight_failure_does_not_commit_record(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    class Unavailable:
        def probe_user_manager(self):
            raise cli.SystemdSupervisorError("systemd user manager is unavailable")

    monkeypatch.setattr(cli, "SystemdSupervisor", Unavailable)
    monkeypatch.setattr(
        sys,
        "argv",
        ["devlegate", "host", "install", "--supervisor", "systemd"],
    )

    assert cli.main() == 1
    assert not installation_path().exists()


def test_host_uninstall_requires_empty_registry(monkeypatch, tmp_path, capsys):
    config = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    write(installation_path(), HostInstallation("internal"))
    registry = ProjectRegistry()
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    registry.path.write_text(
        json.dumps({"version": 1, "projects": {"stale": {"env": "/missing/.env"}}})
    )

    monkeypatch.setattr(sys, "argv", ["devlegate", "host", "uninstall"])

    assert cli.main() == 1
    assert installation_path().exists()
    assert "@stale" in capsys.readouterr().err


def test_host_uninstall_removes_only_record(monkeypatch, tmp_path):
    config = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    write(installation_path(), HostInstallation("internal"))
    registry = ProjectRegistry()
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    registry.path.write_text(json.dumps({"version": 1, "projects": {}}))
    retained = tmp_path / "state" / "runtime.sqlite3"
    retained.parent.mkdir()
    retained.write_text("retained")

    monkeypatch.setattr(sys, "argv", ["devlegate", "host", "uninstall"])

    assert cli.main() == 0
    assert not installation_path().exists()
    assert retained.read_text() == "retained"


def test_host_uninstall_delete_failure_preserves_record(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    write(installation_path(), HostInstallation("internal"))
    registry = ProjectRegistry()
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    registry.path.write_text(json.dumps({"version": 1, "projects": {}}))
    monkeypatch.setattr(
        cli,
        "remove_installation",
        lambda _path: (_ for _ in ()).throw(
            HostInstallationError("delete failed")
        ),
    )
    monkeypatch.setattr(sys, "argv", ["devlegate", "host", "uninstall"])

    assert cli.main() == 1
    assert read() == HostInstallation("internal")


def test_host_uninstall_rejects_residual_managed_unit(monkeypatch, tmp_path):
    config = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    write(installation_path(), HostInstallation("systemd"))
    registry = ProjectRegistry()
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    registry.path.write_text(json.dumps({"version": 1, "projects": {}}))
    units = config / "systemd" / "user"
    units.mkdir(parents=True)

    residual = units / f"devlegate-{'a' * 64}.service"
    residual.write_text(f"{MANAGED_MARKER}\n# state_key={'a' * 64}\n")
    monkeypatch.setattr(sys, "argv", ["devlegate", "host", "uninstall"])

    assert cli.main() == 1
    assert installation_path().exists()


def test_systemd_default_start_never_uses_internal_background(monkeypatch, tmp_path):
    target = cli.ProjectTarget(
        "foo",
        tmp_path / ".env",
        tmp_path,
        RuntimeLocator(tmp_path, tmp_path / "state", "a" * 64),
    )
    calls: list[str] = []

    class FakeSupervisor:
        unit_directory = tmp_path / "units"

        def probe_user_manager(self):
            calls.append("probe")

        def install(self, locator, env, **_kwargs):
            calls.append("install")
            return self.unit_directory / unit_name(locator)

        def start(self, locator, **_kwargs):
            calls.append("start")

        def inspect(self, locator, **_kwargs):
            calls.append("inspect")
            return False

    monkeypatch.setattr(cli, "SystemdSupervisor", FakeSupervisor)
    monkeypatch.setattr(cli, "_project_target", lambda **_: target)
    monkeypatch.setattr(cli, "_healthy_service", lambda _env: None)
    monkeypatch.setattr(
        cli,
        "_host_installation",
        lambda *, required=True: HostInstallation("systemd"),
    )
    monkeypatch.setattr(
        cli,
        "_start_background",
        lambda _env: pytest.fail("internal fallback"),
    )

    assert (
        cli._run_default_command(
            project_alias=None, service_env=target.env_file, startup_fd=None
        )
        == 0
    )
    assert calls == ["inspect", "probe", "install", "start"]


def test_systemd_start_adopts_missing_host_record_after_success(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = cli.ProjectTarget(
        "foo",
        tmp_path / ".env",
        tmp_path,
        RuntimeLocator(tmp_path, tmp_path / "state", "a" * 64),
    )
    calls: list[str] = []

    class FakeSupervisor:
        def install(self, _locator, _env_file, **_kwargs):
            calls.append("install")
            return tmp_path / "units" / unit_name(target.locator)

        def start(self, _locator, **_kwargs):
            calls.append("start")

    monkeypatch.setattr(cli, "SystemdSupervisor", FakeSupervisor)
    monkeypatch.setattr(cli, "_project_target", lambda **_kwargs: target)

    assert cli._start_systemd(target) == 0
    assert calls == ["install", "start"]
    assert read() == HostInstallation("systemd")
    assert (
        str(tmp_path / "units" / unit_name(target.locator))
        in capsys.readouterr().out
    )


def test_systemd_start_failure_does_not_adopt_host_record(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = cli.ProjectTarget(
        "foo",
        tmp_path / ".env",
        tmp_path,
        RuntimeLocator(tmp_path, tmp_path / "state", "a" * 64),
    )

    class FakeSupervisor:
        def install(self, _locator, _env_file, **_kwargs):
            return tmp_path / "units" / unit_name(target.locator)

        def start(self, _locator, **_kwargs):
            raise cli.SystemdSupervisorError("start failed")

    monkeypatch.setattr(cli, "SystemdSupervisor", FakeSupervisor)

    with pytest.raises(cli.DevlegateError, match="start failed"):
        cli._start_systemd(target)
    assert not installation_path().exists()


def test_systemd_start_retries_reload_before_start_or_host_adoption(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = cli.ProjectTarget(
        "foo", tmp_path / ".env", tmp_path,
        RuntimeLocator(tmp_path, tmp_path / "state", "a" * 64),
    )
    directory = tmp_path / "units"
    directory.mkdir()
    path = directory / unit_name(target.locator)
    path.write_text(render_unit(
        target.locator, target.env_file,
        launcher=LaunchCommand.executable(Path("/old/devlegate")),
    ))
    calls = []
    reload_succeeds = False

    def runner(command, **_kwargs):
        calls.append(command[2:])
        if command[2] == "daemon-reload" and not reload_succeeds:
            return subprocess.CompletedProcess(command, 1, "", "reload failed")
        return subprocess.CompletedProcess(command, 0, "", "")

    supervisor = SystemdSupervisor(unit_directory=directory, runner=runner)
    monkeypatch.setattr(cli, "SystemdSupervisor", lambda: supervisor)
    monkeypatch.setattr(supervisor, "wait_ready", lambda *_args, **_kwargs: None)

    for _attempt in range(2):
        with pytest.raises(cli.DevlegateError, match="reload failed"):
            cli._start_systemd(target)
        assert not installation_path().exists()
        assert SQLiteRuntimeStore(
            target.locator.state_dir, target.locator.state_key
        ).supervision_authority() is None
    assert calls == [[action] for _attempt in range(2)
                     for action in ("show-environment", "daemon-reload")]
    before_retry = path.stat()

    reload_succeeds = True
    assert cli._start_systemd(target) == 0
    assert path.stat() == before_retry
    assert calls[4:] == [
        ["show-environment"], ["daemon-reload"],
        ["show-environment"], ["start", path.name],
    ]
    assert read() == HostInstallation("systemd")


def test_systemd_start_rejects_conflicting_host_policy_before_rewrite(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    write(installation_path(), HostInstallation("internal"))
    target = cli.ProjectTarget(
        "foo",
        tmp_path / ".env",
        tmp_path,
        RuntimeLocator(tmp_path, tmp_path / "state", "a" * 64),
    )
    calls: list[str] = []

    class FakeSupervisor:
        def install(self, *_args, **_kwargs):
            calls.append("install")
            return tmp_path / "units" / unit_name(target.locator)

    monkeypatch.setattr(cli, "SystemdSupervisor", FakeSupervisor)

    with pytest.raises(cli.DevlegateError, match="internal supervision"):
        cli._start_systemd(target)
    assert calls == []
    assert read() == HostInstallation("internal")


def test_systemd_start_recovers_after_post_rewrite_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    target = cli.ProjectTarget(
        "foo",
        tmp_path / ".env",
        tmp_path,
        RuntimeLocator(tmp_path, tmp_path / "state", "a" * 64),
    )
    authority_name = unit_name(target.locator)
    store = SQLiteRuntimeStore(target.locator.state_dir, target.locator.state_key)
    store.establish_systemd_authority(
        unit_name=authority_name,
        state_key=target.locator.state_key,
        env_file=target.env_file,
        repository=target.repo,
    )
    starts = 0

    class RecoveringSupervisor:
        def classify(self, _locator, **_kwargs):
            return (
                cli.UnitClassification.RECONCILABLE
                if starts == 0
                else cli.UnitClassification.CURRENT
            )

        def install(self, _locator, _env_file, **_kwargs):
            return tmp_path / "units" / authority_name

        def start(self, locator, **kwargs):
            self.restart(locator, **kwargs)

        def restart(self, _locator, **_kwargs):
            nonlocal starts
            starts += 1
            if starts == 1:
                raise cli.SystemdSupervisorError("start failed after rewrite")

    monkeypatch.setattr(cli, "SystemdSupervisor", RecoveringSupervisor)

    with pytest.raises(cli.DevlegateError, match="start failed after rewrite"):
        cli._start_systemd(target)
    assert not installation_path().exists()
    assert store.supervision_authority()["unit_name"] == authority_name

    assert cli._start_systemd(target) == 0
    assert starts == 2
    assert read() == HostInstallation("systemd")
