# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

import errno
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from devlegate.execution_containment import (
    ContainmentError,
    DurableDeterministicContainmentProvider,
    ExecutionContainment,
    LinuxCgroupContainmentProvider,
    _launcher_command,
    default_containment_provider,
    probe_containment,
)


def test_default_provider_is_production_cgroup_provider():
    assert isinstance(default_containment_provider(), LinuxCgroupContainmentProvider)


def test_owned_descendant_observation_requires_worker_and_nested_groups(tmp_path):
    boundary = ExecutionContainment(tmp_path, recursive_kill=True)
    procs = tmp_path / "cgroup.procs"
    procs.write_text("123\n", encoding="ascii")
    assert boundary.has_owned_descendants(123) is False

    child = tmp_path / "tool"
    child.mkdir()
    (child / "cgroup.procs").write_text("456\n", encoding="ascii")
    assert boundary.has_owned_descendants(123) is True
    assert boundary.has_owned_descendants(999) is None

    (child / "cgroup.procs").write_text("invalid\n", encoding="ascii")
    assert boundary.has_owned_descendants(123) is None
    (child / "cgroup.procs").unlink()
    assert boundary.has_owned_descendants(123) is None


def test_replaced_containment_cannot_be_used_for_stall_or_retirement(tmp_path):
    path = tmp_path / "execution"
    path.mkdir()
    boundary = ExecutionContainment(path, recursive_kill=True)
    path.rename(tmp_path / "original")
    path.mkdir()
    (path / "cgroup.procs").write_text("123\n")
    (path / "cgroup.events").write_text("populated 0\n")
    kill = path / "cgroup.kill"
    kill.write_text("")

    assert boundary.has_owned_descendants(123) is None
    with pytest.raises(ContainmentError, match="identity changed"):
        boundary.force_terminate()
    with pytest.raises(ContainmentError, match="identity changed"):
        boundary.wait_empty(0)
    assert kill.read_text() == ""
    provider = LinuxCgroupContainmentProvider()
    assert provider.observe_bound(
        {"containment": boundary.identity}, boundary.directory_identity,
    ) == "indeterminate"


def test_bound_restart_observation_requires_well_formed_empty_proof(tmp_path):
    provider = LinuxCgroupContainmentProvider()
    path = tmp_path / "execution"
    path.mkdir()
    boundary = ExecutionContainment(path, recursive_kill=True)
    launch = {"containment": boundary.identity}
    events = path / "cgroup.events"
    events.write_text("populated 0\npopulated 1\n")
    with pytest.raises(ContainmentError, match="malformed"):
        provider.observe_bound(launch, boundary.directory_identity)
    events.write_text("populated 1\n")
    assert provider.observe_bound(launch, boundary.directory_identity) == (
        "matching-live"
    )
    events.write_text("populated 0\n")
    assert provider.observe_bound(launch, boundary.directory_identity) == "empty"


