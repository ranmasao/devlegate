# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Admission and effect receipts under the real serialized service owner."""

import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest
from _control_support import (
    Devlegate,
    control_fixture,
    git,
    invoke,
)
from runtime_helpers import run_test_iteration

from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime import DevlegateError
from devlegate.runtime_store import RuntimeStoreError
from devlegate.worker_egress import WorkerClaim, WorkerRunResult
from devlegate.worker_supervisor import _capture_worker_identity


class InjectedCrash(BaseException):
    pass


def test_real_fast_exit_before_identity_capture_keeps_started_attempt(
    tmp_path, monkeypatch,
):
    import sys

    from devlegate.worker_attempt import WorkerAttemptState

    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    script = tmp_path / "fast-worker"
    launches = tmp_path / "launches"
    claim = {
        "type": "tool_use", "part": {
            "type": "tool", "tool": "devlegate_report", "state": {
                "status": "completed", "input": {
                    "outcome": "completed", "summary": "fast return",
                    "remaining": [], "questions": [],
                },
            },
        },
    }
    script.write_text(
        f"#!{sys.executable}\n"
        "import pathlib,sys\n"
        "assert sys.stdin.read()\n"
        f"with pathlib.Path({str(launches)!r}).open('a') as log:\n"
        "    log.write('launch\\n')\n"
        f"print({json.dumps(claim)!r})\n",
    )
    script.chmod(0o700)
    owner = Devlegate(config)
    owner._workers.opencode_bin = str(script)

    def capture_after_exit(process, execution_id, containment_id):
        # Delay only the observation, not its result: reap the real child before
        # the ordinary /proc capture. SQL absence is never retirement evidence.
        assert process.wait(timeout=5) == 0
        return _capture_worker_identity(process, execution_id, containment_id)

    monkeypatch.setattr(
        "devlegate.worker_supervisor._capture_worker_identity", capture_after_exit,
    )
    assert run_test_iteration(owner) == 0
    binding = owner._execution_generation_binding()
    worker = binding.worker_attempt()
    assert worker.state == WorkerAttemptState.FAST_EXIT
    assert worker.identity is None and worker.returncode == 0
    assert worker.attempt == 1 and launches.read_text() == "launch\n"
    assert owner._workers.containment_provider.observe(
        worker.containment_id,
    ) == "absent"
    assert not binding.directory.exists()
    formation = owner._runtime_store.formation(worker.execution_id)
    assert formation.start == worker.start
    assert formation.stage == "completed"
    restored = Devlegate(config)
    assert restored._execution_generation_binding().worker_attempt() == worker


