# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: F403, F405, I001
"""Daemon worker-loss and recovery supervision semantics."""

from _daemon_support import *  # noqa: F403,F405

from devlegate.execution_containment import (
    ContainmentError,
    DurableDeterministicContainmentProvider,
)
from devlegate.ipc_protocol import IPCRequest
from devlegate.ipc_server import dispatch_read_only
from service_harness import LiveService, compose_test_service_command

@pytest.mark.parametrize(
    "stage",
    ["checkpointing", "post-checkpoint", "publishing", "post-publication", "lifecycle"],
)
def test_service_survives_recoverable_stage_devlegate_error(
    tmp_path, monkeypatch, capsys, stage
):
    engine, _config, _state = make_engine(tmp_path, monkeypatch)
    engine.poll_interval = "1"
    first_iteration = threading.Event()
    allow_failure = threading.Event()
    calls = []
    stop_event = threading.Event()

    def iteration():
        calls.append(True)
        if len(calls) == 1:
            engine._state["phase"] = "agent_running"
            engine._state["execution_stage"] = stage
            first_iteration.set()
            allow_failure.wait(2)
            raise DevlegateError("simulated publication transport failure")
        stop_event.set()
        return 0

    monkeypatch.setattr(engine, "run_iteration", iteration)
    thread = threading.Thread(target=lambda: engine.serve(stop_event), daemon=True)
    thread.start()
    assert first_iteration.wait(2)
    allow_failure.set()
    engine.wake()
    thread.join(timeout=3)

    assert not thread.is_alive()
    assert calls == [True, True]
    assert engine._state["phase"] == "agent_running"
    assert engine._state["execution_stage"] == stage
    assert "simulated publication transport failure" in capsys.readouterr().out


def test_recovery_blocker_logs_changes_and_resets_after_validation(
    tmp_path, monkeypatch, capsys,
):
    engine, _config, _state = make_engine(tmp_path, monkeypatch)
    engine.poll_interval = "0"
    stop_event = threading.Event()
    outage = "simulated publication transport failure"
    changed = "simulated remote observation failure"
    errors = iter([outage, outage, changed, None, changed])
    waits = []

    def iteration():
        message = next(errors)
        engine._workflow_validation_succeeded = message is None
        if message is None:
            engine._state["phase"] = "idle"
            engine._publish_service_snapshot(lifecycle="ready")
            return 0
        engine._state.update(
            phase="agent_running", execution_stage="publishing",
        )
        raise DevlegateError(message)

    def wait(_stop_event, interval):
        snapshot = engine.service_snapshot()
        waits.append((interval, snapshot.lifecycle, snapshot.blocked_reason))
        return len(waits) == 5

    monkeypatch.setattr(engine, "run_iteration", iteration)
    monkeypatch.setattr(engine, "_wait_for_service_event", wait)
    # Idle and post-worker waits have no held prelaunch subject. Calculating
    # their interval must not open/validate SQLite for retry eligibility.
    monkeypatch.setattr(engine._runtime_store, "no_start_eligibility",
                        lambda *_: pytest.fail("ordinary wait queried retry authority"))
    assert engine.serve(stop_event) == 0
    assert waits == [
        (1, "blocked", outage),
        (1, "blocked", outage),
        (1, "blocked", changed),
        (0, "ready", None),
        (1, "blocked", changed),
    ]
    diagnostics = [line for line in capsys.readouterr().out.splitlines() if (
        "workflow blocked:" in line or "workflow is valid again" in line
    )]
    assert len(diagnostics) == 4
    assert diagnostics[0].endswith(f"workflow blocked: {outage}")
    assert diagnostics[1].endswith(f"workflow blocked: {changed}")
    assert diagnostics[2].endswith("workflow is valid again")
    assert diagnostics[3].endswith(f"workflow blocked: {changed}")


def test_recoverable_stage_error_keeps_once_semantics(tmp_path, monkeypatch):
    engine, _config, _state = make_engine(tmp_path, monkeypatch)
    engine._state["phase"] = "agent_running"
    engine._state["execution_stage"] = "publishing"
    monkeypatch.setattr(
        engine,
        "run_iteration",
        lambda: (_ for _ in ()).throw(DevlegateError("one-shot failure")),
    )

    with pytest.raises(DevlegateError, match="one-shot failure"):
        daemon.run_service(engine, once=True)


