# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import json
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import replace

import pytest

from devlegate.execution_containment import (
    ContainmentError,
    DurableDeterministicContainmentProvider,
    LinuxCgroupContainmentProvider,
    probe_containment,
)
from devlegate.execution_workspace import ExecutionWorkspace
from devlegate.opencode_adapter import OpenCodeAdapter, worker_environment
from devlegate.worker_egress import OpenCodeRunResult
from devlegate.worker_supervisor import (
    WorkerAdmissionClosed,
    WorkerSupervisionError,
    WorkerSupervisor,
    _capture_worker_identity,
    _run_opencode,
    _wait_process,
)


def _report_event():
    return {
        "type": "tool_use",
        "part": {
            "type": "tool",
            "tool": "devlegate_report",
            "state": {
                "status": "completed",
                "input": {
                    "outcome": "completed",
                    "summary": "done",
                    "remaining": [],
                    "questions": [],
                },
            },
        },
    }


class _WaitWithoutTimeout:
    def __init__(self, returncode=None):
        self.returncode = returncode

    def wait(self):
        return self.returncode


def test_bounded_wait_does_not_call_minimal_double_unbounded(monkeypatch):
    process = _WaitWithoutTimeout()
    monkeypatch.setattr("devlegate.worker_supervisor.time.sleep", lambda _delay: None)

    with pytest.raises(subprocess.TimeoutExpired):
        _wait_process(process, timeout=0)


def test_worker_environment_removes_host_control_state():
    parent_environment = {
        "PROJECT_SETTING": "available",
        "NOTIFY_SOCKET": "/run/notify",
        "WATCHDOG_PID": "123",
        "WATCHDOG_USEC": "5000000",
        "DEVLEGATE_HOST_MODE": "external",
        "DEVLEGATE_REQUIRE_NOTIFY": "1",
        "DEVLEGATE_STARTUP_FD": "4",
        "DEVLEGATE_RESTART_AUTHORITY_FD": "5",
        "DEVLEGATE_RESTART_AUTHORITY_KEY": "key",
        "DEVLEGATE_RESTART_REQUEST": "request",
        "DEVLEGATE_RESTART_INSTANCE": "instance",
        "PEX": "/outer/devlegate",
        "SCIE": "/outer/devlegate",
        "SCIE_ARGV0": "/outer/devlegate",
        "__PEX_ENTRY_POINT__": "/outer/pex",
        "_PEX_CACHE_ACCESS_LOCK": "0|3|/outer/cache",
    }

    sanitized = worker_environment(parent_environment)

    assert sanitized == {"PROJECT_SETTING": "available"}
    assert parent_environment["NOTIFY_SOCKET"] == "/run/notify"


def test_worker_environment_does_not_inherit_outer_packaging_launcher_identity():
    sanitized = worker_environment(
        {
            "PEX": "/usr/bin/devlegate",
            "SCIE": "/usr/bin/devlegate",
            "SCIE_ARGV0": "/usr/bin/devlegate",
            "__PEX_ENTRY_POINT__": "/outer/pex",
        }
    )

    assert sanitized == {}


def test_worker_environment_removes_related_pex_and_scie_metadata():
    sanitized = worker_environment(
        {
            "PROJECT_SETTING": "available",
            "PEX_ROOT": "/outer/cache",
            "PEX_INTERPRETER": "1",
            "SCIE_BINDING_JSON": "/outer/binding.json",
            "_PEX_EXTRA_SYS_PATH": "/outer/path",
            "__PEX_UNVENDORED__": "1",
        }
    )

    assert sanitized == {"PROJECT_SETTING": "available"}


def test_sanitized_environment_does_not_enable_nested_hosting(monkeypatch):
    from devlegate import cli

    parent_environment = {
        "NOTIFY_SOCKET": "/run/notify",
        "DEVLEGATE_HOST_MODE": "external",
        "DEVLEGATE_REQUIRE_NOTIFY": "1",
    }
    monkeypatch.delenv("DEVLEGATE_HOST_MODE", raising=False)
    monkeypatch.delenv("DEVLEGATE_REQUIRE_NOTIFY", raising=False)
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    for name, value in worker_environment(parent_environment).items():
        monkeypatch.setenv(name, value)

    assert cli._host_mode() is cli.HostingMode.DIRECT
    assert cli._systemd_readiness_report() is None


