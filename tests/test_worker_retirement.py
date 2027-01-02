# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

import errno
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from _daemon_support import git, make_engine, run_test_iteration

from devlegate.execution_containment import (
    ContainmentError,
    DurableDeterministicContainmentProvider,
    LinuxCgroupContainmentProvider,
    probe_containment,
)
from devlegate.execution_result import ExecutionReportStore
from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime import DevlegateError, ServiceEngine
from devlegate.worker_egress import WorkerRunResult
from devlegate.worker_supervisor import _capture_worker_identity


@pytest.mark.parametrize(
    ("mode", "returncode", "fault", "diagnostic"),
    [
        ("none", 0, None, None),
        ("closed", 0, None, None),
        ("inherited", 7, None, None),
        ("inherited", 0, "kill-failed", "injected cgroup.kill failure"),
        ("closed", 0, "populated", "still populated after bounded forced termination"),
        ("closed", 0, "unreadable", "injected cgroup.events failure"),
    ],
)
def test_leader_exit_retires_exact_boundary_before_publication(
    tmp_path, monkeypatch, capsys, mode, returncode, fault, diagnostic,
):
    _, config, _ = make_engine(tmp_path, monkeypatch)
    marker = tmp_path / "leader-exit.jsonl"
    worker = tmp_path / "leader-exit"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, subprocess, sys\n"
        "assert sys.stdin.buffer.read()\n"
        "child = None\n"
        f"if {mode!r} != 'none':\n"
        f"    sink = subprocess.DEVNULL if {mode!r} == 'closed' else None\n"
        "    child = subprocess.Popen([sys.executable, '-c', 'import time; "
        "time.sleep(15)'], start_new_session=True, stdin=subprocess.DEVNULL, "
        "stdout=sink, stderr=sink)\n"
        "pathlib.Path('original-worker-change').write_text('original claim\\n')\n"
        "claim = dict(outcome='completed', summary='original claim', "
        "remaining=[], questions=[])\n"
        "print(json.dumps(dict(type='tool_use', part=dict(type='tool', "
        "tool='devlegate_report', state=dict(status='completed', input=claim)))), "
        "flush=True)\n"
        "print('stderr from the original worker', file=sys.stderr, flush=True)\n"
        f"with open({str(marker)!r}, 'a') as f:\n"
        "    print(json.dumps([os.getpid(), child.pid if child else None]), file=f)\n"
        f"sys.exit({returncode})\n"
    )
    worker.chmod(0o755)
    config.write_text(
        config.read_text().replace("OPENCODE_BIN=true", f"OPENCODE_BIN={worker}")
    )
    engine = ServiceEngine(config)
    provider = DurableDeterministicContainmentProvider(tmp_path / "containment")
    engine._workers.containment_provider = provider
    boundaries = []
    forces = []
    supervised_times = []
    execution_ids = []
    create = provider.create
    run_worker = engine._workers.run

    def supervise(*args, **kwargs):
        execution_ids.append(kwargs["execution_id"])
        started = time.monotonic()
        try:
            return run_worker(*args, **kwargs)
        finally:
            supervised_times.append(time.monotonic() - started)

    def create_boundary(execution_id):
        boundary = create(execution_id)
        force, wait = boundary.force_terminate, boundary.wait_empty
        boundaries.append((execution_id, boundary, force, wait))

        def terminate():
            forces.append(execution_id)
            if fault == "kill-failed":
                raise ContainmentError(diagnostic)
            if fault != "populated":
                force()

        def wait_empty(timeout):
            if fault == "unreadable":
                raise OSError(diagnostic)
            return wait(timeout)

        monkeypatch.setattr(boundary, "force_terminate", terminate)
        monkeypatch.setattr(boundary, "wait_empty", wait_empty)
        return boundary

    monkeypatch.setattr(provider, "create", create_boundary)
    monkeypatch.setattr(engine._workers, "run", supervise)
    sentinel = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        if fault:
            with pytest.raises(DevlegateError, match="retirement is unproven"):
                run_test_iteration(engine)
        else:
            assert run_test_iteration(engine) == bool(returncode)
        [duration] = supervised_times
        assert duration < 6
        [launch] = marker.read_text().splitlines()
        leader, child = json.loads(launch)
        [(launch_id, boundary, _, _)] = boundaries
        [execution_id] = execution_ids
        assert launch_id != execution_id
        expected_forces = (
            [] if mode == "none" or fault == "unreadable" else [launch_id]
        )
        assert forces == expected_forces
        assert sentinel.poll() is None
        output = capsys.readouterr().out
        store = ExecutionReportStore(engine.control_worktree)
        if fault:
            assert diagnostic in output
            if mode == "inherited":
                assert "stdout/stderr did not drain before deadline" in output
            assert f"worker leader exited: execution={execution_id}" in output
            assert "execution finished:" not in output
            assert provider.observe(boundary.identity) == "matching-live"
            assert os.kill(child, 0) is None
            assert engine._state["execution_stage"] == "worker-running"
            assert engine._state["worker_identity"]["pid"] == leader
            assert not store.list("T-1")
            remote = git(engine.repo, "ls-remote", "origin", "refs/heads/*T-1*")
            assert not remote.stdout
            restarted = ServiceEngine(config)
            restarted._workers.containment_provider = provider
            with pytest.raises(
                DevlegateError, match="known worker return held pending retirement",
            ):
                run_test_iteration(restarted)
            assert len(boundaries) == 1
            assert not store.list("T-1")
        else:
            assert provider.observe(boundary.identity) == "absent"
            if child is not None:
                with pytest.raises(ProcessLookupError):
                    os.kill(child, 0)
            [report] = store.list("T-1")
            assert report.execution_id == execution_id
            assert report.result.process_returncode == returncode
            assert report.result.conclusion == ("failed" if returncode else "completed")
            assert report.result.transport_error is None
            assert report.result.claim.summary == "original claim"
            published = git(
                engine.repo, "ls-remote", "origin",
                report.publication_ref,
            ).stdout.split()
            assert published[0] == report.workspace_head
            source = engine._runtime_store.execution_source(execution_id)
            candidate = engine._runtime_store.candidate(source.candidate_execution)
            assert source.checkpoint == report.workspace_head
            assert candidate.confirmed
            assert candidate.ref == report.publication_ref
            assert candidate.checkpoint == report.workspace_head
            assert not git(
                engine.repo, "ls-remote", "origin",
                f"refs/heads/{report.execution_branch}",
                "refs/devlegate/publication/*",
            ).stdout
            assert git(
                engine.repo, "show", f"{report.workspace_head}:original-worker-change",
            ).stdout == "original claim\n"
            if not returncode:
                assert run_test_iteration(engine) == 0
                assert store.list("T-1") == (report,)
                assert len(boundaries) == 1
    finally:
        sentinel.kill()
        sentinel.wait(timeout=2)
        for _, boundary, force, wait in boundaries:
            if provider.observe(boundary.identity) == "matching-live":
                force()
                assert wait(3), "test containment cleanup did not finish"


