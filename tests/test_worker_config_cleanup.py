# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Config lifetime at setup, admission and inert worker completion boundaries."""

import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from devlegate import opencode_adapter, worker_supervisor
from devlegate.execution_workspace import ExecutionWorkspace
from devlegate.opencode_adapter import OpenCodeAdapter, PreparedBlackboard
from devlegate.worker_egress import OpenCodeRunResult
from devlegate.worker_supervisor import (
    WorkerSupervisor,
)


@pytest.fixture
def config_lifetime(tmp_path, monkeypatch, borrowed):
    outer = tmp_path / "outer-owner"
    outer.mkdir()
    marker = outer / "unrelated"
    marker.write_text("retain")
    channel = SimpleNamespace(path=outer / "board.sock", token="token")
    blackboard = (
        PreparedBlackboard.install(channel, outer / "opencode") if borrowed else None
    )
    allocations = []
    cleanups = []
    mkdtemp = tempfile.mkdtemp
    rmtree = shutil.rmtree

    def allocate(*, prefix):
        path = Path(mkdtemp(prefix=prefix, dir=outer))
        allocations.append(path)
        return str(path)

    def cleanup(path, **kwargs):
        cleanups.append(path)
        return rmtree(path, **kwargs)

    monkeypatch.setattr(opencode_adapter.tempfile, "mkdtemp", allocate)
    monkeypatch.setattr(opencode_adapter.shutil, "rmtree", cleanup)

    def verify():
        assert marker.read_text() == "retain"
        assert outer.is_dir()
        if borrowed:
            assert allocations == []
            assert cleanups == []
            assert blackboard.config_dir.is_dir()
            assert (blackboard.config_dir / "tools/devlegate_blackboard.ts").is_file()
        else:
            assert len(allocations) == 1
            assert cleanups == allocations
            assert not allocations[0].exists()

    return SimpleNamespace(blackboard=blackboard, verify=verify)


@pytest.mark.parametrize(
    ("operation", "name", "exception_type", "borrowed"),
    [
        ("mkdir", "tools", OSError, False),
        ("read_text", "report.ts", OSError, False),
        ("read_text", "report.ts", OSError, True),
        ("read_text", "report.ts", KeyboardInterrupt, False),
        ("read_text", "report.ts", KeyboardInterrupt, True),
        ("read_text", "change_client.ts", OSError, False),
        ("read_text", "change_client.ts", OSError, True),
        ("read_text", "change_client.ts", KeyboardInterrupt, False),
        ("read_text", "change_client.ts", KeyboardInterrupt, True),
        ("write_text", "check.ts", KeyboardInterrupt, False),
        ("dumps", None, OSError, False),
        ("dumps", None, OSError, True),
    ],
)
def test_setup_failure_preserves_exception_and_config_owner(
    tmp_path, monkeypatch, config_lifetime, operation, name, exception_type,
):
    error = exception_type("injected setup failure")
    if name is not None:
        original = getattr(Path, operation)

        def fail(path, *args, **kwargs):
            if path.name == name:
                raise error
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, operation, fail)
    else:
        def fail(*args, **kwargs):
            raise error

        target = opencode_adapter.json if operation == "dumps" else opencode_adapter
        monkeypatch.setattr(target, operation, fail)

    monkeypatch.setattr(
        worker_supervisor, "_run_opencode",
        lambda *args, **kwargs: pytest.fail("setup failure must not invoke worker"),
    )
    supervisor = WorkerSupervisor(OpenCodeAdapter("unused", "model", ""))
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    revisions = SimpleNamespace(path=tmp_path / "revisions.sock", token="token")
    with pytest.raises(exception_type) as caught:
        supervisor.run(
            workspace, "prompt", execution_id="setup-failure", revisions=revisions,
            blackboard=config_lifetime.blackboard,
        )
    assert caught.value is error
    assert supervisor.active_count == 0
    config_lifetime.verify()


@pytest.mark.parametrize(
    ("exit_kind", "borrowed"),
    [("cancel", False), ("oserror", False), ("success", False), ("success", True)],
)
def test_admission_and_worker_exit_close_only_dedicated_config(
    tmp_path, monkeypatch, config_lifetime, exit_kind,
):
    supervisor = WorkerSupervisor(OpenCodeAdapter("unused", "model", ""))
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)
    calls = []
    error = KeyboardInterrupt() if exit_kind == "cancel" else OSError("worker failure")

    def inert_worker(*args, **kwargs):
        calls.append(True)
        config = Path(kwargs["env"]["OPENCODE_CONFIG_DIR"])
        assert (config / "tools/devlegate_report.ts").is_file()
        assert (config / "plugins/diagnostics.js").is_file()
        if exit_kind in {"cancel", "oserror"}:
            raise error
        kwargs["event_handler"]({
            "type": "tool_use",
            "part": {"type": "tool", "tool": "devlegate_report", "state": {
                "status": "completed", "input": {
                    "outcome": "completed", "summary": "done",
                    "remaining": [], "questions": [],
                },
            }},
        })
        return OpenCodeRunResult(0)

    monkeypatch.setattr(worker_supervisor, "_run_opencode", inert_worker)
    def run():
        return supervisor.run(
            workspace, "prompt", execution_id="execution",
            blackboard=config_lifetime.blackboard,
        )

    if exit_kind == "cancel":
        with pytest.raises(KeyboardInterrupt) as caught:
            run()
        assert caught.value is error
    else:
        result = run()
        if exit_kind == "oserror":
            assert result.transport_error == str(error)
            assert not result.worker_group_retired
            assert not result.process_started
        else:
            assert result.egress_ok
            assert result.claim.summary == "done"
    assert calls == [True]
    assert supervisor.active_count == 0
    config_lifetime.verify()