def test_workspace_preparation_conflict_keeps_hosted_service_blocked_and_alive(
    tmp_path, monkeypatch, capsys
):
    engine, _config, _state = make_engine(tmp_path, monkeypatch)
    engine.poll_interval = "1"
    first_iteration = threading.Event()
    allow_failure = threading.Event()
    stop_event = threading.Event()
    calls = []

    def iteration():
        calls.append(True)
        if len(calls) == 1:
            first_iteration.set()
            allow_failure.wait(2)
            raise WorkspacePreparationBlockedError(
                "execution branch is unrelated to planned code revision"
            )
        stop_event.set()
        return 0

    monkeypatch.setattr(engine, "run_iteration", iteration)
    thread = threading.Thread(target=lambda: engine.serve(stop_event), daemon=True)
    thread.start()
    assert first_iteration.wait(2)
    allow_failure.set()
    engine.wake()
    deadline = time.monotonic() + 2
    while (
        engine.service_snapshot().lifecycle != "blocked"
        and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    assert engine.service_snapshot().lifecycle == "blocked"
    assert (
        "unrelated to planned code revision"
        in engine.service_snapshot().blocked_reason
    )
    assert thread.is_alive()
    thread.join(timeout=3)

    assert not thread.is_alive()
    assert calls == [True, True]
    assert capsys.readouterr().out.count("workflow blocked:") == 1


def test_workspace_preparation_conflict_preserves_foreground_failure_status(
    tmp_path, monkeypatch
):
    engine, _config, _state = make_engine(tmp_path, monkeypatch)
    monkeypatch.setattr(
        engine,
        "run_iteration",
        lambda: (_ for _ in ()).throw(
            WorkspacePreparationBlockedError("workspace generation conflict")
        ),
    )

    assert daemon.run_service(engine, once=True) == 1


def test_stale_control_binding_is_a_workspace_preparation_refusal(
    tmp_path, monkeypatch
):
    engine, _config, state = make_engine(tmp_path, monkeypatch)
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    from _control_support import fixture_workspace

    workspace = fixture_workspace(engine, base, "stale-control")
    _persist_pending_execution(engine, state, workspace, base, "stale-control")
    control = engine.control_worktree
    tree = git(control, "rev-parse", "HEAD^{tree}").stdout.strip()
    unrelated = git(
        control, "commit-tree", tree, "-m", "divergent authority",
    ).stdout.strip()
    git(control, "reset", "--hard", unrelated)
    git(control, "push", "--force", "origin", engine.control_branch)
    branch_before = git(engine.repo, "rev-parse", workspace.branch).stdout.strip()
    binding_before = {
        key: engine._state[key]
        for key in (
            "execution_id",
            "execution_base_head",
            "execution_branch",
            "execution_path",
        )
    }

    with pytest.raises(
        WorkspacePreparationBlockedError, match="control history diverged"
    ):
        engine.run_iteration()

    assert {
        key: engine._state[key]
        for key in binding_before
    } == binding_before
    assert (
        git(engine.repo, "rev-parse", workspace.branch).stdout.strip()
        == branch_before
    )


def test_hosted_safe_control_descendant_adoption_survives_status_refresh(
    tmp_path, monkeypatch, capsys
):
    engine, _config, state = make_engine(tmp_path, monkeypatch)
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    from _control_support import fixture_workspace

    workspace = fixture_workspace(engine, base, "stale-control")
    _persist_pending_execution(engine, state, workspace, base, "stale-control")
    binding_before = {
        key: engine._state[key]
        for key in (
            "execution_id",
            "execution_base_head",
            "execution_branch",
            "execution_path",
        )
    }
    branch_before = git(engine.repo, "rev-parse", workspace.branch).stdout.strip()
    control = next((state / "worktrees").glob("*/control"))
    (control / "control-advance.txt").write_text("advance\n")
    git(control, "add", "control-advance.txt")
    git(control, "commit", "-m", "advance control")
    git(control, "push", "origin", "devlegate/control")

    preparation_attempted = threading.Event()
    worker_progress_published = threading.Event()
    attempts = []
    original_prepare = engine._prepare_execution_workspace
    original_publish = engine._publish_service_snapshot

    def prepare(plan):
        attempts.append(plan)
        preparation_attempted.set()
        return original_prepare(plan)

    def publish(**kwargs):
        original_publish(**kwargs)
        if preparation_attempted.is_set() and engine.service_snapshot().worker_running:
            worker_progress_published.set()

    monkeypatch.setattr(engine, "_prepare_execution_workspace", prepare)
    monkeypatch.setattr(engine, "_publish_service_snapshot", publish)
    monkeypatch.setattr(
        engine._workers, "run",
        lambda *_args, stop_request, **_kwargs: (
            stop_request.wait(), WorkerRunResult(1, None, None, None)
        )[1],
    )
    stop_event = threading.Event()
    thread = threading.Thread(target=lambda: engine.serve(stop_event), daemon=True)
    thread.start()
    try:
        assert preparation_attempted.wait(10)
        assert worker_progress_published.wait(10)

        snapshot = engine.service_snapshot()
        dispatch_read_only(engine, IPCRequest(1, "status", "status", {}))
        assert snapshot.lifecycle == "worker"
        assert snapshot.worker_running is True
        assert {
            key: engine._state[key]
            for key in binding_before
        } == binding_before
        assert engine._state["control_head"] == git(
            control, "rev-parse", "HEAD"
        ).stdout.strip()
        assert "execution_validated_control_head" not in engine._runtime_store.load()
        assert (
            git(engine.repo, "rev-parse", workspace.branch).stdout.strip()
            == branch_before
        )
    finally:
        stop_event.set()
        engine.wake()
        thread.join(timeout=15)
        assert not thread.is_alive()

    assert len(attempts) == 1
    assert "workflow blocked:" not in capsys.readouterr().out


def test_hosted_preparation_refusal_recovers_same_execution_without_restart(
    tmp_path, monkeypatch
):
    engine, _config, state = make_engine(tmp_path, monkeypatch)
    engine.poll_interval = "1"
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    from _control_support import fixture_workspace

    workspace = fixture_workspace(engine, base, "recoverable-preparation")
    _persist_pending_execution(
        engine, state, workspace, base, "recoverable-preparation"
    )
    binding_before = {
        key: engine._state[key]
        for key in (
            "execution_id",
            "execution_base_head",
            "execution_branch",
            "execution_path",
        )
    }
    preparation_refused = threading.Event()
    blocked_status_published = threading.Event()
    worker_started = threading.Event()
    release_worker = threading.Event()
    prepare_calls = []
    launched = []
    original_prepare = engine._prepare_execution_workspace
    original_publish = engine._publish_service_snapshot

    def prepare(plan):
        prepare_calls.append(plan)
        if len(prepare_calls) == 1:
            preparation_refused.set()
            raise ExecutionWorkspaceError(
                "submodule materialization temporarily failed"
            )
        return original_prepare(plan)

    def publish(**kwargs):
        original_publish(**kwargs)
        if (
            preparation_refused.is_set()
            and engine.published_status_payload()["plan"]["action"] == "blocked"
        ):
            blocked_status_published.set()

    def worker(_workspace, _prompt, **_kwargs):
        launched.append(
            {
                key: engine._state[key]
                for key in binding_before
            }
        )
        worker_started.set()
        release_worker.wait()
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine, "_prepare_execution_workspace", prepare)
    monkeypatch.setattr(engine, "_publish_service_snapshot", publish)
    monkeypatch.setattr(engine._workers, "run", worker)
    stop_event = threading.Event()
    thread = threading.Thread(target=lambda: engine.serve(stop_event), daemon=True)
    thread.start()
    try:
        assert preparation_refused.wait(10)
        assert blocked_status_published.wait(10)
        assert engine.service_snapshot().lifecycle == "blocked"
        assert (
            "submodule materialization temporarily failed"
            in engine.published_status_payload()["plan"]["reason"]
        )
        assert engine.service_snapshot().worker_running is False
        assert {
            key: engine._state[key]
            for key in binding_before
        } == binding_before

        engine.wake()
        assert worker_started.wait(10)
        assert launched == [binding_before]
        assert engine.service_snapshot().lifecycle == "worker"
        assert engine.service_snapshot().blocked_reason is None
        assert engine.service_snapshot().worker_running is True
    finally:
        stop_event.set()
        release_worker.set()
        engine.wake()
        thread.join(timeout=15)
        assert not thread.is_alive()

    assert len(prepare_calls) == 2
    assert len(launched) == 1


