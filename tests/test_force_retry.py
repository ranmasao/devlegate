# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: I001
"""Regression coverage for forced retry admission and recovery."""

from __future__ import annotations

import pytest
import threading
from git_support import control_publisher
from runtime_helpers import run_test_iteration
from _control_support import (
    control_fixture,
    git,
    invoke,
    persist_agent_running,
    state_payload,
)

from devlegate.cli import DevlegateError
import devlegate.runtime as runtime
from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.git import resolve_object
from devlegate.ipc_server import UnixIPCServer
from _ipc_support import request as ipc_request
from devlegate.runtime import (
    OperatorCommand,
    ServiceEngine,
    _retry_request_fingerprint,
)
from devlegate.worker_egress import WorkerRunResult


def _force_command(request_id="force-request"):
    return OperatorCommand(
        request_id,
        "retry",
        _retry_request_fingerprint("T-1", True),
        "T-1",
        force=True,
    )


@pytest.mark.parametrize("cut", ["before-formation", "after-effects"])
def test_force_retry_timeout_after_evidence_before_receipt(tmp_path, monkeypatch, cut):
    engine, workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    (workspace.path / "progress.txt").write_text("preserved\n")
    engine.ensure_hosted_views()
    expected = engine._retry_binding("T-1")
    if cut == "after-effects":
        monkeypatch.setattr(runtime, "OPERATOR_ADMISSION_TIMEOUT", 0.05)
    queued = threading.Event()
    timed_out = threading.Event()
    evidence_saved = threading.Event()
    release = threading.Event()
    responses = []
    original_save = engine._save_state
    original_formation = engine._record_formation
    head = git(workspace.path, "rev-parse", "HEAD").stdout.strip()

    def wake():
        if not engine._operator_waiting:
            return
        event = engine._operator_waiting[0].admission_event
        original_wait = event.wait

        def wait(timeout):
            result = original_wait(timeout)
            if not result:
                timed_out.set()
            return result

        event.wait = wait
        queued.set()

    def save(phase, **fields):
        if cut == "after-effects" and "force_retry_provenance" in fields:
            evidence_saved.set()
            assert release.wait(10)
        return original_save(phase, **fields)

    def record_formation(formation):
        if (cut == "before-formation" and formation.purpose == "force"
                and formation.stage == "admitted"):
            evidence_saved.set()
            assert release.wait(10)
        return original_formation(formation)

    monkeypatch.setattr(engine, "wake", wake)
    monkeypatch.setattr(engine, "_save_state", save)
    monkeypatch.setattr(engine, "_record_formation", record_formation)
    server = UnixIPCServer(engine, engine.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: engine.request_lifecycle(intent, rid, force=force)
    ))
    server.start()
    forced = []
    drainer = threading.Thread(target=lambda: forced.append(ipc_request(
        engine.ipc_socket_path, "force-at-checkpoint", "stop", {"force": True},
    )))
    def submit():
        try:
            responses.append(engine.submit_retry(
                "T-1", force=True, request_id="force-request", expected=expected,
            ))
        except DevlegateError as error:
            responses.append(error)

    client = threading.Thread(target=submit)
    client.start()
    assert queued.wait(5)
    command, _ = engine._claim_owner_work(True)
    owner_errors = []

    def admit():
        try:
            engine._admit_operator_command(command)
        except DevlegateError as error:
            owner_errors.append(error)

    owner = threading.Thread(target=admit)
    owner.start()
    try:
        assert evidence_saved.wait(10)
        if cut == "after-effects":
            assert timed_out.wait(5)
            assert git(
                engine.repo, "show",
                "refs/devlegate/recovery/force-retry/T-1/E1:progress.txt",
            ).stdout == "preserved\n"
        else:
            assert engine._runtime_store.formation("E1") is None
        drainer.start()
        from test_ipc_waiting import wait_for

        wait_for(engine, engine._lifecycle_drain_pending)
        assert not forced
    finally:
        release.set()
        owner.join(10)
        client.join(10)
        if drainer.ident is not None:
            drainer.join(10)
        server.stop()
    assert not owner.is_alive() and not client.is_alive()
    assert not drainer.is_alive() and forced[0].result["force"] is True
    engine._release_operator_command()
    assert len(responses) == 1
    if cut == "before-formation":
        assert owner_errors[0].code == responses[0].code == "draining"
        assert engine._runtime_store.formation("E1") is None
        assert engine._mutable_receipt("force-request") is None
        assert resolve_object(
            engine.repo, "refs/devlegate/recovery/force-retry/T-1/E1",
        ) is None
        assert git(workspace.path, "rev-parse", "HEAD").stdout.strip() == head
        assert (workspace.path / "progress.txt").read_text() == "preserved\n"
        assert not engine._state_write_uncertain
        assert (engine._state["manual_retry_required"]["request_id"]
                == "force-at-checkpoint")
        return
    assert not owner_errors
    assert isinstance(responses[0], runtime.AdmissionOutcomeUnknown)
    restarted = ServiceEngine(engine.env_file)
    assert restarted._mutable_receipt("force-request")["accepted"] is True
    assert restarted.submit_retry(
        "T-1", force=True, request_id="force-request", expected=expected,
    ) == {"accepted": True, "ticket_id": "T-1"}


