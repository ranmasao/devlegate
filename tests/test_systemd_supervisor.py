# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations

import fcntl
import subprocess
from pathlib import Path

import pytest

from devlegate.ipc_client import IPCClientError
from devlegate.launcher import LaunchCommand
from devlegate.runtime_locator import RuntimeLocator
from devlegate.systemd_supervisor import (
    MANAGED_MARKER,
    SystemdSupervisor,
    SystemdSupervisorError,
    UnitClassification,
    notify_ready,
    render_unit,
    unit_name,
)


def locator(tmp_path: Path) -> RuntimeLocator:
    return RuntimeLocator(tmp_path / "repo", tmp_path / "state", "a" * 64)


def locator_pair(tmp_path: Path) -> tuple[RuntimeLocator, RuntimeLocator]:
    return (
        RuntimeLocator(tmp_path / "repo-a", tmp_path / "state-a", "a" * 64),
        RuntimeLocator(tmp_path / "repo-b", tmp_path / "state-b", "b" * 64),
    )


@pytest.mark.parametrize("state", ["unavailable", "starting", "unowned", "owned"])
def test_readiness_probes_authority_only_after_ready_ipc(tmp_path, monkeypatch, state):
    item = locator(tmp_path)
    item.lock_path.parent.mkdir(parents=True)
    with item.lock_path.open("w") as owner:
        if state == "owned":
            fcntl.flock(owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        calls = []
        real_presence = RuntimeLocator.daemon_authority_present

        def ping(_socket, method, **_kwargs):
            calls.append(method)
            if state == "unavailable":
                raise IPCClientError("endpoint is not available")
            return {"service": "devlegate", "ready": state != "starting"}

        def presence(self):
            assert calls == ["ping"]
            calls.append("authority")
            return real_presence(self)

        monkeypatch.setattr("devlegate.systemd_supervisor.request", ping)
        monkeypatch.setattr(RuntimeLocator, "daemon_authority_present", presence)
        clock = iter((0.0, 0.0, 2.0))
        supervisor = SystemdSupervisor(
            monotonic=lambda: next(clock), sleep=lambda _delay: None,
        )
        if state == "owned":
            supervisor.wait_ready(item, timeout=1)
        else:
            with pytest.raises(SystemdSupervisorError, match="did not become ready"):
                supervisor.wait_ready(item, timeout=1)
        assert calls == (
            ["ping"] if state in {"unavailable", "starting"}
            else ["ping", "authority"]
        )


def test_rendered_unit_has_external_ownership_contract(tmp_path: Path) -> None:
    value = render_unit(locator(tmp_path), tmp_path / "repo" / ".env")

    assert MANAGED_MARKER in value
    assert "Type=notify" in value
    assert "NotifyAccess=main" in value
    assert "Environment=DEVLEGATE_HOST_MODE=external" in value
    assert "Environment=DEVLEGATE_REQUIRE_NOTIFY=1" in value
    assert "DEVLEGATE_RESTART" not in value
    assert "KillMode=mixed" in value
    assert "TimeoutStopSec=infinity" in value
    assert "Restart=no" in value
    assert "service.log" not in value


def test_exec_start_is_absolute_and_safe_path_protected(tmp_path: Path) -> None:
    value = render_unit(
        locator(tmp_path),
        tmp_path / "repo" / ".env",
        launcher=LaunchCommand.current_python(Path("/opt/devlegate/bin/python")),
    )

    assert "ExecStart=/opt/devlegate/bin/python -P -m devlegate --env" in value
    assert (
        "--env " + str((tmp_path / "repo" / ".env").resolve()) + " foreground"
        in value
    )
    assert "--env \"/tmp" not in value
    assert "foreground --" not in value
    assert "WorkingDirectory=" + str(tmp_path / "repo") in value
    assert "DEVLEGATE_HOST_MODE=external" in value


def test_render_unit_accepts_standalone_launcher_with_spaces(tmp_path: Path) -> None:
    launcher = LaunchCommand.executable(
        Path("/opt/Devlegate 100%/$build/devlegate")
    )
    env_file = tmp_path / "repo" / "%i" / "$project" / ".env"
    repository = tmp_path / "repo-%u-$HOME"
    item = RuntimeLocator(repository, tmp_path / "state", "a" * 64)

    value = render_unit(
        item,
        env_file,
        launcher=launcher,
    )

    assert (
        'ExecStart="/opt/Devlegate 100%%/$$build/devlegate" --env '
        f'"{str(env_file).replace("%", "%%").replace("$", "$$")}" foreground'
    ) in value
    assert "-P" not in value
    assert "-m devlegate" not in value
    assert f'WorkingDirectory="{repository.as_posix().replace("%", "%%")}"' in value


def test_install_is_atomic_and_uses_user_manager(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    item = locator(tmp_path)
    path = tmp_path / "units"
    installed = SystemdSupervisor(unit_directory=path, runner=runner).install(
        item, tmp_path / ".env"
    )

    assert installed.is_file()
    assert installed.read_text().startswith(MANAGED_MARKER)
    assert calls == [
        ["systemctl", "--user", "show-environment"],
        ["systemctl", "--user", "daemon-reload"],
    ]


def test_owned_stale_launcher_is_reconciled_in_place(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    old = LaunchCommand.current_python(Path("/opt/devlegate/a/python"))
    new = LaunchCommand.executable(Path("/opt/devlegate/b/devlegate"))
    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, "", "")
    supervisor = SystemdSupervisor(
        unit_directory=directory, runner=runner, launcher=old
    )
    path = supervisor.install(item, tmp_path / "project.env")

    supervisor = SystemdSupervisor(
        unit_directory=directory, runner=runner, launcher=new
    )
    assert supervisor.classify(
        item, env_file=tmp_path / "project.env", name=path.name
    ) is UnitClassification.RECONCILABLE
    assert supervisor.inspect(item, env_file=tmp_path / "project.env", name=path.name)
    supervisor.install(item, tmp_path / "project.env", name=path.name)

    assert path.name == unit_name(item)
    assert "ExecStart=/opt/devlegate/b/devlegate" in path.read_text()
    assert f"# state_key={item.state_key}" in path.read_text()


def test_reconciliation_is_symmetric_and_current_only_reloads(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    first = LaunchCommand.executable(Path("/opt/devlegate/a"))
    second = LaunchCommand.executable(Path("/opt/devlegate/b"))
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    supervisor_a = SystemdSupervisor(
        unit_directory=directory, runner=runner, launcher=first
    )
    path = supervisor_a.install(item, tmp_path / "project.env")
    supervisor_b = SystemdSupervisor(
        unit_directory=directory, runner=runner, launcher=second
    )
    supervisor_b.install(item, tmp_path / "project.env", name=path.name)
    supervisor_a.install(item, tmp_path / "project.env", name=path.name)
    assert len([call for call in calls if call[-1] == "daemon-reload"]) == 3
    before = path.read_text()
    before_stat = path.stat()
    supervisor_a.install(item, tmp_path / "project.env", name=path.name)
    assert path.read_text() == before
    assert path.stat() == before_stat
    assert calls[-2:] == [
        ["systemctl", "--user", "show-environment"],
        ["systemctl", "--user", "daemon-reload"],
    ]
    assert len([call for call in calls if call[-1] == "daemon-reload"]) == 4


def test_reconciliation_uses_same_unit_through_lifecycle(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "active", "")

    first = LaunchCommand.executable(Path("/opt/devlegate/a"))
    second = LaunchCommand.executable(Path("/opt/devlegate/b"))
    supervisor_a = SystemdSupervisor(
        unit_directory=directory, runner=runner, launcher=first
    )
    path = supervisor_a.install(item, tmp_path / "project.env")
    supervisor_a.wait_ready = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    supervisor_b = SystemdSupervisor(
        unit_directory=directory, runner=runner, launcher=second
    )
    supervisor_b.wait_ready = lambda *_args, **_kwargs: None  # type: ignore[method-assign]

    assert (
        supervisor_b.classify(
            item, env_file=tmp_path / "project.env", name=path.name
        )
        is UnitClassification.RECONCILABLE
    )
    supervisor_b.install(item, tmp_path / "project.env", name=path.name)
    supervisor_b.restart(item, name=path.name)
    assert "ExecStart=/opt/devlegate/b" in path.read_text()

    assert (
        supervisor_a.classify(
            item, env_file=tmp_path / "project.env", name=path.name
        )
        is UnitClassification.RECONCILABLE
    )
    supervisor_a.install(item, tmp_path / "project.env", name=path.name)
    supervisor_a.restart(item, name=path.name)
    assert "ExecStart=/opt/devlegate/a" in path.read_text()

    before = path.read_text()
    supervisor_a.install(item, tmp_path / "project.env", name=path.name)
    assert path.read_text() == before
    lifecycle = [call for call in calls if call[2] in {"start", "restart"}]
    assert lifecycle == [
        ["systemctl", "--user", "restart", path.name],
        ["systemctl", "--user", "restart", path.name],
    ]


def test_foreign_unit_is_ambiguous_and_untouched(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    path = directory / unit_name(item)
    path.parent.mkdir()
    path.write_text("# Managed by someone else\n# state_key=" + item.state_key + "\n")
    def runner(*_args, **_kwargs):
        pytest.fail("foreign unit must refuse before manager effects")

    supervisor = SystemdSupervisor(unit_directory=directory, runner=runner)

    assert (
        supervisor.classify(item, env_file=tmp_path / "project.env")
        is UnitClassification.AMBIGUOUS_FOREIGN
    )
    with pytest.raises(SystemdSupervisorError, match="unexpected identity"):
        supervisor.install(item, tmp_path / "project.env", name=path.name)
    assert path.read_text().startswith("# Managed by someone else")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("state_key", "b" * 64),
        ("repository", "/other/repository"),
        ("env_file", "/other/project.env"),
    ],
)
def test_binding_mismatch_is_ambiguous_and_untouched(
    tmp_path: Path, field: str, value: str
) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    path = directory / unit_name(item)
    directory.mkdir()
    lines = render_unit(item, tmp_path / "project.env").splitlines()
    prefix = f"# {field}="
    index = next(
        index for index, line in enumerate(lines) if line.startswith(prefix)
    )
    lines[index] = (
        prefix + value
    )
    original = "\n".join(lines) + "\n"
    path.write_text(original)
    supervisor = SystemdSupervisor(unit_directory=directory)

    assert (
        supervisor.classify(item, env_file=tmp_path / "project.env")
        is UnitClassification.AMBIGUOUS_FOREIGN
    )
    with pytest.raises(SystemdSupervisorError, match="unexpected identity"):
        supervisor.install(item, tmp_path / "project.env", name=path.name)
    assert path.read_text() == original


def test_legacy_owned_unit_without_binding_comments_requires_authority(
    tmp_path: Path,
) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    path = directory / unit_name(item)
    directory.mkdir()
    path.write_text(f"{MANAGED_MARKER}\n# state_key={item.state_key}\n")
    supervisor = SystemdSupervisor(
        unit_directory=directory,
        runner=lambda command, **_: subprocess.CompletedProcess(command, 0, "", ""),
    )

    assert (
        supervisor.classify(item, env_file=tmp_path / "project.env")
        is UnitClassification.AMBIGUOUS_FOREIGN
    )
    assert (
        supervisor.classify(
            item,
            env_file=tmp_path / "project.env",
            allow_legacy=True,
        )
        is UnitClassification.RECONCILABLE
    )


@pytest.mark.parametrize("explicit_name", [False, True])
def test_failed_daemon_reload_leaves_retryable_desired_unit(
    tmp_path: Path, monkeypatch, explicit_name: bool
) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    path = directory / unit_name(item)
    directory.mkdir()
    env_file = tmp_path / "project.env"
    path.write_text(render_unit(
        item, env_file, launcher=LaunchCommand.executable(Path("/old/devlegate"))
    ))
    calls = []
    reload_succeeds = False

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if command[-1] == "daemon-reload" and not reload_succeeds:
            return subprocess.CompletedProcess(command, 1, "", "reload failed")
        return subprocess.CompletedProcess(command, 0, "", "")

    supervisor = SystemdSupervisor(unit_directory=directory, runner=runner)
    name = path.name if explicit_name else None
    with pytest.raises(SystemdSupervisorError, match="reload failed"):
        supervisor.install(item, env_file, name=name)
    assert path.read_text() == render_unit(item, env_file, launcher=supervisor.launcher)
    replaced_stat = path.stat()

    def no_write(*_args, **_kwargs):
        pytest.fail("equal unit must not be rewritten")

    monkeypatch.setattr("devlegate.systemd_supervisor._write_atomic", no_write)
    with pytest.raises(SystemdSupervisorError, match="reload failed"):
        supervisor.install(item, env_file, name=name)

    reload_succeeds = True
    assert supervisor.install(item, env_file, name=name) == path
    assert path.stat() == replaced_stat
    assert calls == [
        ["systemctl", "--user", action]
        for _attempt in range(3)
        for action in ("show-environment", "daemon-reload")
    ]
    assert (
        supervisor.classify(item, env_file=tmp_path / "project.env")
        is UnitClassification.CURRENT
    )


def test_two_project_units_and_operations_are_independent(tmp_path: Path) -> None:
    project_a, project_b = locator_pair(tmp_path)
    unit_directory = tmp_path / "units"
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "active", "")

    supervisor = SystemdSupervisor(unit_directory=unit_directory, runner=runner)
    supervisor.wait_ready = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    path_a = supervisor.install(project_a, tmp_path / "a.env")
    content_b_before = render_unit(project_b, tmp_path / "b.env")
    path_b = supervisor.install(project_b, tmp_path / "b.env")
    assert path_a != path_b
    assert path_a.name == f"devlegate-{project_a.state_key[:8]}.service"
    assert path_b.name == f"devlegate-{project_b.state_key[:8]}.service"
    assert path_a.read_text() != path_b.read_text()
    assert path_b.read_text() == content_b_before

    supervisor.start(project_a)
    supervisor.stop(project_a)
    supervisor.restart(project_a)
    assert supervisor.status(project_a)
    supervisor.start(project_b)
    supervisor.stop(project_b)
    supervisor.restart(project_b)
    assert supervisor.status(project_b)

    lifecycle = [
        call
        for call in calls
        if call[2] in {"start", "restart", "is-active"}
        or call[2:4] == ["--no-block", "stop"]
    ]
    assert lifecycle == [
        ["systemctl", "--user", "start", path_a.name],
        ["systemctl", "--user", "--no-block", "stop", path_a.name],
        ["systemctl", "--user", "restart", path_a.name],
        ["systemctl", "--user", "is-active", path_a.name],
        ["systemctl", "--user", "start", path_b.name],
        ["systemctl", "--user", "--no-block", "stop", path_b.name],
        ["systemctl", "--user", "restart", path_b.name],
        ["systemctl", "--user", "is-active", path_b.name],
    ]

    content_a_before = path_a.read_text()
    with pytest.raises(SystemdSupervisorError, match="unexpected identity"):
        supervisor.install(project_a, tmp_path / "a-updated.env")
    assert path_a.read_text() == content_a_before
    assert path_b.read_text() == content_b_before

    supervisor.remove(project_a)
    assert not path_a.exists()
    assert path_b.exists()
    assert path_b.read_text() == content_b_before


def test_deactivating_is_a_valid_stopping_status(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if command[2] == "show-environment":
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 3, "deactivating", "")

    supervisor = SystemdSupervisor(unit_directory=directory, runner=runner)
    assert supervisor.status(item) is True


def test_stop_submission_is_nonblocking_and_bounded(tmp_path: Path) -> None:
    item = locator(tmp_path)
    calls: list[tuple[list[str], dict[str, object]]] = []

    def runner(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    SystemdSupervisor(unit_directory=tmp_path / "units", runner=runner).stop(item)
    assert calls[0][0] == ["systemctl", "--user", "show-environment"]
    assert calls[1][0] == [
        "systemctl",
        "--user",
        "--no-block",
        "stop",
        unit_name(item),
    ]
    assert calls[1][1]["timeout"] == 5


def test_stop_submission_times_out_without_bypassing_manager(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "--no-block":
            assert kwargs["timeout"] == 5
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(command, 0, "", "")

    item = locator(tmp_path)
    supervisor = SystemdSupervisor(runner=runner)
    with pytest.raises(SystemdSupervisorError, match="did not respond"):
        supervisor.stop(item)
    assert calls == [["show-environment"], ["--no-block", "stop", unit_name(item)]]


def test_lifecycle_state_requests_and_parses_loaded_identity(tmp_path: Path) -> None:
    item = locator(tmp_path)
    name = unit_name(item)
    fragment = tmp_path / "units" / name
    calls: list[list[str]] = []
    properties = "--property=LoadState,ActiveState,MainPID,Job,FragmentPath"

    def runner(command, **kwargs):
        calls.append(command[2:])
        if command[2] == "show-environment":
            return subprocess.CompletedProcess(command, 0, "", "")
        assert command[2] == "show"
        assert properties in command
        return subprocess.CompletedProcess(
            command,
            0,
            f"LoadState=loaded\nActiveState=active\nMainPID=42\nJob=0\n"
            f"FragmentPath={fragment}\n",
            "",
        )

    state = SystemdSupervisor(runner=runner).lifecycle_state(name)

    assert state["FragmentPath"] == str(fragment)
    assert calls == [
        ["show-environment"],
        ["show", "--all", "--no-pager", properties, name],
    ]


def test_lifecycle_state_refuses_incomplete_identity(tmp_path: Path) -> None:
    def runner(command, **kwargs):
        if command[2] == "show-environment":
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(
            command, 0,
            "LoadState=loaded\nActiveState=active\nMainPID=42\nJob=0\n", "",
        )

    with pytest.raises(SystemdSupervisorError, match="incomplete"):
        SystemdSupervisor(runner=runner).lifecycle_state(unit_name(locator(tmp_path)))


def test_remove_cannot_cross_project_provenance(tmp_path: Path) -> None:
    project_a, project_b = locator_pair(tmp_path)
    unit_directory = tmp_path / "units"
    path_a = unit_directory / unit_name(project_a)
    path_a.parent.mkdir()
    path_a.write_text(render_unit(project_b, tmp_path / "b.env"))

    with pytest.raises(SystemdSupervisorError, match="unmanaged"):
        SystemdSupervisor(unit_directory=unit_directory).remove(project_a)


def test_compact_collision_extends_prefix_without_overwrite(tmp_path: Path) -> None:
    first = RuntimeLocator(tmp_path / "first", tmp_path / "state", "a" * 64)
    second = RuntimeLocator(
        tmp_path / "second", tmp_path / "state", "a" * 8 + "b" + "c" * 55
    )
    directory = tmp_path / "units"
    supervisor = SystemdSupervisor(
        unit_directory=directory,
        runner=lambda command, **_: subprocess.CompletedProcess(command, 0, "", ""),
    )
    first_path = supervisor.install(first, tmp_path / "first.env")
    second_path = supervisor.install(second, tmp_path / "second.env")

    assert first_path.name == "devlegate-aaaaaaaa.service"
    assert second_path.name == "devlegate-aaaaaaaabccccccc.service"
    assert first_path.read_text().splitlines()[1] == f"# state_key={first.state_key}"


def test_same_state_managed_candidate_is_reused(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    supervisor = SystemdSupervisor(
        unit_directory=directory,
        runner=lambda command, **_: subprocess.CompletedProcess(command, 0, "", ""),
    )
    first = supervisor.install(item, tmp_path / "first.env")
    with pytest.raises(SystemdSupervisorError, match="unexpected identity"):
        supervisor.install(item, tmp_path / "second.env")

    assert first.read_text() == render_unit(item, tmp_path / "first.env")


def test_unmanaged_compact_collision_is_not_overwritten(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    directory.mkdir()
    compact = directory / unit_name(item)
    compact.write_text("[Service]\nExecStart=other\n")
    installed = SystemdSupervisor(
        unit_directory=directory,
        runner=lambda command, **_: subprocess.CompletedProcess(command, 0, "", ""),
    ).install(item, tmp_path / "project.env")

    assert installed.name == f"devlegate-{item.state_key[:16]}.service"
    assert compact.read_text() == "[Service]\nExecStart=other\n"


def test_legacy_authoritative_name_controls_every_operation(tmp_path: Path) -> None:
    item = locator(tmp_path)
    directory = tmp_path / "units"
    legacy = f"devlegate-{item.state_key}.service"
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "active", "")

    supervisor = SystemdSupervisor(unit_directory=directory, runner=runner)
    supervisor.wait_ready = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    supervisor.install(item, tmp_path / "project.env", name=legacy)
    assert supervisor.inspect(item, name=legacy)
    supervisor.start(item, name=legacy)
    supervisor.stop(item, name=legacy)
    supervisor.restart(item, name=legacy)
    assert supervisor.status(item, name=legacy)
    supervisor.remove(item, name=legacy)

    lifecycle = [call for call in calls if call[2] in {
        "start", "stop", "restart", "is-active"
    }]
    assert all(call[3] == legacy for call in lifecycle)


def test_missing_legacy_unit_is_reprovisioned_at_same_name(tmp_path: Path) -> None:
    item = locator(tmp_path)
    legacy = f"devlegate-{item.state_key}.service"
    supervisor = SystemdSupervisor(
        unit_directory=tmp_path / "units",
        runner=lambda command, **_: subprocess.CompletedProcess(command, 0, "", ""),
    )

    installed = supervisor.install(item, tmp_path / "project.env", name=legacy)

    assert installed.name == legacy


def test_start_stop_restart_never_use_ipc_lifecycle_requests(tmp_path: Path) -> None:
    item = locator(tmp_path)
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    supervisor = SystemdSupervisor(runner=runner)
    supervisor.wait_ready = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    supervisor.start(item)
    supervisor.stop(item)
    supervisor.restart(item)

    assert [call for call in calls if call[2] != "show-environment"] == [
        ["systemctl", "--user", "start", unit_name(item)],
        ["systemctl", "--user", "--no-block", "stop", unit_name(item)],
        ["systemctl", "--user", "restart", unit_name(item)],
    ]


def test_systemctl_executable_failure_is_explicit(tmp_path: Path) -> None:
    def runner(_command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            _command, 1, "", "systemd user manager is not running"
        )

    with pytest.raises(SystemdSupervisorError, match="not running"):
        SystemdSupervisor(runner=runner).stop(locator(tmp_path))


def test_remove_refuses_unmanaged_unit(tmp_path: Path) -> None:
    item = locator(tmp_path)
    path = tmp_path / "units" / unit_name(item)
    path.parent.mkdir()
    path.write_text("[Service]\nExecStart=some-other-program\n")

    with pytest.raises(SystemdSupervisorError, match="unmanaged"):
        SystemdSupervisor(unit_directory=path.parent).remove(item)


def test_systemctl_failure_is_not_silenced_on_remove(tmp_path: Path) -> None:
    item = locator(tmp_path)
    path = tmp_path / "units" / unit_name(item)
    path.parent.mkdir()
    path.write_text(
        f"{MANAGED_MARKER}\n"
        f"# state_key={item.state_key}\n"
        f"# repository={item.repo.resolve()}\n"
        f"# env_file={(tmp_path / 'project.env').resolve()}\n"
    )
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, "", "Failed to connect to bus")

    with pytest.raises(SystemdSupervisorError, match="connect to bus"):
        SystemdSupervisor(unit_directory=path.parent, runner=runner).remove(item)
    assert calls == [["systemctl", "--user", "show-environment"]]


def test_missing_notify_socket_fails_when_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)

    with pytest.raises(SystemdSupervisorError, match="NOTIFY_SOCKET"):
        notify_ready(required=True)


def test_malformed_notify_socket_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NOTIFY_SOCKET", "x" * 108)

    with pytest.raises(SystemdSupervisorError, match="malformed"):
        notify_ready(required=True)