@pytest.mark.parametrize("cut", ["before-native", "after-native"])
def test_real_owner_loss_around_identity_ack_holds_exact_live_attempt(
    engine, monkeypatch, cut,
):
    import subprocess
    import sys

    from devlegate.worker_attempt import WorkerAttemptState

    owner, config = engine
    provider = owner._workers.containment_provider
    running, launches = [], []
    save = owner._save_state
    identify = ResourceBinding.identify_worker

    def save_cut(phase, **fields):
        if cut == "after-native" and fields.get("execution_stage") == "worker-running":
            raise InjectedCrash()
        return save(phase, **fields)

    def identify_cut(binding, identity):
        if cut == "before-native":
            raise InjectedCrash()
        return identify(binding, identity)

    def lost(workspace, _prompt, **kwargs):
        launches.append(kwargs["launch_id"])
        (workspace.path / "unacknowledged-wip").write_bytes(b"preserved\x00")
        boundary = provider.create(kwargs["launch_id"])
        process = boundary.spawn(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            start_new_session=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        running.append((boundary, process))
        kwargs["identity_handler"](_capture_worker_identity(
            process, kwargs["execution_id"], boundary.identity,
        ))
        pytest.fail("owner acknowledged the injected identity cut")

    monkeypatch.setattr(owner, "_save_state", save_cut)
    monkeypatch.setattr(ResourceBinding, "identify_worker", identify_cut)
    monkeypatch.setattr(owner._workers, "run", lost)
    try:
        with pytest.raises(InjectedCrash):
            run_test_iteration(owner)
        binding = owner._execution_generation_binding()
        worker = binding.worker_attempt()
        assert worker.launch_id == launches[0]
        assert worker.state == (WorkerAttemptState.ADMITTED if cut == "before-native"
                                else WorkerAttemptState.IDENTIFIED)
        restored = Devlegate(config)
        monkeypatch.setattr(
            restored._workers, "run", lambda *_a, **_k: pytest.fail("duplicate launch"),
        )
        with pytest.raises((DevlegateError, ExecutionWorkspaceError)):
            run_test_iteration(restored)
        assert len(launches) == 1
        assert binding.worker_attempt() == worker
        assert provider.observe(worker.containment_id) == "matching-live"
        assert running[0][1].poll() is None
        assert (binding.manager.path / "unacknowledged-wip").read_bytes() == (
            b"preserved\x00"
        )
        with owner._runtime_store._connect(read_only=True) as connection:
            assert connection.execute(
                "SELECT count(*) FROM worker_attempt",
            ).fetchone() == (1,)
            payload = json.loads(connection.execute(
                "SELECT payload FROM runtime_state",
            ).fetchone()[0])
            assert payload.get("worker_identity") is None
    finally:
        for boundary, process in running:
            boundary.force_terminate()
            process.wait(timeout=5)
            assert boundary.wait_empty(5)
            boundary.destroy()


@pytest.mark.parametrize("boundary", ["ref-only", "materialized"])
def test_logical_preparation_recovers_admitted_native_effects(
    engine, monkeypatch, boundary,
):
    owner, config = engine
    original = owner._git_runtime
    interrupted = False
    subject = None

    def git_effect(repo, *args, **kwargs):
        nonlocal interrupted, subject
        selected = (
            boundary == "ref-only" and args[:1] == ("update-ref",)
            and any(arg.startswith("refs/heads/devlegate/work/T-1/") for arg in args)
        ) or (
            boundary == "materialized" and args[:2] == ("worktree", "add")
            and any(arg.startswith(str(owner.execution_worktree_root / "work/T-1/"))
                    for arg in args)
        )
        if selected and not interrupted:
            # The actual owner committed immutable authorization and admission
            # before this external effect, not a fixture-manufactured row.
            subject = owner._runtime_store.resource_for_execution(
                owner._state["execution_id"],
            )
            assert subject.admission == owner._execution_admission()
            assert owner._runtime_store.custody(subject.authorization.generation) == (
                "preparing", None,
            )
        result = original(repo, *args, **kwargs)
        if selected and not interrupted:
            interrupted = True
            assert result.returncode == 0
            raise InjectedCrash()
        return result

    monkeypatch.setattr(owner, "_git_runtime", git_effect)
    with pytest.raises(InjectedCrash):
        run_test_iteration(owner)
    assert interrupted and subject is not None
    path = Path(subject.authorization.worktree_path)
    ref = subject.authorization.local_ref
    assert git(owner.repo, "rev-parse", ref).stdout.strip() == (
        subject.authorization.effective_base
    )
    if boundary == "materialized":
        assert git(path, "rev-parse", "HEAD").stdout.strip() == (
            subject.authorization.effective_base
        )
    else:
        assert not path.exists()

    restarted = Devlegate(config)
    launches = []

    def worker(_workspace, _prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "resumed", (), ()), None,
        )

    monkeypatch.setattr(restarted._workers, "run", worker)
    assert run_test_iteration(restarted) == 0
    assert launches == [subject.authorization.execution_id]
    assert restarted._execution_admission() == subject.admission