def test_actual_unrelated_execution_branch_keeps_hosted_service_available(
    tmp_path, monkeypatch
):
    engine, _config, state = make_engine(tmp_path, monkeypatch)
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        engine.repo, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )
    from resource_helpers import materialize_worktree

    workspace = materialize_worktree(manager, base)
    git(engine.repo, "worktree", "remove", workspace.path)
    orphan = tmp_path / "orphan"
    git(engine.repo, "worktree", "add", "--detach", orphan, base)
    git(orphan, "switch", "--orphan", "unrelated")
    (orphan / "unrelated.txt").write_text("unrelated\n")
    git(orphan, "add", ".")
    git(orphan, "commit", "-m", "unrelated")
    unrelated = git(orphan, "rev-parse", "HEAD").stdout.strip()
    git(engine.repo, "worktree", "remove", orphan)
    git(engine.repo, "branch", "-f", workspace.branch, unrelated)
    _persist_pending_execution(engine, state, workspace, base, "old-lineage")

    stop_event = threading.Event()
    thread = threading.Thread(target=lambda: engine.serve(stop_event), daemon=True)
    thread.start()
    deadline = time.monotonic() + 3
    while engine.service_snapshot().lifecycle != "blocked":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    snapshot = engine.service_snapshot()
    assert "execution branch creation CAS failed" in snapshot.blocked_reason
    assert "no existing ref is adopted" in snapshot.blocked_reason
    assert git(engine.repo, "rev-parse", workspace.branch).stdout.strip() == unrelated
    assert thread.is_alive()
    assert not (workspace.path / "unrelated.txt").exists()
    stop_event.set()
    engine.wake()
    thread.join(timeout=3)
    assert not thread.is_alive()