@pytest.mark.parametrize("commit_cut,provider_kind", [
    (None, "deterministic"), (None, "linux"),
    ("before", "deterministic"), ("after", "deterministic"),
])
def test_known_report_survives_retirement_hold_scheduler_and_owner_reopen(
    tmp_path, monkeypatch, provider_kind, commit_cut,
):
    if provider_kind == "linux" and not probe_containment().usable:
        pytest.skip("real delegated cgroup unavailable")
    _, config, _ = make_engine(tmp_path, monkeypatch)
    launches = tmp_path / "invocations"
    worker = tmp_path / "known-result-worker"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys, time\n"
        "sys.stdin.read()\n"
        # Keep the actual leader available for owner identity acknowledgement.
        "time.sleep(.15)\n"
        f"with open({str(launches)!r}, 'a') as f: f.write('invoked\\n')\n"
        "pathlib.Path('kept-wip').write_text('known implementation\\n')\n"
        "claim = dict(outcome='completed', summary='known result', remaining=[], "
        "questions=[], report='durable semantic evidence')\n"
        "print(json.dumps(dict(type='tool_use', part=dict(type='tool', "
        "tool='devlegate_report', state=dict(status='completed', input=claim)))))\n"
    )
    worker.chmod(0o755)
    config.write_text(config.read_text().replace(
        "OPENCODE_BIN=true", f"OPENCODE_BIN={worker}",
    ))
    held = True
    boundaries = []

    class HeldProvider(LinuxCgroupContainmentProvider if provider_kind == "linux"
                       else DurableDeterministicContainmentProvider):
        def create(self, launch_id):
            boundary = super().create(launch_id)
            destroy = boundary.destroy

            def remove():
                if held:
                    raise OSError(
                        errno.EBUSY, "injected temporary boundary retirement failure",
                    )
                destroy()

            boundary.destroy = remove
            boundaries.append(boundary)
            return boundary

        def retire_empty(self, *args):
            if held:
                raise OSError(
                    errno.EBUSY, "injected temporary boundary retirement failure",
                )
            return super().retire_empty(*args)

    provider = (HeldProvider() if provider_kind == "linux"
                else HeldProvider(tmp_path / "return-boundaries"))
    engine = ServiceEngine(config)
    engine._workers.containment_provider = provider
    commit = engine._runtime_store._commit
    cut_hit = False

    def commit_return(connection):
        nonlocal cut_hit
        row = connection.execute(
            "SELECT returncode FROM worker_attempt ORDER BY rowid DESC LIMIT 1",
        ).fetchone()
        if commit_cut and row == (0,) and not cut_hit:
            cut_hit = True
            if commit_cut == "after":
                commit(connection)
            raise OSError("lost worker return acknowledgement")
        commit(connection)

    monkeypatch.setattr(engine._runtime_store, "_commit", commit_return)
    sentinel = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with pytest.raises(DevlegateError, match=("lost worker return acknowledgement"
                                 if commit_cut else "retirement is unproven")):
            run_test_iteration(engine)
        execution_id = engine._state["execution_id"]
        saved = engine._runtime_store.load()
        attempt = engine._runtime_store.worker_attempt(execution_id)
        assert not attempt.settled
        assert sentinel.poll() is None
        assert launches.read_text().splitlines() == ["invoked"]
        assert not ExecutionReportStore(engine.control_worktree).list("T-1")
        if commit_cut == "before":
            # A rolled back report is genuinely unknown. No result or replay
            # permission is inferred from the dead leader or the current HEAD.
            assert attempt.returncode is None
            assert saved.get("pending_execution_report") is None
            held = False
            return
        assert attempt.returncode == 0
        assert attempt.boundary_inode is not None
        assert saved["pending_execution_report"]["worker_claim"]["report"] == (
            "durable semantic evidence"
        )
        monkeypatch.setattr(engine._runtime_store, "_commit", commit)
        # Repeated scheduling and a real SQLite reopen hold the same exact
        # return, rather than normalizing it into an automatic worker retry.
        for owner in (engine, ServiceEngine(config)):
            owner._workers.containment_provider = provider
            with pytest.raises(
                DevlegateError, match="known worker return held pending retirement",
            ):
                run_test_iteration(owner)
            assert owner._runtime_store.worker_attempt(execution_id) == attempt
            assert launches.read_text().splitlines() == ["invoked"]
        held = False
        resumed = ServiceEngine(config)
        resumed._workers.containment_provider = provider
        if provider_kind == "linux" and commit_cut is None:
            # A contradictory live member is not permission to signal. A known
            # dead leader and saved report do not override the provider's actual
            # recursive membership observation or authorize cleanup of a live tool.
            import select

            other = boundaries[0].spawn(
                [sys.executable, "-c",
                 "import time; print('contained', flush=True); time.sleep(60)"],
                start_new_session=True, stdout=subprocess.PIPE, text=True,
            )
            try:
                # spawn returns before the trampoline joins the cgroup. Exec's
                # ready byte follows that actual attachment, before owner recovery.
                assert select.select([other.stdout], [], [], 5)[0]
                assert other.stdout.readline() == "contained\n"
                assert provider.observe(attempt.containment_id) == "matching-live"
                with pytest.raises(
                    DevlegateError, match="known worker return held pending retirement",
                ):
                    run_test_iteration(resumed)
                assert other.poll() is None
                assert sentinel.poll() is None
                assert launches.read_text().splitlines() == ["invoked"]
            finally:
                other.terminate()
                other.wait(timeout=3)
                other.stdout.close()
        if provider_kind == "deterministic" and commit_cut is None:
            store_type = type(resumed._runtime_store)
            commit_settlement = store_type._commit
            lost = False

            def lose_settlement(store, connection):
                nonlocal lost
                row = connection.execute(
                    "SELECT state FROM worker_attempt WHERE execution_id = ?",
                    (execution_id,),
                ).fetchone()
                commit_settlement(store, connection)
                if row == ("retired",) and not lost:
                    lost = True
                    raise OSError("worker retirement acknowledgement lost")

            with monkeypatch.context() as patch:
                patch.setattr(store_type, "_commit", lose_settlement)
                with pytest.raises(
                    DevlegateError, match="worker retirement acknowledgement lost",
                ):
                    run_test_iteration(resumed)
            assert lost
            assert resumed._runtime_store.worker_attempt(execution_id).settled
            resumed = ServiceEngine(config)
            # A settled fact/read is not permission to reacquire the old root.
            resumed._workers.containment_provider = (
                DurableDeterministicContainmentProvider(tmp_path / "replacement-root")
            )
        assert run_test_iteration(resumed) == 0
        [report] = ExecutionReportStore(resumed.control_worktree).list("T-1")
        assert report.execution_id == execution_id
        assert report.result.conclusion == "completed"
        assert report.result.process_returncode == 0
        assert report.result.claim.report == "durable semantic evidence"
        assert resumed._runtime_store.worker_attempt(execution_id).settled
        assert launches.read_text().splitlines() == ["invoked"]
        assert sentinel.poll() is None
    finally:
        held = False
        for boundary in boundaries:
            boundary.destroy()
        sentinel.kill()
        sentinel.wait(timeout=2)