def test_logical_custody_survives_same_address_coherent_copy(
    engine, monkeypatch, tmp_path,
):
    owner, config = engine
    assert run_test_iteration(owner) == 0
    binding = owner._execution_generation_binding()
    binding.require_worker_retirement()
    path = binding.manager.path
    tracked = path / "implementation.txt"
    tracked.write_text("staged WIP\n")
    git(path, "add", "implementation.txt")
    tracked.write_text("unstaged WIP\n")
    (path / "untracked").write_bytes(b"untracked WIP\x00\n")
    (path / ".gitignore").write_text("ignored\n")
    (path / "ignored").write_bytes(b"ignored WIP\x00\n")
    index = git(path, "show", ":implementation.txt").stdout
    admission = owner._execution_admission()
    generation = binding.intent["generation"]
    common = Path(binding.intent["common"])
    assert not list(common.glob("worktrees/*/devlegate-generation.json"))
    assert not list(binding.directory.glob("witness-*"))
    assert not (binding.directory / "reservation.json").exists()
    assert not (binding.directory / "receipt.json").exists()
    old_identity = (common.stat().st_dev, common.stat().st_ino)
    state = owner._runtime_store.observe()

    # No owner lock/worker is held outside run_test_iteration. Copy the complete
    # fixture (repo, remote, Git registrations, state and WIP) at stopped paths.
    # copytree deliberately does not retain hardlink relationships. Move cwd out
    # first: a process's open cwd would otherwise still name the old repository.
    monkeypatch.chdir(tmp_path.parent)
    saved = tmp_path.with_name(tmp_path.name + "-stopped-copy")
    tmp_path.rename(saved)
    try:
        shutil.copytree(saved, tmp_path, symlinks=True)
        assert (common.stat().st_dev, common.stat().st_ino) != old_identity
        # Neither restored marker files nor reflog continuity may be required.
        log = common / "logs" / binding.intent["ref"]
        log.unlink(missing_ok=True)
        assert tracked.read_text() == "unstaged WIP\n"
        assert git(path, "show", ":implementation.txt").stdout == index
        assert (path / "untracked").read_bytes() == b"untracked WIP\x00\n"
        assert (path / "ignored").read_bytes() == b"ignored WIP\x00\n"
        restarted = Devlegate(config)
        assert restarted._runtime_store.observe() == state
        restored = restarted._execution_generation_binding()
        assert restored.intent["generation"] == generation
        assert restarted._execution_admission() == admission
        restored.require_worker_retirement()
        workspace = restored.require_local(clean=False, read_only=True)
        assert workspace.path == path and workspace.dirty
        assert git(path, "show", ":implementation.txt").stdout == index
        assert tracked.read_text() == "unstaged WIP\n"
        assert (path / "untracked").read_bytes() == b"untracked WIP\x00\n"
        assert (path / "ignored").read_bytes() == b"ignored WIP\x00\n"
        assert restarted._runtime_store.observe() == state
    finally:
        # A refusal is required to preserve WIP too, before G2 can recover it.
        assert tracked.read_text() == "unstaged WIP\n"
        assert git(path, "show", ":implementation.txt").stdout == index
        assert (path / "untracked").read_bytes() == b"untracked WIP\x00\n"
        assert (path / "ignored").read_bytes() == b"ignored WIP\x00\n"
        shutil.rmtree(saved)


def test_owner_workspace_and_git_common_directory_on_independent_storage(
    tmp_path, monkeypatch,
):
    storage = Path("/dev/shm")
    if not storage.is_dir() or storage.stat().st_dev == tmp_path.stat().st_dev:
        pytest.skip("no distinct /dev/shm filesystem for independent-storage proof")
    try:
        temporary = tempfile.TemporaryDirectory(
            prefix="devlegate-custody-", dir=storage,
        )
    except OSError as error:
        pytest.skip(f"independent temporary storage unavailable: {error}")
    with temporary as directory:
        repo, config, state = control_fixture(tmp_path)
        config.write_text(config.read_text().replace(
            f"STATE_DIR={state}", f"STATE_DIR={directory}",
        ))
        result = invoke(repo, "control", "init", config=config)
        assert result.returncode == 0, result.stderr
        monkeypatch.chdir(repo)
        owner = Devlegate(config)

        def worker(workspace, _prompt, **_kwargs):
            (workspace.path / "implementation.txt").write_text("implementation\n")
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "implemented", (), ()), None,
            )

        monkeypatch.setattr(owner._workers, "run", worker)
        assert run_test_iteration(owner) == 0
        binding = owner._execution_generation_binding()
        path = binding.manager.path
        assert path.stat().st_dev != Path(binding.intent["common"]).stat().st_dev
        (path / "implementation.txt").write_text("staged WIP\n")
        git(path, "add", "implementation.txt")
        (path / "implementation.txt").write_text("unstaged WIP\n")
        (path / "untracked").write_text("untracked WIP\n")
        (path / ".gitignore").write_text("ignored\n")
        (path / "ignored").write_text("ignored WIP\n")
        restarted = Devlegate(config)
        restored = restarted._execution_generation_binding()
        restored.require_worker_retirement()
        assert restored.require_local(clean=False, read_only=True).dirty
        assert git(path, "show", ":implementation.txt").stdout == "staged WIP\n"
        assert (path / "implementation.txt").read_text() == "unstaged WIP\n"
        assert (path / "untracked").read_text() == "untracked WIP\n"
        assert (path / "ignored").read_text() == "ignored WIP\n"
        assert not list(binding.directory.glob("witness-*"))