def test_workspace_preparation_error_keeps_hosted_service_blocked_and_alive(
    tmp_path, monkeypatch, capsys
):
    engine, _config, _state = make_engine(tmp_path, monkeypatch)
    engine.poll_interval = "1"
    first_iteration = threading.Event()
    allow_failure = threading.Event()
    blocked_status_published = threading.Event()
    stop_event = threading.Event()
    calls = []
    original_publish = engine._publish_service_snapshot

    def prepare(_plan):
        calls.append(True)
        first_iteration.set()
        # The assertion thread releases this gate even when startup fails.
        allow_failure.wait()
        raise ExecutionWorkspaceError("submodule materialization failed")

    def publish(**kwargs):
        original_publish(**kwargs)
        snapshot = engine.service_snapshot()
        if (
            first_iteration.is_set()
            and snapshot.lifecycle == "blocked"
            and "submodule materialization failed" in (snapshot.blocked_reason or "")
        ):
            blocked_status_published.set()

    monkeypatch.setattr(
        engine,
        "_prepare_execution_workspace",
        prepare,
    )
    monkeypatch.setattr(engine, "_publish_service_snapshot", publish)
    thread = threading.Thread(target=lambda: engine.serve(stop_event), daemon=True)
    thread.start()
    try:
        assert first_iteration.wait(15)
        allow_failure.set()
        assert blocked_status_published.wait(15)

        snapshot = engine.service_snapshot()
        assert snapshot.lifecycle == "blocked"
        assert "submodule materialization failed" in snapshot.blocked_reason
        assert thread.is_alive()
        assert engine._state["phase"] == "agent_pending"
        assert snapshot.worker_running is False
    finally:
        stop_event.set()
        allow_failure.set()
        engine.wake()
        thread.join(timeout=15)
        assert not thread.is_alive()

    output = capsys.readouterr().out
    assert "workflow blocked: submodule materialization failed" in output
    assert calls

