# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""No-start owner convergence at real SQLite/containment/reopen boundaries."""

import json
import sqlite3
import sys

import pytest
from _control_support import Devlegate, control_fixture, invoke
from runtime_helpers import run_test_iteration

from devlegate.blackboard_store import BlackboardStore
from devlegate.execution_containment import (
    LinuxCgroupContainmentProvider,
    probe_containment,
)
from devlegate.execution_result import ExecutionReportStore
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime import DevlegateError, WorkspacePreparationBlockedError
from devlegate.runtime_store import SQLiteRuntimeStore
from devlegate.worker_attempt import WorkerAttemptState
from devlegate.worker_supervisor import WorkerAdmissionClosed


class OwnerLost(BaseException):
    pass


def test_first_launch_stage_drain_reopens_and_runs_inert_worker_once(
    tmp_path, monkeypatch,
):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    marker = tmp_path / "invocations"
    worker = tmp_path / "inert-worker"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "assert sys.stdin.read()\n"
        f"with pathlib.Path({str(marker)!r}).open('a') as f: f.write('started\\n')\n"
        "claim = dict(outcome='completed', summary='inert worker', "
        "remaining=[], questions=[])\n"
        "print(json.dumps(dict(type='tool_use', part=dict(type='tool', "
        "tool='devlegate_report', state=dict(status='completed', input=claim)))))\n"
    )
    worker.chmod(0o755)
    config.write_text(config.read_text() + f"\nOPENCODE_BIN={worker}\n")
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    save = owner._save_state

    def drain(phase, **fields):
        save(phase, **fields)
        if fields.get("execution_stage") == "worker-launch":
            owner.request_lifecycle("stop", "first-launch-drain")

    monkeypatch.setattr(owner, "_save_state", drain)
    assert run_test_iteration(owner) == 0
    first = owner._execution_generation_binding().worker_attempt()
    assert first.state == WorkerAttemptState.CLOSED
    assert not marker.exists()
    restored = Devlegate(config)
    assert restored._state["phase"] == "agent_pending"
    assert run_test_iteration(restored) == 0
    latest = restored._runtime_store.worker_attempt(first.execution_id)
    assert latest.state in {WorkerAttemptState.RETIRED, WorkerAttemptState.FAST_EXIT}
    assert latest.attempt == first.attempt + 1 and latest.launch_id != first.launch_id
    assert (latest.execution_id, latest.generation, latest.start) == (
        first.execution_id, first.generation, first.start,
    )
    assert marker.read_text() == "started\n"
    [report] = ExecutionReportStore(restored.control_worktree).list("T-1")
    assert report.result.process_started