@pytest.fixture
def engine(tmp_path, monkeypatch):
    repo, config, _state = control_fixture(tmp_path)
    result = invoke(repo, "control", "init", config=config)
    assert result.returncode == 0, result.stderr
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("implementation\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    return owner, config


def test_retired_admission_payload_is_refused_without_conversion(engine):
    owner, config = engine
    before = owner._runtime_store.observe()
    with pytest.raises(DevlegateError, match="retired runtime assignment fields"):
        owner._save_state("idle", selected_ticket_body="legacy assignment")
    assert owner._runtime_store.observe() == before
    incompatible = {**before[0], "execution_control_head": "legacy admission"}
    owner._runtime_store.replace(incompatible)
    with pytest.raises(DevlegateError, match="retired runtime assignment fields"):
        Devlegate(config)
    assert owner._runtime_store.load() == incompatible


def test_owner_admission_proof_and_restart_are_read_only(engine, monkeypatch):
    owner, config = engine
    observed = []
    original = ResourceBinding.prepare

    def prepare(binding, **kwargs):
        generation = binding.intent["generation"]
        assert owner._state["execution_resource_generation"] == generation
        subject = owner._runtime_store.resource_for_generation(generation)
        assert subject.admission == owner._execution_admission()
        assert not binding.directory.joinpath("intent.json").exists()
        observation = owner._runtime_store.observe_operation()
        admission = observation.admission
        assert admission.execution_id == binding.intent["execution_id"]
        assert admission.cycle_id == admission.execution_id
        assert admission.predecessor_id is None
        assert admission.ticket_id == binding.manager.ticket_id
        assert admission.admitted_control == binding.intent["control"]
        assert admission.admitted_spec_blob == binding.intent["ticket_blob"]
        assert admission.admitted_base == binding.intent["base"]
        assert observation.cycle_closed is False
        assert not {
            "selected_ticket_id", "selected_ticket_body", "selected_ticket_title",
            "selected_ticket_dependencies", "execution_ticket_id",
            "execution_control_head", "execution_admitted_base_head",
        } & observation.state.keys()
        assert not binding.manager.path.exists()
        assert not binding.manager._branch_exists()
        observed.append(binding.intent["generation"])
        return original(binding, **kwargs)

    monkeypatch.setattr(ResourceBinding, "prepare", prepare)
    assert run_test_iteration(owner) == 0
    assert len(observed) == 1
    before = owner._runtime_store.observe()
    proof = owner.execution_resource_proof()
    assert proof.local_state == "proved"
    assert proof.state == "proved"
    assert owner._runtime_store.observe() == before
    restarted = Devlegate(config)
    assert restarted.execution_resource_proof() == proof
    assert owner._runtime_store.observe() == before


def test_original_assignment_survives_placement_loss_and_amendment(engine, monkeypatch):
    owner, config = engine
    original = owner._prepare_execution_workspace
    monkeypatch.setattr(
        owner, "_prepare_execution_workspace",
        lambda _binding: (_ for _ in ()).throw(InjectedCrash()),
    )
    with pytest.raises(InjectedCrash):
        run_test_iteration(owner)
    admission = owner._execution_admission()
    assignment = owner._admitted_ticket()
    control = owner.control_worktree
    git(control, "mv", "kanban/todo/T-1.md", "kanban/backlog/T-1.md")
    git(control, "commit", "-m", "defer pending assignment")
    git(control, "push", "origin", owner.control_branch)
    restarted = Devlegate(config)
    with restarted._lock():
        restarted._sync_control()
    assert restarted._admitted_ticket() == assignment
    assert restarted.status_view().plan.action == "blocked"
    git(control, "mv", "kanban/backlog/T-1.md", "kanban/todo/T-1.md")
    path = control / "kanban/todo/T-1.md"
    path.write_text(path.read_text().replace("work\n", "amended assignment\n"))
    git(control, "commit", "-am", "amend pending assignment")
    git(control, "push", "origin", owner.control_branch)
    with restarted._lock():
        restarted._sync_control()
    assert restarted._admitted_ticket() == assignment
    plan = restarted.status_view().plan
    assert plan.action == "blocked" and "eligibility" in plan.reason
    assert restarted._execution_admission() == admission
    monkeypatch.setattr(owner, "_prepare_execution_workspace", original)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("amended launch"),
    )
    with pytest.raises(DevlegateError, match="changed execution ticket eligibility"):
        run_test_iteration(restarted)
    assert not restarted.execution_worktree_root.joinpath("work", "T-1").exists()