@pytest.mark.parametrize("changed,settled", [("root", True), ("boot", False)])
def test_handoff_history_survives_owner_restart_without_new_launch_authority(
    tmp_path, monkeypatch, settled, changed,
):
    from _control_support import persist_agent_running
    from native_worker_support import run_native_worker

    _repo, config, state = make_engine(tmp_path, monkeypatch)
    engine = ServiceEngine(config)
    # This fixture captures an actual process and retires its real monitor, but
    # deliberately loses the native retirement acknowledgement.
    persist_agent_running(engine, state, record_start=True)
    binding = engine._execution_generation_binding()
    before = binding.worker_attempt()
    if settled:
        binding.record_worker_retirement()
    fact = binding.worker_attempt()
    reopened = ServiceEngine(config)
    if changed == "root":
        reopened._workers.containment_provider = (
            DurableDeterministicContainmentProvider(tmp_path / "new-delegated-root")
        )
    else:
        capture = reopened._workers.launch_evidence
        monkeypatch.setattr(reopened._workers, "launch_evidence", lambda key: {
            **capture(key), "boot": "different-boot",
        })
    source = ResourceBinding.for_execution(
        reopened.recovery_workspace_manager("T-1"), fact.execution_id,
    )
    if settled:
        reopened._require_handoff_worker_retirement(source)
        assert reopened._runtime_store.worker_attempt(fact.execution_id) == fact
        # A settled historical fact never permits a new launch in that execution.
        with pytest.raises(ExecutionWorkspaceError, match="admission"):
            run_native_worker(source, provider=reopened._workers.containment_provider)
        unrelated = reopened._workers.containment_provider.create(fact.launch_id)
        process = unrelated.spawn([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            with pytest.raises(ExecutionWorkspaceError, match="absence is unproven"):
                reopened._require_handoff_worker_retirement(source)
            assert process.poll() is None
            assert reopened._runtime_store.worker_attempt(fact.execution_id) == fact
        finally:
            unrelated.force_terminate()
            process.wait(timeout=3)
            assert unrelated.wait_empty(3)
            unrelated.destroy()
    else:
        with pytest.raises(ExecutionWorkspaceError, match="absence is unproven"):
            reopened._require_handoff_worker_retirement(source)
        assert reopened._runtime_store.worker_attempt(fact.execution_id) == before


@pytest.mark.parametrize("provider_kind,captured,consumer", [
    ("directory", True, "force-retry"),
    ("directory", True, "reset"),
    ("directory", False, "recovery"),
    ("directory", False, "force-retry"),
    ("linux", True, "recovery"),
])
def test_known_return_replaced_empty_boundary_holds_before_any_effect(
    tmp_path, monkeypatch, request, consumer, captured, provider_kind,
):
    """Real return/SQLite reopen, with kernel and directory-model boundaries."""
    import devlegate.execution_containment as containment
    from devlegate.ticket_reset import admit, advance

    _, config, _ = make_engine(tmp_path, monkeypatch)
    if provider_kind == "linux" and not probe_containment().usable:
        pytest.skip("real delegated cgroup unavailable")
    if provider_kind == "directory":
        root = tmp_path / "delegated"
        root.mkdir()
        monkeypatch.setattr(containment, "_cgroup2_mount", lambda: root)
        monkeypatch.setattr(containment, "_configured_root", lambda _mount: root)
    engine = ServiceEngine(config)
    provider = LinuxCgroupContainmentProvider()
    engine._workers.containment_provider = provider
    paths = []

    def returned(workspace, _prompt, **kwargs):
        if provider_kind == "linux":
            allocation = provider.create(kwargs["launch_id"])
            boundary = allocation.path
            spawn = allocation.spawn
        else:
            boundary = root / f"execution-{kwargs['launch_id']}"
            boundary.mkdir()
            (boundary / "cgroup.events").write_text("populated 0\n")
            spawn = subprocess.Popen
        paths.append(workspace.path)
        (workspace.path / "exact-wip").write_text("preserve known WIP\n")
        # A real child gate makes captured vs uncaptured return deliberate.
        process = spawn(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            stdin=subprocess.PIPE, start_new_session=True,
        )
        try:
            if captured:
                kwargs["identity_handler"](_capture_worker_identity(
                    process, kwargs["execution_id"], f"cgroup:{boundary}",
                ))
            process.communicate(input=b"finish", timeout=3)
            assert process.returncode == 0
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=3)
        metadata = boundary.stat()
        return WorkerRunResult(
            0, None, None, None, worker_group_retired=False,
            return_observed=True, boundary_stamp=(metadata.st_dev, metadata.st_ino),
        )

    monkeypatch.setattr(engine._workers, "run", returned)
    with pytest.raises(DevlegateError, match="retirement is unproven"):
        run_test_iteration(engine)
    execution = engine._state["execution_id"]
    attempt = engine._runtime_store.worker_attempt(execution)
    assert attempt.boundary_inode is not None and not attempt.settled
    boundary = Path(attempt.containment_id.removeprefix("cgroup:"))
    retained = boundary.with_name(f"retained-{attempt.launch_id}")
    if provider_kind == "directory":
        boundary.rename(retained)
        boundary.mkdir()
        (boundary / "cgroup.events").write_text("populated 0\n")
    else:
        destroy = containment.ExecutionContainment.destroy

        def cleanup():
            for path in (retained, boundary):
                if path.exists():
                    destroy(containment.ExecutionContainment(
                        path, recursive_kill=False,
                    ))

        request.addfinalizer(cleanup)
        # cgroup v2 does not support rename. Remove the proved empty original,
        # then allocate a different cgroup at precisely the persisted pathname.
        destroy(containment.ExecutionContainment(boundary, recursive_kill=False))
        boundary.mkdir()
    foreign_stamp = boundary.stat().st_ino
    assert foreign_stamp != attempt.boundary_inode
    owner = ServiceEngine(config)
    owner._workers.containment_provider = provider
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    monkeypatch.setattr(containment.ExecutionContainment, "force_terminate",
                        lambda _b: pytest.fail("signal"))
    monkeypatch.setattr(containment.ExecutionContainment, "destroy",
                        lambda _b: pytest.fail("foreign rmdir"))
    before = owner._runtime_store.load()
    if consumer == "reset":
        with owner._lock():
            admit(owner, "T-1")
            with pytest.raises(ContainmentError, match="boundary identity changed"):
                advance(owner)
        assert owner._state["ticket_reset"]["status"] == "stopping-worker"
    elif consumer == "force-retry":
        with pytest.raises(DevlegateError, match=("known worker return" if captured
                                                 else "ownership is not proven")):
            owner._validate_force_retry_admission("T-1")
        assert owner._runtime_store.load() == before
    else:
        with pytest.raises(DevlegateError, match="boundary identity changed"):
            run_test_iteration(owner)
    assert owner._runtime_store.worker_attempt(execution) == attempt
    assert owner._state["pending_execution_report"] == (
        before["pending_execution_report"]
    )
    assert boundary.stat().st_ino == foreign_stamp
    if provider_kind == "directory":
        assert "populated 0\n" in (retained / "cgroup.events").read_text()
    assert (paths[0] / "exact-wip").read_text() == "preserve known WIP\n"
    assert not ExecutionReportStore(owner.control_worktree).list("T-1")


@pytest.mark.parametrize("provider_kind", ["deterministic", "linux"])
def test_reset_discards_known_fast_return_only_after_exact_retirement(
    tmp_path, monkeypatch, provider_kind,
):
    from devlegate.ticket_reset import admit, advance

    _, config, _ = make_engine(tmp_path, monkeypatch)
    engine = ServiceEngine(config)
    if provider_kind == "linux" and not probe_containment().usable:
        pytest.skip("real delegated cgroup unavailable")
    provider = (LinuxCgroupContainmentProvider() if provider_kind == "linux" else
                DurableDeterministicContainmentProvider(tmp_path / "boundaries"))
    engine._workers.containment_provider = provider
    boundaries = []

    def fast_return(_workspace, _prompt, **kwargs):
        boundary = provider.create(kwargs["launch_id"])
        process = boundary.spawn([sys.executable, "-c", "pass"])
        assert process.wait(timeout=3) == 0
        assert boundary.wait_empty(3)
        boundaries.append(boundary)
        return WorkerRunResult(
            0, None, None, None, worker_group_retired=False, return_observed=True,
            boundary_stamp=tuple(boundary.directory_identity),
        )

    monkeypatch.setattr(engine._workers, "run", fast_return)
    with pytest.raises(DevlegateError, match="retirement is unproven"):
        run_test_iteration(engine)
    execution = engine._state["execution_id"]
    attempt = engine._runtime_store.worker_attempt(execution)
    assert attempt.identity is None and attempt.returncode == 0 and not attempt.settled
    owner = ServiceEngine(config)
    owner._workers.containment_provider = provider
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    monkeypatch.setattr(
        owner._workers, "retire", lambda *_a, **_k: pytest.fail("signal"),
    )
    with owner._lock():
        admit(owner, "T-1")
        advance(owner)
    settled = owner._runtime_store.worker_attempt(execution)
    assert settled.state.value == "fast-exit" and settled.returncode == 0
    assert provider.observe(attempt.containment_id) == "absent"
    assert owner._state["ticket_reset"]["status"] == "queued"
    assert not ExecutionReportStore(owner.control_worktree).list("T-1")