@pytest.mark.parametrize("kind", ["operator_abort"])
def test_controlled_worker_interruption_is_persisted_and_preserves_workspace(
    tmp_path, monkeypatch, kind, capsys
):
    engine, config, _state = make_engine(tmp_path, monkeypatch)
    stop_intent = daemon.ShutdownIntent()
    workspace_path = []

    def worker(workspace, _prompt, **_kwargs):
        workspace_path.append(workspace.path)
        (workspace.path / "partial-work.txt").write_text("preserve\n")
        stop_intent.request(kind)
        return WorkerRunResult(-2, None, None, None, kind)

    monkeypatch.setattr(engine._workers, "run", worker)
    assert engine.serve(stop_intent) == 0
    assert engine._state["phase"] == "idle"
    assert workspace_path[0].joinpath("partial-work.txt").read_text() == "preserve\n"
    metadata = engine._state["failed_executions"]["T-1"]
    assert metadata["interrupted"] is True
    assert metadata["interruption_kind"] == kind
    assert metadata["reason"] == "interrupted: " + kind.replace("_", " ")
    output = capsys.readouterr().out
    assert "execution interrupted: " + kind.replace("_", " ") in output
    assert "execution failed;" not in output

    fresh = ServiceEngine(config)
    failure = fresh.status_view().failed_executions[0]
    assert failure.interruption_kind == kind
    assert fresh._state.get("manual_retry_required") is None
    calls = []
    monkeypatch.setattr(
        fresh._workers,
        "run",
        lambda _workspace, _prompt, **_kwargs: (
            calls.append(True),
            WorkerRunResult(1, None, None, None),
        )[1],
    )
    assert run_test_iteration(fresh) == 1
    assert calls == [True]
    assert "stop --force was admitted" not in capsys.readouterr().out

@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_sigkill_parent_and_retry_refuses_duplicate_worker(
    tmp_path, monkeypatch, short_state_dir
):
    working, config, _state = control_fixture(tmp_path)
    config.write_text(
        config.read_text().replace(str(tmp_path / "state"), str(short_state_dir))
    )
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    marker = tmp_path / "retry-processes.jsonl"
    attempt = tmp_path / "attempted"
    worker = tmp_path / "worker.py"
    worker.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, pathlib, subprocess, sys, time\n"
        f"attempt = pathlib.Path({str(attempt)!r})\n"
        "if not attempt.exists():\n"
        "    attempt.touch()\n"
        "    raise SystemExit(1)\n"
        "child = subprocess.Popen([sys.executable, '-c', "
        "'import time; time.sleep(60)'])\n"
        "with pathlib.Path(os.environ['DEVLEGATE_TEST_MARKER']).open('a') as file:\n"
        "    file.write(json.dumps({'worker': os.getpid(), "
        "'child': child.pid}) + '\\n')\n"
        "time.sleep(60)\n"
    )
    worker.chmod(0o755)
    config.write_text(
        config.read_text().replace("OPENCODE_BIN=true", f"OPENCODE_BIN={worker}")
    )
    initial = ServiceEngine(config)
    initial._workers.containment_provider = DurableDeterministicContainmentProvider(
        tmp_path / "registry-config" / "containment",
    )
    assert run_test_iteration(initial) == 1
    environment = {
        **os.environ,
        "DEVLEGATE_TEST_MARKER": str(marker),
        "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
    }
    daemon_process = subprocess.Popen(
        compose_test_service_command(
            [
                sys.executable,
                "-m",
                "devlegate",
                "--env",
                str(config),
                "foreground",
            ],
            tmp_path / "registry-config" / "containment",
        ),
        cwd=working,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    socket_path = ServiceEngine(config).ipc_socket_path
    for _ in range(500):
        if socket_path.exists():
            break
        time.sleep(0.01)
    first = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "devlegate",
            "--env",
            str(config),
            "retry",
            "T-1",
        ],
        cwd=working,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(500):
            if marker.exists():
                break
            time.sleep(0.01)
        assert marker.exists(), first.communicate(timeout=10)
        first.communicate(timeout=10)
        processes = [json.loads(line) for line in marker.read_text().splitlines()]
        assert len(processes) == 1
        assert os.kill(processes[0]["worker"], 0) is None

        second = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "devlegate",
                "--env",
                str(config),
                "retry",
                "T-1",
            ],
            cwd=working,
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = second.communicate(timeout=10)
        assert second.returncode == 1, (stdout, stderr)
        assert "expired before claim; request was not admitted" in stderr
        assert len(marker.read_text().splitlines()) == 1
    finally:
        if first.poll() is None:
            first.communicate(timeout=10)
        if daemon_process.poll() is None:
            daemon_process.kill()
            daemon_process.wait(timeout=10)
        stdout, stderr = daemon_process.communicate(timeout=10)
        print("daemon output:", stdout, stderr)
        if marker.exists():
            processes = [json.loads(line) for line in marker.read_text().splitlines()]
            if processes:
                try:
                    os.killpg(processes[0]["worker"], signal.SIGKILL)
                except ProcessLookupError:
                    pass