@pytest.mark.parametrize("committed", [False, True])
def test_owner_admission_commit_failure_never_launches_or_splits(
    engine, monkeypatch, committed,
):
    owner, config = engine
    commit = owner._runtime_store._commit
    attempts = []

    def fail(connection):
        rows = connection.execute("SELECT execution_id FROM execution").fetchall()
        if rows:
            attempts.extend(row[0] for row in rows)
            if committed:
                commit(connection)
            raise sqlite3.OperationalError("injected admission commit failure")
        commit(connection)

    monkeypatch.setattr(owner._runtime_store, "_commit", fail)
    monkeypatch.setattr(
        owner._workers, "run", lambda *_a, **_k: pytest.fail("failed admission launch"),
    )
    with pytest.raises(DevlegateError, match="injected admission commit failure"):
        run_test_iteration(owner)
    identity, = attempts
    assert owner._state_write_uncertain
    if committed:
        assert owner._runtime_store.execution(identity).cycle_id == identity
        assert owner._runtime_store.load()["execution_id"] == identity
        subject = owner._runtime_store.resource_for_execution(identity)
        assert subject.admission == owner._runtime_store.execution(identity)
        assert subject.authorization.generation == owner._runtime_store.load()[
            "execution_resource_generation"
        ]
    else:
        with pytest.raises(RuntimeStoreError, match="missing execution admission"):
            owner._runtime_store.execution(identity)
        assert owner._runtime_store.open_cycle("T-1") is None
        assert owner._runtime_store.load().get("execution_id") is None
        with pytest.raises(RuntimeStoreError, match="missing resource authorization"):
            owner._runtime_store.resource_for_execution(identity)
    assert not owner.execution_worktree_root.joinpath("work", "T-1").exists()
    assert not (owner.execution_worktree_root / "bindings").exists()
    restarted = Devlegate(config)
    assert restarted._state.get("execution_id") == (identity if committed else None)
    if committed:
        launched = []

        def worker(_workspace, _prompt, *, execution_id, **_kwargs):
            launched.append(execution_id)
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "resumed", (), ()), None,
            )

        monkeypatch.setattr(restarted._workers, "run", worker)
        assert run_test_iteration(restarted) == 0
        assert launched == [identity]


@pytest.mark.parametrize("committed", [False, True])
def test_done_ack_failure_recovers_exact_cycle_and_reopen_is_fresh(
    engine, monkeypatch, committed,
):
    owner, config = engine
    assert run_test_iteration(owner) == 0
    admitted = owner._execution_admission()
    control = owner.control_worktree
    report = json.loads((control / "executions/T-1" / (
        admitted.execution_id + ".json"
    )).read_text())
    review = control / "reviews/T-1" / (admitted.execution_id + ".md")
    review.parent.mkdir(parents=True, exist_ok=True)
    review.write_text(
        "<!-- devlegate-review-v1\nticket: T-1\n"
        f"execution: {admitted.execution_id}\n"
        f"checkpoint: {report['workspace_head']}\n"
        f"control: {admitted.admitted_control}\n"
        "disposition: accept\n-->\nVerified the implementation.\n"
    )
    git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
    git(control, "add", "reviews")
    git(control, "commit", "-m", "accept implementation")
    git(control, "push", "origin", owner.control_branch)
    commit = owner._runtime_store._commit

    def fail(connection):
        if connection.execute("SELECT 1 FROM cycle WHERE closed = 1").fetchone():
            if committed:
                commit(connection)
            raise sqlite3.OperationalError("injected closure commit failure")
        commit(connection)

    monkeypatch.setattr(owner._runtime_store, "_commit", fail)
    with pytest.raises(DevlegateError, match="injected closure commit failure"):
        run_test_iteration(owner)
    assert (control / "kanban/done/T-1.md").is_file()
    observation = owner._runtime_store.observe_operation()
    assert observation.cycle_closed is committed
    assert (observation.state.get("delivery") is None) is committed
    assert observation.admission == admitted
    restarted = Devlegate(config)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("DONE launch"),
    )
    assert run_test_iteration(restarted) == 0
    observation = restarted._runtime_store.observe_operation()
    assert observation.cycle_closed is True
    assert observation.state.get("delivery") is None
    assert observation.admission == admitted
    before = restarted._runtime_store.observe()
    with pytest.raises(DevlegateError, match="closed implementation cycle"):
        restarted._save_state("agent_pending")
    assert restarted._runtime_store.observe() == before
    git(control, "mv", "kanban/done/T-1.md", "kanban/todo/T-1.md")
    git(control, "commit", "-m", "reopen implementation")
    git(control, "push", "origin", owner.control_branch)
    monkeypatch.setattr(restarted._workers, "run", owner._workers.run)
    assert run_test_iteration(restarted) == 0
    fresh = restarted._execution_admission()
    assert fresh.cycle_id == fresh.execution_id != admitted.cycle_id
    assert fresh.predecessor_id is None
    assert restarted._runtime_store.execution(admitted.execution_id) == admitted