@pytest.mark.parametrize("cut", [
    "before-settle", "after-settle", "before-dispatch", "uncut", "live",
    "drain", "cancelled",
])
def test_definitive_rejection_owner_and_reopen_cuts(tmp_path, monkeypatch, cut):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    repo, config, _state = control_fixture(tmp_path)
    initialized = invoke(repo, "control", "init", config=config)
    assert initialized.returncode == 0, initialized.stderr
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    launches, inserts, trees = [], [], []

    class RejectedSpawnProvider(LinuxCgroupContainmentProvider):
        def create(self, launch_id):
            boundary = super().create(launch_id)
            spawn = boundary.spawn

            def reject(command, **kwargs):
                launches.append(launch_id)
                workspace = kwargs["cwd"]
                if len(launches) == 1:
                    # Preserve both tracked and untracked operator contributions.
                    (workspace / "README.md").write_bytes(b"tracked WIP\x00\n")
                    (workspace / "operator-wip").write_bytes(b"untracked WIP\x00\n")
                    BlackboardStore(owner._runtime_store, "T-1").save(
                        "Retained note", "No-start WIP context", "text",
                        execution=owner._state["execution_id"],
                    )
                return spawn(command, **{**kwargs, "cwd": tmp_path / "absent"})

            boundary.spawn = reject
            return boundary

    connect = SQLiteRuntimeStore._connect

    def observed_connect(store, **kwargs):
        connection = connect(store, **kwargs)

        def observe(action, table, _column, _database, _source):
            if (launches and action == sqlite3.SQLITE_INSERT
                    and table == "checkpoint_formation"):
                inserts.append(table)
            return sqlite3.SQLITE_OK

        connection.set_authorizer(observe)
        return connection

    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", observed_connect)

    def instrument(engine):
        engine._workers.containment_provider = RejectedSpawnProvider()
        git = engine._git_runtime

        def observed_git(path, *args, **kwargs):
            if launches and "write-tree" in args:
                trees.append(args)
            return git(path, *args, **kwargs)

        monkeypatch.setattr(engine, "_git_runtime", observed_git)
        monkeypatch.setattr(
            engine, "_worker_return_report", lambda *_: pytest.fail("synthetic report"),
        )

    instrument(owner)
    settle = ResourceBinding.settle_worker

    def cut_settle(binding, *args, **kwargs):
        if cut == "before-settle":
            raise OwnerLost()
        settle(binding, *args, **kwargs)
        if cut == "after-settle":
            raise OwnerLost()

    monkeypatch.setattr(ResourceBinding, "settle_worker", cut_settle)
    if cut in {"before-settle", "after-settle"}:
        with pytest.raises(OwnerLost):
            run_test_iteration(owner)
    else:
        assert run_test_iteration(owner) == 0
    monkeypatch.setattr(ResourceBinding, "settle_worker", settle)
    first = owner._execution_generation_binding().worker_attempt()
    execution = first.execution_id
    generation = first.generation
    assert first.state == (WorkerAttemptState.ADMITTED if cut == "before-settle"
                           else WorkerAttemptState.LAUNCH_FAILED)
    assert first.identity is None and first.start
    assert launches == [first.launch_id]

    if cut == "cancelled":
        with owner._lock():
            owner._save_state(
                "agent_pending", execution_interruption_kind="operator_abort",
            )
    if cut == "drain":
        run = owner._workers.run

        def closed(*_args, **_kwargs):
            raise WorkerAdmissionClosed()

        monkeypatch.setattr(owner._workers, "run", closed)
        assert run_test_iteration(owner) == 0
        closed_attempt = owner._execution_generation_binding().worker_attempt()
        assert closed_attempt.state == WorkerAttemptState.CLOSED
        assert owner._state["execution_start_head"] == first.start
        with sqlite3.connect(owner._runtime_store.path) as connection:
            assert connection.execute(
                "SELECT count(*) FROM worker_attempt WHERE state = 'launch-failed'",
            ).fetchone() == (1,)
        monkeypatch.setattr(owner._workers, "run", run)

    if cut == "before-dispatch":
        restored = Devlegate(config)
        instrument(restored)
        admit = ResourceBinding.prepare_worker_admission

        def cut_admit(*_args, **_kwargs):
            raise OwnerLost()

        monkeypatch.setattr(ResourceBinding, "prepare_worker_admission", cut_admit)
        with pytest.raises(OwnerLost):
            run_test_iteration(restored)
        monkeypatch.setattr(ResourceBinding, "prepare_worker_admission", admit)

    for reopen in range(3):
        if cut == "live" and reopen == 0:
            restored = owner
        else:
            restored = Devlegate(config)
            instrument(restored)
        if cut in {"before-settle", "cancelled"}:
            reason = "unknown" if cut == "before-settle" else "cancelled"
            with pytest.raises(DevlegateError, match=reason):
                run_test_iteration(restored)
        else:
            with pytest.raises(
                WorkspacePreparationBlockedError, match="two proved launch rejections",
            ):
                run_test_iteration(restored)
            assert len(launches) == 2
            assert launches[0] != launches[1]
            assert restored.service_snapshot().blocked_reason
        with sqlite3.connect(owner._runtime_store.path) as connection:
            raw = json.loads(connection.execute(
                "SELECT payload FROM runtime_state",
            ).fetchone()[0])
            assert raw["execution_id"] == execution
            assert raw.get("pending_execution_report") is None
            assert not raw.get("failed_executions")
            for table, count in (
                ("execution", 1), ("checkpoint_formation", 0),
                ("report_publication", 0),
            ):
                assert connection.execute(
                    f"SELECT count(*) FROM {table}",
                ).fetchone() == (count,)
        binding = restored._execution_generation_binding()
        assert binding.intent["generation"] == generation
        latest = binding.worker_attempt()
        assert latest.start == first.start
        assert latest.attempt == (1 if cut in {"before-settle", "cancelled"} else
                                  3 if cut == "drain" else 2)
        assert (binding.manager.path / "README.md").read_bytes() == b"tracked WIP\x00\n"
        assert (binding.manager.path / "operator-wip").read_bytes() == (
            b"untracked WIP\x00\n"
        )
        notes = BlackboardStore(restored._runtime_store, "T-1")
        [note] = notes.list(None)["entries"]
        assert notes.read(note["id"], None)["content"] == "No-start WIP context"
        with restored._lock():
            if cut in {"before-settle", "cancelled"}:
                with pytest.raises(DevlegateError, match="not currently retryable"):
                    restored._validate_retry_admission("T-1")
            else:
                restored._validate_retry_admission("T-1")
    assert not inserts and not trees