def test_force_retry_dogfood_preserves_progress_and_uses_current_ticket(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = ServiceEngine(config)
    workspace, control = persist_agent_running(
        engine, state, execution_id="E1", record_start=True,
    )
    engine._save_state(
        "agent_running",
        execution_stage="worker-running",
        worker_identity=engine._state["worker_identity"],
    )
    old_control = git(control, "rev-parse", "HEAD").stdout.strip()
    assert git(control, "rev-parse", "HEAD").stdout.strip() == old_control
    (workspace.path / "worker-progress.txt").write_text("preserve me\n")

    publisher = control_publisher(tmp_path)
    (publisher / "kanban" / "todo" / "T-1.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Changed ticket"\n'
        "---\nchanged current work\n"
    )
    git(publisher, "add", "kanban/todo/T-1.md")
    git(publisher, "commit", "-m", "change current ticket")
    git(publisher, "push", "origin", "HEAD:devlegate/control")
    git(control, "reset", "--hard", old_control)
    assert git(control, "rev-parse", "HEAD").stdout.strip() == old_control

    command = _force_command()
    with engine._lock():
        engine._validate_operator_admission(command)
        engine._record_operator_admission(command)

    transition = engine._state["force_retry_provenance"]
    current_control = transition["current_control_head"]
    assert transition["old_execution_id"] == "E1"
    assert transition["admitted_control_head"] == old_control
    assert current_control != old_control
    assert transition["evidence_ref"].startswith(
        "refs/devlegate/recovery/force-retry/T-1/E1"
    )
    checkpoint = transition["checkpoint"]
    assert git(workspace.path, "rev-parse", "HEAD").stdout.strip() == checkpoint
    assert (workspace.path / "worker-progress.txt").read_text() == "preserve me\n"
    assert engine.submit_retry("T-1", force=True, request_id="force-request") == {
        "accepted": True,
        "ticket_id": "T-1",
    }

    prompts = []
    execution_starts = []
    execution_ids = []

    def worker(current_workspace, prompt, **kwargs):
        prompts.append((current_workspace, prompt))
        execution_starts.append(engine._state.get("execution_start_head"))
        execution_ids.append(engine._state.get("execution_id"))
        revisions = kwargs["revisions"]
        assert revisions.namespace.resolve("HEAD").identity == checkpoint
        assert revisions.namespace.resolve("BASE").identity == workspace.base_head
        changes = revisions.explorer.changes("BASE", "HEAD")
        assert changes["complete"] and {
            record["path"] for record in changes["records"]
        } == {"worker-progress.txt"}
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    assert len(prompts) == 1
    assert prompts[0][0].path == workspace.path
    assert "## Work Directive\nRESUME:" in prompts[0][1]
    assert "changed current work" in prompts[0][1]
    assert execution_ids and execution_ids[0] != "E1"
    assert engine._state["failed_executions"]["T-1"]["execution_id"] != "E1"
    assert execution_starts == [checkpoint]

    evidence = git(
        engine.repo,
        "show",
        "refs/devlegate/recovery/force-retry/T-1/E1:worker-progress.txt",
    ).stdout
    assert evidence == "preserve me\n"


@pytest.mark.parametrize("observation", ["matching-live", "indeterminate"])
def test_force_retry_rejects_non_absent_worker_without_mutation(
    tmp_path, monkeypatch, observation
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = ServiceEngine(config)
    persist_agent_running(engine, state, execution_id="E1", record_start=True)
    engine._save_state(
        "agent_running",
        execution_stage="worker-running",
        worker_identity=engine._state["worker_identity"],
    )
    before = state_payload(state)
    monkeypatch.setattr(engine._workers, "observe", lambda _identity: observation)

    with pytest.raises(DevlegateError, match=observation):
        engine._validate_force_retry_admission("T-1")
    assert state_payload(state) == before


@pytest.mark.parametrize("corruption", ["missing", "execution-id"])
def test_force_retry_admission_refuses_unproven_generation_before_effects(
    tmp_path, monkeypatch, corruption
):
    engine, workspace, control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    if corruption == "missing":
        engine._state["execution_resource_generation"] = None
        expected = "committed resource authorization"
    else:
        engine._state["execution_resource_generation"] = "f" * 64
        expected = "resource generation execution mismatch"
    before = state_payload(engine.state_dir)
    refs_before = git(workspace.path, "for-each-ref", "refs/devlegate").stdout
    control_before = git(control, "rev-parse", "HEAD").stdout
    command = _force_command("unproven-generation")

    monkeypatch.setattr(
        engine,
        "_observe_product_generation",
        lambda *_args, **_kwargs: pytest.fail("product observed"),
    )
    monkeypatch.setattr(engine, "_sync_control", lambda: pytest.fail("control synced"))
    monkeypatch.setattr(
        runtime,
        "fetch_ref",
        lambda *_args, **_kwargs: pytest.fail("fetch reached"),
    )

    with pytest.raises(DevlegateError, match=expected):
        engine._admit_operator_command(command)

    assert engine._mutable_receipt(command.request_id) is None
    assert state_payload(engine.state_dir) == before
    assert git(workspace.path, "for-each-ref", "refs/devlegate").stdout == refs_before
    assert git(control, "rev-parse", "HEAD").stdout == control_before


def _prepare_changed_descendant(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = ServiceEngine(config)
    workspace, control = persist_agent_running(
        engine, state, execution_id="E1", record_start=True,
    )
    engine._save_state(
        "agent_running",
        execution_stage="worker-running",
        worker_identity=engine._state["worker_identity"],
    )
    old_control = git(control, "rev-parse", "HEAD").stdout.strip()
    publisher = control_publisher(tmp_path)
    (publisher / "kanban/todo/T-1.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Changed ticket"\n'
        "---\nchanged current work\n"
    )
    git(publisher, "add", "kanban/todo/T-1.md")
    git(publisher, "commit", "-m", "change current ticket")
    git(publisher, "push", "origin", "HEAD:devlegate/control")
    return engine, workspace, control, old_control


def test_force_retry_rejects_unchanged_descendant_without_mutation(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = ServiceEngine(config)
    persist_agent_running(engine, state, execution_id="E1", record_start=True)
    engine._save_state(
        "agent_running",
        execution_stage="worker-running",
        worker_identity=engine._state["worker_identity"],
    )
    publisher = control_publisher(tmp_path)
    (publisher / "kanban/todo/T-1.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Ticket"\n---\nwork\n'
    )
    git(publisher, "add", "kanban/todo/T-1.md")
    git(publisher, "commit", "-m", "advance control only")
    git(publisher, "push", "origin", "HEAD:devlegate/control")
    before = state_payload(state)
    with pytest.raises(DevlegateError, match="unchanged"):
        engine._validate_force_retry_admission("T-1")
    assert state_payload(state) == before


def test_force_retry_holds_unstamped_empty_linux_boundary_until_actual_retirement(
    tmp_path, monkeypatch,
):
    import subprocess
    import sys
    import uuid

    from devlegate.execution_containment import (
        LinuxCgroupContainmentProvider,
        probe_containment,
    )
    from devlegate.worker_supervisor import _capture_worker_identity

    if not probe_containment().usable:
        pytest.skip("real delegated cgroup unavailable")
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = ServiceEngine(config)
    provider = LinuxCgroupContainmentProvider()
    engine._workers.containment_provider = provider
    workspace, control = persist_agent_running(
        engine, state, execution_id="E1", record_start=True, launch_worker=False,
    )
    binding = engine._execution_generation_binding()
    launch_id = uuid.uuid4().hex
    from native_worker_support import admit_bound_worker

    admit_bound_worker(
        binding, workspace.head, launch_id, provider.launch_evidence(launch_id),
    )
    boundary = provider.create(launch_id)
    process = boundary.spawn(
        [sys.executable, "-c", "import pathlib,sys; sys.stdin.read(); "
         "pathlib.Path('exact-wip').write_text('preserve actual worker WIP\\n')"],
        cwd=workspace.path, stdin=subprocess.PIPE, start_new_session=True,
    )
    try:
        identity = _capture_worker_identity(process, "E1", boundary.identity)
        engine._record_worker_identity(identity)
        process.communicate(input=b"finish", timeout=5)
        assert process.returncode == 0
        assert provider.observe(boundary.identity) == "empty"
        assert not binding.worker_attempt().settled
        publisher = control_publisher(tmp_path)
        (publisher / "kanban/todo/T-1.md").write_text(
            '---\n"type": "devlegate.ticket"\n"title": "Changed ticket"\n'
            "---\nchanged current work\n",
        )
        git(publisher, "add", ".")
        git(publisher, "commit", "-m", "change current ticket")
        git(publisher, "push", "origin", "HEAD:devlegate/control")
        command = _force_command("empty-boundary")
        with engine._lock():
            with pytest.raises(DevlegateError, match="indeterminate"):
                engine._validate_operator_admission(command)
            assert provider.observe(boundary.identity) == "empty"
            assert not binding.worker_attempt().settled
            # The original allocation handle can independently retire its exact
            # boundary. A restarted owner with only a path cannot do so.
            boundary.destroy()
            engine._validate_operator_admission(command)
            assert provider.observe(boundary.identity) == "absent"
            engine._record_operator_admission(command)
        checkpoint = engine._state["force_retry_provenance"]["checkpoint"]
        assert git(working, "show", f"{checkpoint}:exact-wip").stdout == (
            "preserve actual worker WIP\n"
        )
        assert binding.worker_attempt().settled
        assert binding.worker_attempt().returncode is None
        assert git(control, "status", "--porcelain").stdout == ""
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        boundary.destroy()


def test_force_retry_rejects_product_movement_without_mutation(tmp_path, monkeypatch):
    engine, _workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    before = dict(engine._state)
    monkeypatch.setattr(
        engine,
        "_observe_product_generation",
        lambda _head: {"stable": False},
    )
    with pytest.raises(DevlegateError, match="product generation changed"):
        engine._validate_force_retry_admission("T-1")
    assert engine._state == before


def test_force_retry_rejects_divergent_control_without_mutation(tmp_path, monkeypatch):
    engine, _workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    before = dict(engine._state)
    monkeypatch.setattr(
        engine,
        "_sync_control",
        lambda: ("f" * 40, "f" * 40),
    )
    with pytest.raises(DevlegateError, match="diverged"):
        engine._validate_force_retry_admission("T-1")
    assert engine._state == before


def test_force_retry_rejects_execution_from_before_reopening(tmp_path, monkeypatch):
    engine, workspace, control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    publisher = tmp_path / "curator"
    git(
        tmp_path, "clone", "-b", engine.control_branch, tmp_path / "remote.git",
        publisher,
    )
    git(publisher, "config", "user.name", "Curator")
    git(publisher, "config", "user.email", "curator@example.com")
    todo = "kanban/todo/T-1.md"
    done = "kanban/done/T-1.md"
    git(publisher, "mv", todo, done)
    git(publisher, "commit", "-m", "record completed disposition")
    git(publisher, "mv", done, todo)
    git(publisher, "commit", "-m", "reopen the same ticket")
    git(publisher, "push", "origin", "HEAD:devlegate/control")
    before = state_payload(engine.state_dir)
    refs = ("for-each-ref", f"refs/heads/{workspace.branch}", "refs/devlegate")
    refs_before = git(workspace.path, *refs).stdout

    with engine._lock(), pytest.raises(DevlegateError, match="predates the reopening"):
        engine._validate_force_retry_admission("T-1")

    assert git(control, "rev-parse", "HEAD").stdout == git(
        publisher, "rev-parse", "HEAD"
    ).stdout
    assert state_payload(engine.state_dir) == before
    assert git(workspace.path, *refs).stdout == refs_before


@pytest.mark.parametrize("field", ["execution_branch", "execution_path"])
def test_force_retry_rejects_unsafe_workspace_without_mutation(
    tmp_path, monkeypatch, field
):
    engine, _workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    engine._state[field] = "/wrong" if field == "execution_path" else "wrong"
    before = dict(engine._state)
    with pytest.raises(DevlegateError, match="workspace topology"):
        engine._validate_force_retry_admission("T-1")
    assert engine._state == before


def test_force_retry_rejects_submodule_integrity_failure_without_mutation(
    tmp_path, monkeypatch
):
    engine, _workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    before = dict(engine._state)

    def fail_submodules(_manager, _workspace):
        raise ExecutionWorkspaceError("submodule integrity is ambiguous")

    monkeypatch.setattr(
        "devlegate.runtime.ExecutionWorkspaceManager.verify_submodules",
        fail_submodules,
    )
    with pytest.raises(DevlegateError, match="submodule integrity"):
        engine._validate_force_retry_admission("T-1")
    assert engine._state == before


def test_force_retry_save_failure_leaves_old_execution_retryable(tmp_path, monkeypatch):
    engine, workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    original_save = engine._save_state

    def fail_save(*args, **kwargs):
        raise DevlegateError("injected state save failure")

    monkeypatch.setattr(engine, "_save_state", fail_save)
    with pytest.raises(DevlegateError, match="state save failure"):
        engine._record_operator_admission(_force_command())
    assert engine._state["phase"] == "agent_running"
    assert engine._state["execution_id"] == "E1"
    assert git(workspace.path, "rev-parse", "HEAD").returncode == 0
    monkeypatch.setattr(engine, "_save_state", original_save)
    assert engine._state["execution_id"] == "E1"


def test_force_retry_reissues_after_precommit_save_failure(tmp_path, monkeypatch):
    engine, _workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    command = _force_command("retry-again")
    engine._validate_operator_admission(command)
    original_save = engine._save_state
    calls = 0

    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise DevlegateError("injected state save failure")
        return original_save(*args, **kwargs)

    monkeypatch.setattr(engine, "_save_state", fail_once)
    with pytest.raises(DevlegateError, match="state save failure"):
        engine._record_operator_admission(command)
    assert engine._state["execution_id"] == "E1"
    engine._record_operator_admission(command)
    assert engine._state["phase"] == "idle"
    assert engine._state["force_retry_authorization"]["request_id"] == "retry-again"


def test_force_retry_replays_after_restart_and_creates_one_fresh_execution(
    tmp_path, monkeypatch
):
    engine, workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    engine._validate_operator_admission(_force_command())
    engine._record_operator_admission(_force_command())
    restarted = ServiceEngine(engine.env_file)
    prompts = []

    def worker(current_workspace, prompt, **_kwargs):
        prompts.append((current_workspace, prompt))
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(restarted._workers, "run", worker)
    assert run_test_iteration(restarted) == 1
    assert prompts[0][0].path == workspace.path
    assert "## Work Directive\nRESUME:" in prompts[0][1]
    assert restarted._state["execution_id"] != "E1"
    assert restarted._state["execution_id"]
    assert restarted._state["force_retry_authorization"] is None


def test_force_retry_duplicate_request_returns_same_receipt_without_second_checkpoint(
    tmp_path, monkeypatch
):
    engine, _workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    command = _force_command()
    engine._validate_operator_admission(command)
    engine._record_operator_admission(command)
    first = engine.submit_retry("T-1", force=True, request_id=command.request_id)
    state_after = state_payload(engine.state_dir)
    second = engine.submit_retry("T-1", force=True, request_id=command.request_id)
    assert first == second == {"accepted": True, "ticket_id": "T-1"}
    assert state_payload(engine.state_dir) == state_after


def test_force_retry_authorization_is_consumed_once_after_restart(
    tmp_path, monkeypatch
):
    engine, workspace, _control, _old_control = _prepare_changed_descendant(
        tmp_path, monkeypatch
    )
    command = _force_command("restart-once")
    engine._validate_operator_admission(command)
    engine._record_operator_admission(command)
    restarted = ServiceEngine(engine.env_file)
    seen = []

    def worker(current_workspace, _prompt, **kwargs):
        seen.append((kwargs["execution_id"], current_workspace.path))
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(restarted._workers, "run", worker)
    assert run_test_iteration(restarted) == 1
    first_execution = seen[0][0]
    assert first_execution != "E1"
    assert seen[0][1] == workspace.path
    assert restarted._state["force_retry_authorization"] is None

    again = ServiceEngine(restarted.env_file)
    monkeypatch.setattr(
        again._workers,
        "run",
        lambda *_args, **_kwargs: pytest.fail("forced authorization replayed"),
    )
    assert again._state["execution_id"] == first_execution
    assert again._state["phase"] == "idle"