@pytest.mark.parametrize("operation", ["worker", "checkpoint"])
@pytest.mark.parametrize("receipt_written", [False, True])
def test_effect_receipt_crashes_recover_exactly_or_block(
    engine, monkeypatch, operation, receipt_written
):
    owner, config = engine
    original = ResourceBinding.settle_worker
    record = owner._record_formation
    native_commits = []
    original_git = owner._git_runtime

    def worker(workspace, _prompt, **kwargs):
        from native_worker_support import run_native_worker

        (workspace.path / "implementation.txt").write_text("implementation\n")
        run_native_worker(
            owner._execution_generation_binding(), retire=False, admitted=True,
            identify=operation != "worker",
            provider=owner._workers.containment_provider,
            identity_handler=kwargs["identity_handler"],
        )
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", worker)

    def git_effect(repo, *args, **kwargs):
        result = original_git(repo, *args, **kwargs)
        if args[:1] == ("commit",) and repo != owner.control_worktree:
            native_commits.append(result.returncode)
        return result

    def record_formation(formation):
        if operation == "checkpoint" and formation.stage == "completed":
            if receipt_written:
                record(formation)
            raise InjectedCrash()
        record(formation)

    def finish(binding, launch_id, state, returncode=None):
        if operation == "worker":
            if receipt_written:
                original(binding, launch_id, state, returncode)
            raise InjectedCrash()
        original(binding, launch_id, state, returncode)

    monkeypatch.setattr(ResourceBinding, "settle_worker", finish)
    monkeypatch.setattr(owner, "_record_formation", record_formation)
    monkeypatch.setattr(owner, "_git_runtime", git_effect)
    with pytest.raises(InjectedCrash):
        run_test_iteration(owner)
    if operation == "checkpoint":
        assert native_commits == [0]
        formation = owner._runtime_store.formation(owner._state["execution_id"])
        assert formation.stage == ("completed" if receipt_written else "returned")
        assert formation.returncode == 0
    monkeypatch.setattr(ResourceBinding, "settle_worker", original)
    restarted = Devlegate(config)
    original_git = restarted._git_runtime
    monkeypatch.setattr(restarted, "_git_runtime", git_effect)
    launches = []
    original_execution = owner._state["execution_id"]

    def resumed(workspace, _prompt, **kwargs):
        from native_worker_support import run_native_worker

        launches.append(kwargs["execution_id"])
        assert kwargs["execution_id"] != original_execution
        run_native_worker(
            restarted._execution_generation_binding(), retire=False, admitted=True,
            provider=restarted._workers.containment_provider,
            identity_handler=kwargs["identity_handler"],
        )
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "resumed", (), ()), None,
        )

    monkeypatch.setattr(restarted._workers, "run", resumed)
    before_head = git(owner.repo, "rev-parse", "HEAD").stdout
    result = restarted.execution_resource_proof()
    if not receipt_written:
        assert result.state != "proved"
        expected_reason = "formation" if operation == "checkpoint" else operation
        assert expected_reason in result.reason or (
            operation == "worker" and "dirty" in result.reason
        )
        with pytest.raises((DevlegateError, ExecutionWorkspaceError, OSError)):
            run_test_iteration(restarted)
    else:
        # A durable outcome permits lifecycle recovery, never a second launch.
        try:
            run_test_iteration(restarted)
        except (DevlegateError, ExecutionWorkspaceError, OSError):
            # Worker-return recovery may still require an explicit disposition
            # because no completed report was durably recorded at this point.
            assert operation == "worker"
    assert len(launches) == int(receipt_written and operation == "worker")
    assert native_commits == (
        [0] if receipt_written or operation == "checkpoint" else []
    )
    assert git(owner.repo, "rev-parse", "HEAD").stdout == before_head
    if receipt_written and operation != "worker":
        intent = owner._resource_intent()
        payload = json.loads(git(
            owner.repo, "show",
            f"devlegate/control:executions/{intent['ticket_id']}/{intent['execution_id']}.json",
        ).stdout)
        assert payload["resource_generation"] == intent["generation"]
        binding = restarted._execution_generation_binding()
        assert payload["workspace_head"] == binding._expected_head()