def test_supervisor_tracks_live_execution_ownership(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    result = []

    def fake_run(_command, _prompt, *, event_handler=None, **_kwargs):
        event_handler(_report_event())
        started.set()
        assert release.wait(5)
        return OpenCodeRunResult(0)

    monkeypatch.setattr("devlegate.worker_supervisor._run_opencode", fake_run)
    supervisor = WorkerSupervisor(OpenCodeAdapter("opencode", "model", ""))
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    thread = threading.Thread(
        target=lambda: result.append(
            supervisor.run(workspace, "prompt", execution_id="execution-1")
        )
    )
    thread.start()
    assert started.wait(5)
    assert supervisor.active_count == 1
    assert supervisor.owns("execution-1")
    assert not supervisor.owns("other-execution")
    with pytest.raises(WorkerSupervisionError, match="already owns"):
        supervisor.run(
            workspace, "prompt", execution_id="execution-1", launch_id="another-try",
        )
    assert supervisor.active_count == 1
    release.set()
    thread.join(5)
    assert not thread.is_alive()
    assert result[0].egress_ok
    assert supervisor.active_count == 0


def test_supervisor_uses_workspace_and_prompt_as_worker_boundary(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, prompt, **kwargs):
        calls.append((command, prompt, kwargs))
        kwargs["event_handler"](_report_event())
        return OpenCodeRunResult(0)

    monkeypatch.setattr("devlegate.worker_supervisor._run_opencode", fake_run)
    supervisor = WorkerSupervisor(OpenCodeAdapter("opencode", "model", "agent"))
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    result = supervisor.run(workspace, "prompt", execution_id="execution-1")

    assert result.egress_ok
    assert calls[0][0] == [
        "opencode",
        "run",
        "--dir",
        str(tmp_path),
        "--format",
        "json",
        "--model",
        "model",
        "--agent",
        "agent",
    ]
    assert calls[0][1] == "prompt"
    assert calls[0][2]["cwd"] == tmp_path
    config = json.loads(calls[0][2]["env"]["OPENCODE_CONFIG_CONTENT"])
    assert config["permission"]["external_directory"] == {
        "*": "deny",
        f"{tmp_path}/**": "allow",
    }


def test_drain_and_worker_launch_have_one_admission_linearization_point(
    tmp_path, monkeypatch
):
    started = threading.Event()
    release = threading.Event()
    calls = []

    def fake_run(_command, _prompt, *, event_handler=None, **_kwargs):
        calls.append(True)
        event_handler(_report_event())
        started.set()
        assert release.wait(5)
        return OpenCodeRunResult(0)

    monkeypatch.setattr("devlegate.worker_supervisor._run_opencode", fake_run)
    supervisor = WorkerSupervisor(OpenCodeAdapter("opencode", "model", ""))
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    owner = threading.Thread(
        target=supervisor.run,
        args=(workspace, "prompt"),
        kwargs={"execution_id": "first"},
    )
    owner.start()
    assert started.wait(5)
    assert supervisor.begin_drain() is True
    assert supervisor.begin_drain() is False
    with pytest.raises(WorkerAdmissionClosed):
        supervisor.run(workspace, "prompt", execution_id="second")
    assert supervisor.active_count == 1
    release.set()
    owner.join(5)
    assert not owner.is_alive()
    assert calls == [True]


def test_spawn_acknowledgement_loss_preserves_real_live_boundary(tmp_path):
    provider = DurableDeterministicContainmentProvider(tmp_path / "containment")
    boundary = provider.create("uncertain-launch")

    class LostAcknowledgement:
        def spawn(self, command, **kwargs):
            self.process = boundary.spawn(command, **kwargs)
            raise ContainmentError("lost spawn acknowledgement")

        def destroy(self):
            pytest.fail("unknown spawn must preserve its containment")

    uncertain = LostAcknowledgement()
    try:
        result = _run_opencode(
            [sys.executable, "-c", "import time; time.sleep(60)"], "",
            containment=uncertain, show_worker_output=False,
        )
        assert not result.worker_group_retired
        assert not result.process_started  # No acknowledgement, not no process.
        assert "lost spawn acknowledgement" in result.transport_error
        assert uncertain.process.poll() is None
        assert provider.observe(boundary.identity) == "matching-live"
    finally:
        boundary.force_terminate()
        assert uncertain.process.wait(timeout=5) is not None
        assert boundary.wait_empty(5)
        boundary.destroy()
        for stream in (uncertain.process.stdin, uncertain.process.stdout,
                       uncertain.process.stderr):
            stream.close()


def test_failed_allocation_does_not_infer_retirement_from_missing_callback(tmp_path):
    provider = DurableDeterministicContainmentProvider(tmp_path / "containment")
    boundary = provider.create("foreign-allocation")
    process = boundary.spawn([sys.executable, "-c", "import time; time.sleep(60)"])

    class ForeignAllocation:
        def create(self, execution_id):
            raise ContainmentError("allocation already belongs to a process")

    supervisor = WorkerSupervisor(
        OpenCodeAdapter("unused", "model", ""),
        containment_provider=ForeignAllocation(),
    )
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    try:
        result = supervisor.run(workspace, "prompt", execution_id="foreign-allocation")
        assert not result.worker_group_retired
        assert not result.process_started
        assert process.poll() is None
        assert provider.observe(boundary.identity) == "matching-live"
        assert supervisor.active_count == 0
    finally:
        boundary.force_terminate()
        assert process.wait(timeout=5) is not None
        assert boundary.wait_empty(5)
        boundary.destroy()


def test_real_rejected_spawn_requires_exact_empty_containment_before_retry(tmp_path):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    provider = LinuxCgroupContainmentProvider()
    boundary = provider.create(uuid.uuid4().hex)
    try:
        result = _run_opencode(
            [sys.executable, "-c", "pass"], "", cwd=tmp_path / "missing",
            containment=boundary, show_worker_output=False,
        )
        assert result.worker_group_retired
        assert not result.process_started
        assert provider.observe(boundary.identity) == "absent"
        assert not boundary.path.exists()
    finally:
        if boundary.path.exists():
            assert boundary.wait_empty(5)
            boundary.destroy()


def test_real_retirement_binds_launch_key_and_captured_process_birth(tmp_path):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    provider = LinuxCgroupContainmentProvider()
    launch_id = uuid.uuid4().hex
    execution_id = uuid.uuid4().hex
    launch = provider.launch_evidence(launch_id)
    boundary = provider.create(launch_id)
    ready = tmp_path / "joined"
    process = boundary.spawn(
        [sys.executable, "-c",
         "import pathlib,sys,time; pathlib.Path(sys.argv[1]).touch(); time.sleep(60)",
         str(ready)], start_new_session=True,
    )
    supervisor = WorkerSupervisor(
        OpenCodeAdapter("unused", "model", ""), containment_provider=provider,
    )
    try:
        deadline = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.exists()
        identity = _capture_worker_identity(process, execution_id, boundary.identity)
        with pytest.raises(ContainmentError, match="live or uncertain"):
            supervisor.retire(
                replace(identity, start_time=identity.start_time + 1),
                launch_id=launch_id, evidence=launch,
            )
        assert process.poll() is None
        with pytest.raises(ContainmentError, match="root or boot identity changed"):
            supervisor.retire(identity, launch_id=uuid.uuid4().hex, evidence=launch)
        assert process.poll() is None
        # A restarted owner is not this child's parent. Model its independent
        # reaper so /proc absence, rather than a zombie, is observable.
        reaper = threading.Thread(target=process.wait)
        reaper.start()
        supervisor.retire(identity, launch_id=launch_id, evidence=launch)
        reaper.join(5)
        assert not reaper.is_alive()
        assert process.wait(timeout=5) is not None
        assert provider.observe(identity.containment_id) == "absent"
        assert not boundary.path.exists()
        assert identity.execution_id == execution_id
    finally:
        if boundary.path.exists():
            boundary.force_terminate()
            process.wait(timeout=5)
            assert boundary.wait_empty(5)
            boundary.destroy()


def test_absent_boundary_does_not_prove_live_captured_leader_retired(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr("devlegate.worker_supervisor.WORKER_TERMINATION_TIMEOUT", 0.1)
    launch_id = uuid.uuid4().hex
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    launch = {"containment": f"cgroup:{tmp_path / 'missing-boundary'}"}

    class AbsentBoundary(LinuxCgroupContainmentProvider):
        # Keep the actual Linux observe/recover composition. Only root discovery
        # is injected, so this also runs without cgroup delegation.
        def launch_evidence(self, key):
            assert key == launch_id
            return launch

    provider = AbsentBoundary()
    supervisor = WorkerSupervisor(
        OpenCodeAdapter("unused", "model", ""), containment_provider=provider,
    )
    try:
        identity = _capture_worker_identity(process, uuid.uuid4().hex,
                                            launch["containment"])
        assert provider.observe(identity.containment_id) == "absent"
        with pytest.raises(WorkerSupervisionError,
                           match="leader retirement is unproven"):
            supervisor.retire(identity, launch_id=launch_id, evidence=launch)
        assert process.poll() is None
    finally:
        process.terminate()
        process.wait(timeout=5)


def test_real_rejected_spawn_does_not_retire_populated_boundary(tmp_path, monkeypatch):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    provider = LinuxCgroupContainmentProvider()
    boundary = provider.create(uuid.uuid4().hex)
    ready = tmp_path / "joined"
    process = boundary.spawn(
        [sys.executable, "-c",
         "import pathlib,sys,time; pathlib.Path(sys.argv[1]).touch(); time.sleep(60)",
         str(ready)], start_new_session=True,
    )
    # Bound this negative observation; do not replace the kernel observation.
    monkeypatch.setattr("devlegate.worker_supervisor.WORKER_TERMINATION_TIMEOUT", 0.1)
    try:
        deadline = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.exists()
        result = _run_opencode(
            [sys.executable, "-c", "pass"], "", cwd=tmp_path / "missing",
            containment=boundary, show_worker_output=False,
        )
        assert not result.worker_group_retired
        assert not result.process_started
        assert "not proved empty" in result.transport_error
        assert process.poll() is None
        assert provider.observe(boundary.identity) == "matching-live"
    finally:
        boundary.force_terminate()
        process.wait(timeout=5)
        assert boundary.wait_empty(5)
        boundary.destroy()


def test_real_joiner_exec_failure_is_started_fast_return_not_rejected_spawn(tmp_path):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    provider = LinuxCgroupContainmentProvider()
    boundary = provider.create(uuid.uuid4().hex)
    try:
        result = _run_opencode(
            [str(tmp_path / "missing-worker")], "", containment=boundary,
            show_worker_output=False,
        )
        assert result.process_started
        assert result.process_returncode != 0
        assert result.worker_group_retired
        assert provider.observe(boundary.identity) == "absent"
    finally:
        if boundary.path.exists():
            boundary.force_terminate()
            assert boundary.wait_empty(5)
            boundary.destroy()