@pytest.mark.parametrize("reopen", [False, True])
@pytest.mark.parametrize("rejections", [1, 2])
def test_rejected_launch_continues_same_dirty_execution_to_real_worker(
    tmp_path, monkeypatch, reopen, rejections,
):
    capability = probe_containment()
    if not capability.usable:
        pytest.skip(f"real delegated cgroup unavailable: {capability.status}")
    repo, config, _state = control_fixture(tmp_path)
    initialized = invoke(repo, "control", "init", config=config)
    assert initialized.returncode == 0, initialized.stderr
    worker = tmp_path / "inert-worker"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "assert sys.stdin.read()\n"
        "assert pathlib.Path('operator-wip').read_bytes() == b'retain\\x00'\n"
        "assert pathlib.Path('README.md').read_bytes() == b'tracked WIP\\n'\n"
        "claim = dict(outcome='completed', summary='inert worker', "
        "remaining=[], questions=[])\n"
        "print(json.dumps(dict(type='tool_use', part=dict(type='tool', "
        "tool='devlegate_report', state=dict(status='completed', input=claim)))))\n"
    )
    worker.chmod(0o755)
    config.write_text(config.read_text() + f"\nOPENCODE_BIN={worker}\n")
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    launches = []

    class RejectOnce(LinuxCgroupContainmentProvider):
        def create(self, launch_id):
            boundary = super().create(launch_id)
            launches.append(launch_id)
            if len(launches) <= rejections:
                spawn = boundary.spawn

                def reject(command, **kwargs):
                    (kwargs["cwd"] / "operator-wip").write_bytes(b"retain\x00")
                    (kwargs["cwd"] / "README.md").write_bytes(b"tracked WIP\n")
                    if len(launches) == 1:
                        BlackboardStore(owner._runtime_store, "T-1").save(
                            "Retained note", "Manual retry context", "text",
                            execution=owner._state["execution_id"],
                        )
                    return spawn(command, **{**kwargs, "cwd": tmp_path / "absent"})

                boundary.spawn = reject
            return boundary

    provider = RejectOnce()
    owner._workers.containment_provider = provider
    assert run_test_iteration(owner) == 0
    first = owner._execution_generation_binding().worker_attempt()
    assert first.state == WorkerAttemptState.LAUNCH_FAILED
    if rejections == 2:
        with pytest.raises(DevlegateError, match="two proved launch rejections"):
            run_test_iteration(owner)
    if reopen:
        owner = Devlegate(config)
        owner._workers.containment_provider = provider
    if rejections == 2:
        assert owner.retry("T-1") == 0
    else:
        assert run_test_iteration(owner) == 0
    latest = owner._execution_generation_binding().worker_attempt()
    assert latest.execution_id == first.execution_id
    assert latest.generation == first.generation and latest.start == first.start
    assert latest.state in {WorkerAttemptState.RETIRED, WorkerAttemptState.FAST_EXIT}
    assert len(launches) == len(set(launches)) == rejections + 1
    notes = BlackboardStore(owner._runtime_store, "T-1")
    [note] = notes.list(None)["entries"]
    assert notes.read(note["id"], None)["content"] == "Manual retry context"
    [report] = ExecutionReportStore(owner.control_worktree).list("T-1")
    assert report.execution_id == first.execution_id
    assert report.result.process_started
    assert report.result.claim.summary == "inert worker"
    with sqlite3.connect(owner._runtime_store.path) as connection:
        assert connection.execute(
            "SELECT count(*) FROM worker_attempt WHERE state = 'launch-failed'",
        ).fetchone() == (rejections,)
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (1,)
        assert connection.execute(
            "SELECT count(*) FROM checkpoint_formation",
        ).fetchone() == (1,)