@pytest.mark.parametrize("token", [None, "f" * 64])
@pytest.mark.parametrize("stage", ["checkpointing", "post-checkpoint", "lifecycle"])
def test_recovery_refuses_missing_or_altered_report_generation(
    engine, monkeypatch, token, stage,
):
    owner, config = engine
    original = owner._save_state

    def crash(phase, **fields):
        original(phase, **fields)
        if fields.get("execution_stage") == stage:
            raise InjectedCrash()

    monkeypatch.setattr(owner, "_save_state", crash)
    with pytest.raises(InjectedCrash):
        run_test_iteration(owner)
    pending = dict(owner._state["pending_execution_report"])
    if token is None:
        pending.pop("resource_generation")
    else:
        pending["resource_generation"] = token
    with owner._lock():
        original("agent_running", pending_execution_report=pending)
    before = git(owner.repo, "rev-parse", "devlegate/control").stdout
    restarted = Devlegate(config)
    expected = (
        "accepted report workspace differs from admission"
        if stage == "lifecycle"
        else "resource generation.*independent admission"
    )
    with pytest.raises(DevlegateError, match=expected):
        run_test_iteration(restarted)
    assert git(owner.repo, "rev-parse", "devlegate/control").stdout == before


def test_admission_crash_before_first_effect_resumes_same_authorization(
    engine, monkeypatch
):
    owner, config = engine
    monkeypatch.setattr(
        owner, "_prepare_execution_workspace",
        lambda _binding: (_ for _ in ()).throw(InjectedCrash()),
    )
    with pytest.raises(InjectedCrash):
        run_test_iteration(owner)
    intent = owner._resource_intent()
    admitted = owner._execution_admission()
    assert not owner.execution_worktree_root.joinpath("work", "T-1").exists()
    assert not git(owner.repo, "for-each-ref", intent["ref"]).stdout
    restarted = Devlegate(config)
    proof = restarted.execution_resource_proof()
    assert proof.state == "unproven" and "current logical custodian" in proof.reason
    def worker(_workspace, _prompt, **_kwargs):
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(restarted._workers, "run", worker)
    assert run_test_iteration(restarted) == 0
    assert restarted._resource_intent() == intent
    binding = restarted._execution_generation_binding()
    assert not (binding.directory / "intent.json").exists()
    assert restarted._execution_admission() == admitted
    assert restarted._runtime_store.open_cycle("T-1") == admitted
    assert restarted.execution_resource_proof().local_state == "proved"