def test_isolated_joiner_blocks_startup_hook_before_membership(tmp_path, monkeypatch):
    boundary = tmp_path / "execution"
    boundary.mkdir()
    cgroup_procs = boundary / "cgroup.procs"
    cgroup_procs.write_text("")
    marker = tmp_path / "pre_join-hook"
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "sitecustomize.py").write_text(
        "import os\n"
        "from pathlib import Path\n"
        f"procs = Path({str(cgroup_procs)!r}).read_text()\n"
        f"if str(os.getpid()) not in procs.split(): "
        f"Path({str(marker)!r}).write_text('early')\n"
    )
    monkeypatch.setenv("PEX", "standalone")
    monkeypatch.setenv("SCIE", "standalone")
    monkeypatch.setenv("PYTHONPATH", str(hooks))
    worker = tmp_path / "worker"
    command = _launcher_command(
        boundary,
        [
            sys.executable,
            "-c",
            "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('joined')",
            str(worker),
        ],
    )

    result = subprocess.run(command, env=os.environ, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert worker.read_text() == "joined"
    assert not marker.exists()
    assert cgroup_procs.read_text()


def test_isolated_joiner_has_no_source_launcher_dependency(tmp_path):
    boundary = tmp_path / "execution"
    boundary.mkdir()
    (boundary / "cgroup.procs").write_text("")
    command = _launcher_command(boundary, [sys.executable, "-c", "pass"])

    assert "execution_launcher.py" not in command
    assert command[1:4] == ["-I", "-S", "-c"]


def test_durable_provider_observes_boundary_after_provider_restart(tmp_path):
    first = DurableDeterministicContainmentProvider(str(tmp_path / "root"))
    boundary = first.create("execution/one")
    process = boundary.spawn([sys.executable, "-c", "pass"])

    second = DurableDeterministicContainmentProvider(tmp_path / "root")

    assert boundary.identity == "deterministic:execution_one"
    assert second.observe(boundary.identity) == "matching-live"

    process.wait()
    assert second.observe(boundary.identity) == "absent"
    assert boundary.wait_empty(1) is True
    assert second.observe(boundary.identity) == "absent"


def test_durable_provider_pid_handshake_is_complete(tmp_path):
    provider = DurableDeterministicContainmentProvider(tmp_path / "root")
    for index in range(20):
        boundary = provider.create(f"handshake-{index}")
        process = boundary.spawn([sys.executable, "-c", "pass"])
        assert process.pid > 0
        assert process.wait(timeout=2) == 0
        assert boundary.wait_empty(2) is True


def test_durable_monitor_can_lag_kernel_process_completion(tmp_path, monkeypatch):
    provider = DurableDeterministicContainmentProvider(tmp_path / "root")
    gate = tmp_path / "completion-gate"
    monkeypatch.setenv("DEVLEGATE_TEST_MONITOR_COMPLETION_GATE", str(gate))
    boundary = provider.create("fast-exit")
    process = boundary.spawn([sys.executable, "-c", "pass"])

    deadline = time.monotonic() + 2
    while not (tmp_path / "completion-gate.ready").exists():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert process.poll() is None
    assert not os.path.exists(f"/proc/{process.pid}")

    (tmp_path / "completion-gate.release").write_text("release\n")
    assert process.wait(timeout=2) == 0


def test_durable_provider_state_transitions_are_atomic(tmp_path):
    root = tmp_path / "root"
    provider = DurableDeterministicContainmentProvider(root)
    observer = DurableDeterministicContainmentProvider(root)

    for index in range(20):
        boundary = provider.create(f"state-{index}")
        process = boundary.spawn(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            stdin=subprocess.PIPE,
        )
        assert observer.observe(boundary.identity) == "matching-live"
        process.stdin.close()
        while process.poll() is None:
            assert observer.observe(boundary.identity) in {"matching-live", "absent"}
        assert boundary.wait_empty(2) is True
        assert observer.observe(boundary.identity) == "absent"


def test_durable_provider_keeps_reparented_descendant_live_after_leader_exit(
    tmp_path,
):
    provider = DurableDeterministicContainmentProvider(tmp_path / "root")
    boundary = provider.create("reparented")
    descendant = tmp_path / "descendant.pid"
    process = boundary.spawn(
        [
            sys.executable,
            "-c",
            (
                "import os, pathlib, sys, time; "
                "pid=pathlib.Path(sys.argv[1]); "
                "child=os.fork(); "
                "(pid.write_text(str(os.getpid())) if child == 0 else os._exit(0)); "
                "time.sleep(30)"
            ),
            str(descendant),
        ]
    )

    process.wait(timeout=2)
    deadline = time.monotonic() + 2
    while not descendant.exists() and time.monotonic() < deadline:
        time.sleep(0.01)

    restarted = DurableDeterministicContainmentProvider(tmp_path / "root")
    assert descendant.exists()
    assert restarted.observe(boundary.identity) == "matching-live"
    deadline = time.monotonic() + 2
    while not boundary.diagnostics() and time.monotonic() < deadline:
        time.sleep(0.01)
    diagnostic = boundary.diagnostics()
    assert "pid=" in diagnostic
    assert "ppid=" in diagnostic
    assert "pgrp=" in diagnostic
    assert "session=" in diagnostic
    assert "state=" in diagnostic
    assert "comm=" in diagnostic

    os.kill(int(descendant.read_text()), signal.SIGTERM)
    assert boundary.wait_empty(2) is True
    assert restarted.observe(boundary.identity) == "absent"


def test_durable_provider_observes_absent_after_boundary_is_destroyed(tmp_path):
    provider = DurableDeterministicContainmentProvider(tmp_path / "root")
    boundary = provider.create("finished")
    boundary.state.parent.mkdir(parents=True, exist_ok=True)
    boundary.state.write_text("absent")

    boundary.destroy()

    restarted = DurableDeterministicContainmentProvider(str(tmp_path / "root"))
    assert restarted.observe(boundary.identity) == "absent"


def test_durable_provider_rejects_malformed_or_foreign_identity(tmp_path):
    provider = DurableDeterministicContainmentProvider(tmp_path / "root")

    assert provider.observe("cgroup:/some/path") == "indeterminate"
    assert provider.observe("deterministic:") == "indeterminate"
    assert provider.observe("deterministic:../escape") == "indeterminate"
    assert provider.observe("deterministic:missing") == "absent"


def test_linux_provider_observes_cgroup_states(tmp_path):
    provider = LinuxCgroupContainmentProvider()
    boundary = tmp_path / "execution"
    boundary.mkdir()
    events = boundary / "cgroup.events"
    identity = f"cgroup:{boundary}"

    events.write_text("populated 1\n")
    assert provider.observe(identity) == "matching-live"
    events.write_text("populated 0\n")
    assert provider.observe(identity) == "empty"
    events.write_text("not-a-cgroup-state\n")
    assert provider.observe(identity) == "indeterminate"
    events.unlink()
    assert provider.observe(identity) == "indeterminate"
    assert provider.observe(f"cgroup:{tmp_path / 'missing'}") == "absent"


def test_live_boundary_never_signals_a_replaced_execution_directory(tmp_path):
    path = tmp_path / "execution"
    path.mkdir()
    (path / "cgroup.events").write_text("populated 1\n")
    owned = ExecutionContainment(path, recursive_kill=True)
    assert owned.wait_empty(0) is False

    path.rename(tmp_path / "old-execution")
    path.mkdir()
    (path / "cgroup.events").write_text("populated 0\n")
    kill = path / "cgroup.kill"
    kill.write_text("")

    with pytest.raises(ContainmentError, match="directory identity changed"):
        owned.force_terminate()
    with pytest.raises(ContainmentError, match="directory identity changed"):
        owned.wait_empty(0)
    assert kill.read_text() == ""


def test_real_empty_nested_cgroups_require_destruction_not_only_population():
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    provider = LinuxCgroupContainmentProvider()
    launch_id = uuid.uuid4().hex
    launch = provider.launch_evidence(launch_id)
    boundary = provider.create(launch_id)
    stamp = boundary.directory_identity
    child = boundary.path / "empty-tool"
    nested = child / "empty-descendant"
    child.mkdir()
    nested.mkdir()
    try:
        assert boundary.wait_empty(0)
        assert provider.observe(boundary.identity) == "empty"
        with pytest.raises(OSError) as failure:
            boundary.path.rmdir()
        assert failure.value.errno in {errno.EBUSY, errno.ENOTEMPTY}
        provider.retire_empty(launch_id, launch, stamp)
        assert not boundary.path.exists()
        assert provider.observe(boundary.identity) == "absent"
    finally:
        boundary.destroy()


def test_returned_boundary_recovery_refuses_foreign_populated_and_unknown(
    tmp_path, monkeypatch,
):
    provider = LinuxCgroupContainmentProvider()
    path = tmp_path / "execution"
    path.mkdir()
    (path / "cgroup.events").write_text("populated 0\n")
    boundary = ExecutionContainment(path, recursive_kill=False)
    launch = {"containment": boundary.identity, "boot": "boot", "root": str(tmp_path),
              "identity": [tmp_path.stat().st_dev, tmp_path.stat().st_ino]}
    monkeypatch.setattr(provider, "launch_evidence", lambda _: launch)
    path.rename(tmp_path / "foreign-original")
    path.mkdir()
    (path / "cgroup.events").write_text("populated 0\n")
    with pytest.raises(ContainmentError, match="identity changed"):
        provider.retire_empty("launch", launch, boundary.directory_identity)
    current = ExecutionContainment(path, recursive_kill=False)
    for contents in ("populated 1\n", "unknown\n", "populated 0\npopulated 1\n"):
        (path / "cgroup.events").write_text(contents)
        with pytest.raises(ContainmentError, match="populated or unknown"):
            provider.retire_empty("launch", launch, current.directory_identity)
        assert path.is_dir()
    changed = {**launch, "boot": "other-boot"}
    monkeypatch.setattr(provider, "launch_evidence", lambda _: changed)
    with pytest.raises(ContainmentError, match="root or boot identity changed"):
        provider.retire_empty("launch", launch, current.directory_identity)
    assert (tmp_path / "foreign-original").is_dir()


@pytest.mark.parametrize("stuck", [False, True])
def test_real_empty_boundary_busy_retry_is_bounded_and_not_absence(monkeypatch, stuck):
    if not probe_containment().usable:
        pytest.skip("real delegated cgroup unavailable")
    provider = LinuxCgroupContainmentProvider()
    boundary = provider.create(uuid.uuid4().hex)
    original = Path.rmdir
    calls = 0

    def busy(path):
        nonlocal calls
        if path == boundary.path:
            calls += 1
            if stuck or calls < 3:
                raise OSError(errno.EBUSY, "injected transient kernel busy")
        return original(path)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(Path, "rmdir", busy)
            started = time.monotonic()
            if stuck:
                with pytest.raises(ContainmentError):
                    boundary.destroy()
                assert provider.observe(boundary.identity) == "empty"
            else:
                boundary.destroy()
                assert calls == 3
                assert provider.observe(boundary.identity) == "absent"
            assert time.monotonic() - started < 2
    finally:
        boundary.destroy()