@pytest.mark.skipif(not hasattr(os, "pidfd_open"), reason="requires Linux pidfds")
def test_natural_leader_exit_with_live_descendant_blocks_post_worker(
    tmp_path, monkeypatch, request
):
    from devlegate.execution_result import ExecutionReportStore

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    marker = tmp_path / "natural-worker.json"
    worker = tmp_path / "natural-worker.py"
    worker.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, pathlib, subprocess, sys, time\n"
        "ack = pathlib.Path(os.environ['DEVLEGATE_TEST_IDENTITY_ACK'])\n"
        "deadline = time.monotonic() + 5\n"
        "while not ack.exists():\n"
        "    assert time.monotonic() < deadline, 'identity acknowledgement lost'\n"
        "    time.sleep(.01)\n"
        "child = subprocess.Popen([sys.executable, '-c', "
        "'import time; time.sleep(60)'], stdin=subprocess.DEVNULL, "
        "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "pathlib.Path(os.environ['DEVLEGATE_TEST_MARKER']).write_text("
        "json.dumps({'worker': os.getpid(), 'child': child.pid}))\n"
        "sys.stdout.close(); sys.stderr.close(); os._exit(0)\n"
    )
    config.write_text(
        config.read_text().replace("OPENCODE_BIN=true", f"OPENCODE_BIN={worker}")
    )
    worker.chmod(0o755)
    monkeypatch.chdir(working)
    monkeypatch.setenv("DEVLEGATE_TEST_MARKER", str(marker))

    def drain_fixture_processes():
        LiveService.drain_tagged_processes(
            os.fsencode(f"DEVLEGATE_TEST_MARKER={marker}")
        )

    # Register before launch, independently of the marker being written or read.
    request.addfinalizer(drain_fixture_processes)
    engine = ServiceEngine(config)
    provider = engine._workers.containment_provider
    create = provider.create

    def blocked_retirement(launch_id):
        boundary = create(launch_id)

        def refuse_signal():
            raise ContainmentError("injected termination failure with live descendant")

        monkeypatch.setattr(boundary, "force_terminate", refuse_signal)
        return boundary

    monkeypatch.setattr(provider, "create", blocked_retirement)
    original_worker = engine._workers.run

    def run_worker(workspace, prompt, **_kwargs):
        result = original_worker(workspace, prompt, **_kwargs)
        assert result.worker_group_retired is False
        return result

    monkeypatch.setattr(engine._workers, "run", run_worker)
    with pytest.raises(
        DevlegateError,
        match="worker retirement is unproven; inspect the execution log and "
        "containment before retrying",
    ):
        run_test_iteration(engine)
    assert marker.exists()
    processes = json.loads(marker.read_text())
    assert os.kill(processes["child"], 0) is None
    assert engine._state["phase"] == "agent_running"
    assert engine._state["execution_stage"] == "worker-running"
    assert engine._state["worker_identity"]["pid"] == processes["worker"]
    control = next((state / "worktrees").glob("*/control"))
    assert not list((control / "executions").glob("**/*.json"))
    restarted = ServiceEngine(config)
    monkeypatch.setattr(
        restarted._workers,
        "run",
        lambda *_args, **_kwargs: pytest.fail(
            "restart reconciliation launched worker"
        ),
    )
    attempt = engine._runtime_store.worker_attempt(engine._state["execution_id"])
    pending = engine._state["pending_execution_report"]
    assert attempt.returncode == 0 and attempt.boundary_inode is not None
    assert not attempt.settled and pending is not None
    with pytest.raises(
        DevlegateError, match="known worker return held pending retirement",
    ):
        run_test_iteration(restarted)
    assert os.kill(processes["child"], 0) is None
    assert restarted._runtime_store.worker_attempt(attempt.execution_id) == attempt
    assert restarted._state["pending_execution_report"] == pending
    assert not list((control / "executions").glob("**/*.json"))
    drain_fixture_processes()
    deadline = time.monotonic() + 5
    while restarted._workers.containment_provider.observe(attempt.containment_id) != (
        "absent"
    ):
        assert time.monotonic() < deadline
        time.sleep(.01)
    assert run_test_iteration(restarted) == 1
    assert restarted._runtime_store.worker_attempt(attempt.execution_id).settled
    [report] = ExecutionReportStore(control).list("T-1")
    assert report.execution_id == attempt.execution_id
    assert report.result.process_returncode == 0
    assert restarted._state["phase"] == "idle"