@pytest.mark.parametrize("identity", [None, "different-execution"])
def test_worker_preparation_refuses_lost_or_changed_bound_identity(
    engine, monkeypatch, identity,
):
    owner, config = engine
    original = owner._save_state
    intents = []

    def lose_binding(phase, **fields):
        original(phase, **fields)
        if fields.get("admission") is None:
            return
        intents.append(owner._resource_intent())
        # Lose the local coordinator binding after its durable save. It must
        # refuse before preparing resources, rather than invent a worker ID.
        owner._state["execution_id"] = identity

    launches = []
    monkeypatch.setattr(owner, "_save_state", lose_binding)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: launches.append(1))
    with pytest.raises(
        DevlegateError, match="durable execution identity|missing execution admission",
    ):
        run_test_iteration(owner)
    assert not launches
    intent, = intents
    assert owner._runtime_store.load()["execution_id"] == intent["execution_id"]
    assert not owner.execution_worktree_root.joinpath("work", "T-1").exists()
    assert not git(owner.repo, "for-each-ref", intent["ref"]).stdout
    monkeypatch.setattr(owner, "_save_state", original)
    restarted = Devlegate(config)

    def worker(_workspace, _prompt, **_kwargs):
        launches.append(restarted._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(restarted._workers, "run", worker)
    assert run_test_iteration(restarted) == 0
    assert launches == [intent["execution_id"]]
    assert restarted._resource_intent() == intent


def test_second_owner_cannot_create_generation_evidence(engine):
    owner, config = engine
    other = Devlegate(config)
    with owner._lock():
        with pytest.raises(DevlegateError):
            run_test_iteration(other)
    assert not (owner.execution_worktree_root / "bindings").exists()


def test_worker_handoff_receipt_precedes_runtime_identity(engine, monkeypatch):
    owner, _config = engine
    original = owner._save_state
    observed = []

    def save(phase, **fields):
        if fields.get("execution_stage") == "worker-running":
            receipt = owner._execution_generation_binding().worker_attempt()
            assert receipt.identity == fields["worker_identity"]
            observed.append(receipt)
        return original(phase, **fields)

    def worker(_workspace, _prompt, *, execution_id, identity_handler, **_kwargs):
        from native_worker_support import run_native_worker

        run_native_worker(
            owner._execution_generation_binding(), retire=False, admitted=True,
            provider=owner._workers.containment_provider,
            identity_handler=identity_handler,
        )
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(owner, "_save_state", save)
    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0
    assert len(observed) == 1


def test_lifecycle_retirement_rejects_generation_identity_mismatch(engine, monkeypatch):
    owner, _config = engine
    original_save = owner._save_state

    def crash_after_post_worker(phase, **fields):
        original_save(phase, **fields)
        if fields.get("execution_stage") == "post-worker":
            raise InjectedCrash()

    def worker(_workspace, _prompt, *, execution_id, identity_handler, **_kwargs):
        from native_worker_support import run_native_worker

        run_native_worker(
            owner._execution_generation_binding(), retire=False, admitted=True,
            provider=owner._workers.containment_provider,
            identity_handler=identity_handler,
        )
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(owner, "_save_state", crash_after_post_worker)
    monkeypatch.setattr(owner._workers, "run", worker)
    with pytest.raises(InjectedCrash):
        run_test_iteration(owner)
    monkeypatch.setattr(owner, "_save_state", original_save)
    binding = owner._execution_generation_binding()
    original_identity = dict(binding.worker_attempt().identity)
    altered = dict(original_identity)
    altered["containment_id"] = "foreign-containment"
    owner._state.update(execution_stage="worker-running", worker_identity=altered)

    with pytest.raises(
        DevlegateError, match="identity differs from the current generation"
    ):
        owner.require_lifecycle_retirement()
    assert binding.worker_attempt().identity == original_identity


def test_admission_preserves_archived_branch_worktree_and_evidence(engine):
    owner, _config = engine
    archived = owner.execution_worktree_root / "work" / "TASK-134"
    archived.parent.mkdir(parents=True)
    branch = "devlegate/work/TASK-134"
    evidence = "refs/devlegate/evidence/archive/TASK-134"
    git(owner.repo, "worktree", "add", "-b", branch, archived)
    (archived / "immutable-report.json").write_text('{"archived": true}\n')
    (archived / "review.txt").write_text("preserved review evidence\n")
    git(archived, "add", ".")
    git(archived, "commit", "-m", "preserved archive fixture")
    head = git(archived, "rev-parse", "HEAD").stdout.strip()
    git(owner.repo, "update-ref", evidence, head)
    git(owner.repo, "push", "origin", f"{head}:{evidence}")

    def snapshot():
        return {
            path.relative_to(archived): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in archived.rglob("*") if path.is_file()
        }

    before = snapshot()
    assert run_test_iteration(owner) == 0
    assert snapshot() == before
    assert git(owner.repo, "rev-parse", branch).stdout.strip() == head
    assert git(owner.repo, "rev-parse", evidence).stdout.strip() == head
    assert git(owner.repo, "ls-remote", "origin", evidence).stdout.split()[0] == head
