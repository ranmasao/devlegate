# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real owner-thread handoff, mutation admission, and receipt semantics."""

import dataclasses
import multiprocessing
import os
import shlex
import signal
import subprocess
import traceback
from contextlib import contextmanager
from pathlib import Path

from _ipc_support import (
    DevlegateError,
    IPCProtocolError,
    OperatorCommand,
    ServiceEngine,
    UnixIPCServer,
    WorkerClaim,
    WorkerRunResult,
    _request,
    cli,
    daemon,
    dispatch_mutation,
    git,
    ipc_server,
    json,
    make_engine,
    persist_agent_running,
    pytest,
    request,
    run_test_iteration,
    socket,
    sys,
    threading,
    time,
)
from _ipc_support import running_server as running_server

import devlegate.runtime as runtime
from devlegate.execution_result import ExecutionReportStore
from devlegate.execution_workspace import ExecutionWorkspaceManager
from devlegate.runtime_store import RuntimeStoreError


def failed_engine(tmp_path, monkeypatch, short_state_dir):
    engine, state = make_engine(tmp_path, monkeypatch, short_state_dir)
    with monkeypatch.context() as patch:
        patch.setattr(engine._workers, "run",
                      lambda *a, **kw: WorkerRunResult(1, None, None, None))
        assert run_test_iteration(engine) == 1
        assert run_test_iteration(engine) == 0
    return engine, state


@contextmanager
def disposable_service(engine, *, release=lambda: None):
    """Keep client assertions on the test owner; bound every service exit path."""
    context = multiprocessing.get_context("fork")
    reader, writer = context.Pipe(duplex=False)

    def serve():
        reader.close()
        try:
            writer.send((daemon.run_service(engine), None))
        except BaseException:
            writer.send((None, traceback.format_exc()))
        finally:
            writer.close()

    process = context.Process(target=serve)
    process.start()
    writer.close()
    try:
        yield process, reader
    finally:
        try:
            release()
        finally:
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join(5)
            if process.is_alive():
                process.kill()
                process.join(5)
            reader.close()
            assert not process.is_alive(), "disposable service survived exact cleanup"
            process.close()


@pytest.mark.parametrize("failure", ["client", "missing-effect", "cleanup"])
def test_disposable_service_bounds_failed_client_and_cleanup(
    tmp_path, monkeypatch, short_state_dir, failure,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    # A legitimate live wait must be cleaned up even if the client never stops it.
    monkeypatch.setattr(engine, "run_iteration", lambda *_: 0)
    started = time.monotonic()

    def release():
        if failure == "cleanup":
            raise RuntimeError("cleanup failed")

    with pytest.raises(RuntimeError, match=failure):
        with disposable_service(engine, release=release) as (process, _):
            assert process.is_alive()
            if failure == "missing-effect":
                assert not threading.Event().wait(.05)
            if failure != "cleanup":
                raise RuntimeError(failure)
    assert time.monotonic() - started < 16


@pytest.mark.parametrize("exit_path", ["stop", "lifecycle", "exception"])
def test_polling_retires_owned_stop_watcher(
    tmp_path, monkeypatch, short_state_dir, exit_path,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    stop = threading.Event()
    before = set(threading.enumerate())

    def iteration():
        [watcher] = [
            thread for thread in threading.enumerate()
            if thread not in before and thread.name == "devlegate-stop-wake"
        ]
        assert watcher.is_alive()
        assert not stop.is_set()
        if exit_path == "exception":
            raise RuntimeError("exceptional polling exit")
        if exit_path == "lifecycle":
            engine.request_lifecycle("stop", "watcher-stop")
        else:
            stop.set()
        return 0

    monkeypatch.setattr(engine, "run_iteration", iteration)
    started = time.monotonic()
    if exit_path == "exception":
        with pytest.raises(RuntimeError, match="exceptional polling exit"):
            engine.serve(stop)
    else:
        assert engine.serve(stop) == 0
    assert time.monotonic() - started < 5
    assert stop.is_set() == (exit_path == "stop")
    assert not [
        thread for thread in threading.enumerate()
        if thread not in before and thread.name == "devlegate-stop-wake"
    ]


@pytest.mark.parametrize("pause_at", ["validation", "receipt"])
def test_timeout_waiting_for_owner_lock_returns_committed_admission(
    tmp_path, monkeypatch, short_state_dir, pause_at
):
    engine, _ = failed_engine(tmp_path, monkeypatch, short_state_dir)
    expected = engine._retry_binding("T-1")
    monkeypatch.setattr(runtime, "OPERATOR_ADMISSION_TIMEOUT", 0.05)
    queued = threading.Event()
    timed_out = threading.Event()
    entered = threading.Event()
    release = threading.Event()
    result = []

    def wake():
        command = engine._operator_waiting[0] if engine._operator_waiting else None
        if command is None:
            return
        original_wait = command.admission_event.wait

        def wait(timeout):
            assert entered.wait(5)
            value = original_wait(.05)
            if not value:
                timed_out.set()
            return value

        command.admission_event.wait = wait
        queued.set()

    monkeypatch.setattr(engine, "wake", wake)
    original_validate = engine._validate_operator_admission
    original_record = engine._record_operator_admission

    def validate(command):
        if pause_at == "validation":
            entered.set()
            assert release.wait(5)
        original_validate(command)

    def record(command):
        original_record(command)
        if pause_at == "receipt":
            entered.set()
            assert release.wait(5)

    monkeypatch.setattr(engine, "_validate_operator_admission", validate)
    monkeypatch.setattr(engine, "_record_operator_admission", record)
    def submit():
        try:
            result.append(engine.submit_retry("T-1", request_id="race"))
        except DevlegateError as error:
            result.append(error)

    client = threading.Thread(target=submit)
    client.start()
    assert queued.wait(2)
    command, scheduler = engine._claim_owner_work(True)
    assert command is not None and not scheduler
    owner_errors = []

    def admit():
        try:
            engine._admit_operator_command(command)
        except DevlegateError as error:
            owner_errors.append(error)

    owner = threading.Thread(target=admit)
    owner.start()
    drain_started = threading.Event()
    drain_finished = threading.Event()
    drain_results = []
    server = UnixIPCServer(
        engine, engine.ipc_socket_path,
        lifecycle=lambda intent, rid, force: engine.request_lifecycle(
            intent, rid, force=force,
        ),
    )
    server.start()

    def drain():
        started = time.monotonic()
        drain_started.set()
        response = request(
            engine.ipc_socket_path, "drain-race", "stop", {"force": True},
        )
        drain_results.append((response.result, time.monotonic() - started))
        drain_finished.set()

    drainer = threading.Thread(target=drain)
    try:
        assert entered.wait(2)
        assert timed_out.wait(2)
        drainer.start()
        assert drain_started.wait(2)
        if pause_at == "validation":
            assert drain_finished.wait(2)
        else:
            from test_ipc_waiting import wait_for

            wait_for(engine, engine._lifecycle_drain_pending)
            assert not drain_finished.is_set()
    finally:
        release.set()
        owner.join(5)
        client.join(5)
        if drainer.ident is not None:
            drainer.join(5)
        server.stop()
    assert not owner.is_alive() and not client.is_alive() and not drainer.is_alive()
    assert drain_finished.is_set()
    (force, elapsed), = drain_results
    assert force["request_id"] == "drain-race" and force["force"] is True
    print(f"operator {pause_at} lock: force admission {elapsed:.3f}s")
    if pause_at == "validation":
        assert isinstance(result[0], runtime.AdmissionOutcomeUnknown)
        assert owner_errors[0].code == "draining"
        assert engine._mutable_receipt("race") is None
        return
    assert not owner_errors
    assert result == [{"accepted": True, "ticket_id": "T-1"}]
    assert engine._mutable_receipt("race")["accepted"] is True
    restarted = ServiceEngine(engine.env_file)
    assert restarted.submit_retry(
        "T-1", request_id="race", expected=expected,
    ) == result[0]
    with pytest.raises(DevlegateError, match="request id collision"):
        restarted.submit_retry("T-2", request_id="race", expected=expected)


def test_unclaimed_timeout_cancels_queue(tmp_path, monkeypatch, short_state_dir):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(runtime, "OPERATOR_ADMISSION_TIMEOUT", 0.01)
    with pytest.raises(DevlegateError, match="request was not admitted"):
        engine.submit_cleanup_workspaces(apply=True, limit=1, request_id="queued")
    assert engine._mutable_receipt("queued") is None
    assert engine._claim_owner_work(True) == (None, True)
    engine._release_scheduler_iteration()


def test_claimed_timeout_before_owner_admission_is_unknown(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(runtime, "OPERATOR_ADMISSION_TIMEOUT", 0.05)
    queued = threading.Event()
    monkeypatch.setattr(engine, "wake", queued.set)
    errors = []

    def submit():
        try:
            engine.submit_cleanup_workspaces(apply=True, limit=1, request_id="claimed")
        except DevlegateError as error:
            errors.append(str(error))

    client = threading.Thread(target=submit)
    client.start()
    assert queued.wait(2)
    command, _ = engine._claim_owner_work(True)
    client.join(2)
    assert not client.is_alive()
    assert errors == [
        "service admission outcome is unknown; inspect with "
        "`devlegate inspect service --request-id claimed` "
        "before submitting another mutation"
    ]
    assert not command.cancelled.is_set()
    assert engine._mutable_receipt("claimed") is None
    engine._release_operator_command()


def test_terminal_stop_survives_late_repeat_and_sigterm(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _state = make_engine(tmp_path, monkeypatch, short_state_dir)
    original_write = daemon.write_lifecycle_receipt
    repeat_entered = threading.Event()
    completion_written = threading.Event()
    release_repeat = threading.Event()
    client_result = []
    helper_threads = []
    original_request = engine.request_lifecycle

    def gated_request(intent, request_id, *, force=False):
        result = original_request(intent, request_id, force=force)
        if request_id == "repeat":
            repeat_entered.set()
            assert release_repeat.wait(timeout=5)
        return result

    def gated_write(locator, payload):
        original_write(locator, payload)
        if payload.get("action") == "stop" and payload.get("state") == "completed":
            os.kill(os.getpid(), signal.SIGTERM)
            completion_written.set()

    monkeypatch.setattr(daemon, "write_lifecycle_receipt", gated_write)
    monkeypatch.setattr(engine, "request_lifecycle", gated_request)
    receipt_path = engine._locator.state_dir / "lifecycle" / (
        f"{engine._locator.state_key}.json"
    )

    def host(service_host, stop_intent, **kwargs):
        client_result.append(request(engine.ipc_socket_path, "first", "stop"))
        client = threading.Thread(
            target=lambda: client_result.append(
                request(engine.ipc_socket_path, "repeat", "stop")
            )
        )

        def release_after_completion():
            try:
                assert completion_written.wait(timeout=5)
            finally:
                release_repeat.set()

        watcher = threading.Thread(target=release_after_completion)
        helper_threads.extend((client, watcher))
        client.start()
        watcher.start()
        assert repeat_entered.wait(timeout=5)
        return 0

    monkeypatch.setattr(daemon.ServiceHost, "_serve_engine", host)
    try:
        assert daemon.run_service(engine) == 0
    finally:
        release_repeat.set()
        for helper in helper_threads:
            helper.join(timeout=5)

    assert all(not helper.is_alive() for helper in helper_threads)
    results = [response.result for response in client_result]
    assert [result["request_id"] for result in results] == ["first", "first"]
    assert results[0]["instance_id"] == results[1]["instance_id"]
    assert json.loads(receipt_path.read_text())["state"] == "completed"


@pytest.mark.parametrize("committed", [False, True])
def test_force_write_failure_never_grants_signal_permission(
    tmp_path, monkeypatch, short_state_dir, committed,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    persist_agent_running(
        engine, short_state_dir, execution_id="held-execution", record_start=True,
    )
    engine._save_state("agent_running", execution_stage="worker-running")
    before = engine._runtime_store.load()
    replace = engine._runtime_store.replace

    def fail_replace(value, **kwargs):
        assert value["manual_retry_required"]["request_id"] == "graceful"
        if committed:
            replace(value, **kwargs)
        raise RuntimeStoreError("injected uncertain cancellation")

    monkeypatch.setattr(engine._runtime_store, "replace", fail_replace)
    intent = daemon.ShutdownIntent()
    with engine._stop_context(intent):
        engine.request_lifecycle("stop", "graceful")
        with pytest.raises(DevlegateError, match="uncertain cancellation"):
            engine.request_lifecycle("stop", "force", force=True)
        with pytest.raises(DevlegateError, match="outcome uncertain"):
            engine.request_lifecycle("stop", "force-repeat", force=True)
        assert not intent.is_set()
        assert engine.lifecycle_status_payload()["force"] is False
        with pytest.raises(DevlegateError, match="already accepted"):
            engine.request_lifecycle("restart", "conflict", force=True)
        with pytest.raises(DevlegateError, match="outcome uncertain"):
            engine.require_lifecycle_retirement()
    after = engine._runtime_store.load()
    assert after["execution_id"] == before["execution_id"]
    assert (after.get("manual_retry_required") is not None) is committed


@pytest.mark.parametrize("intent", ["stop", "restart"])
@pytest.mark.parametrize("force", [False, True])
def test_lifecycle_recipient_mismatch_refuses_owner_mutation(
    tmp_path, monkeypatch, short_state_dir, intent, force,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    persist_agent_running(
        engine, short_state_dir, execution_id="held-recipient", record_start=True,
    )
    engine._save_state("agent_running", execution_stage="worker-running")
    before = engine._runtime_store.load()
    called = []
    server = UnixIPCServer(
        engine,
        engine.ipc_socket_path,
        lifecycle=lambda action, request_id, requested_force: called.append(
            (action, request_id, requested_force)
        )
        or engine.request_lifecycle(action, request_id, force=requested_force),
    )
    server.start()
    try:
        identity = request(engine.ipc_socket_path, "observe", "ping").result
        payload = {
            "expected_instance_id": "not-the-observer",
            "expected_pid": identity["pid"],
        }
        if force:
            payload["force"] = True
        response = request(engine.ipc_socket_path, "mismatch", intent, payload)

        assert not response.ok
        assert response.error["code"] == "recipient_mismatch"
        assert called == []
        status = engine.lifecycle_status_payload()
        assert status["intent"] == "none"
        assert status["force"] is False
        after = engine._runtime_store.load()
        assert after["execution_id"] == before["execution_id"]
        assert after.get("manual_retry_required") is None
    finally:
        server.stop()


def test_lifecycle_owner_replacement_after_ping_refuses_owner_mutation(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    persist_agent_running(
        engine, short_state_dir, execution_id="replaced-owner", record_start=True,
    )
    engine._save_state("agent_running", execution_stage="worker-running")
    called = []
    server = UnixIPCServer(
        engine,
        engine.ipc_socket_path,
        lifecycle=lambda action, request_id, force: called.append(
            (action, request_id, force)
        )
        or engine.request_lifecycle(action, request_id, force=force),
    )
    server.start()
    try:
        identity = request(engine.ipc_socket_path, "observe", "ping").result
        monkeypatch.setattr(ipc_server, "_INSTANCE_ID", "replacement-instance")
        response = request(engine.ipc_socket_path, "replaced", "stop", {
            "expected_instance_id": identity["instance_id"],
            "expected_pid": identity["pid"],
            "force": True,
        })

        assert not response.ok
        assert response.error["code"] == "recipient_mismatch"
        assert called == []
        status = engine.lifecycle_status_payload()
        assert status["intent"] == "none"
        assert status["force"] is False
        assert engine._runtime_store.load().get("manual_retry_required") is None
    finally:
        server.stop()


def test_force_admitted_during_scheduler_git_but_cannot_finish_before_git(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    fifo = tmp_path / "scheduler-input"
    os.mkfifo(fifo)
    entered = tmp_path / "scheduler-entered"
    evidence = tmp_path / "scheduler-result"
    pipe_fd = None

    def iteration():
        entered.touch()
        result = engine._git_runtime(engine.repo, "hash-object", str(fifo))
        evidence.write_text(result.stdout.strip())
        return 0

    monkeypatch.setattr(engine, "run_iteration", iteration)

    def release():
        nonlocal pipe_fd
        if pipe_fd is not None:
            os.close(pipe_fd)
            pipe_fd = None
        else:
            # Unblock an already waiting Git reader even after client failure.
            fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
            os.close(fd)

    with disposable_service(engine, release=release) as (service, result):
        deadline = time.monotonic() + 5
        while not entered.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert entered.exists()
        while pipe_fd is None and time.monotonic() < deadline:
            try:
                pipe_fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            except OSError:
                time.sleep(.01)
        assert pipe_fd is not None, "Git did not open its FIFO before deadline"
        started = time.monotonic()
        graceful = request(engine.ipc_socket_path, "git-stop", "stop").result
        forced = request(
            engine.ipc_socket_path, "git-force", "stop", {"force": True},
        ).result
        elapsed = time.monotonic() - started
        assert engine._locator.daemon_authority_present()
        assert not (engine._locator.state_dir / "lifecycle").exists()
        assert not result.poll()
        os.write(pipe_fd, b"scheduler Git still owns its input\n")
        release()
        assert result.poll(10)
        status, error = result.recv()
        assert error is None, error
        assert status == 0
    assert graceful["request_id"] == forced["request_id"] == "git-stop"
    assert forced["force"] is True
    assert len(evidence.read_text()) == 40
    assert not engine._locator.daemon_authority_present()
    print(f"scheduler Git: graceful + force admission {elapsed:.3f}s before Git exit")


def test_force_during_git_publication_preserves_unknown_effect_for_exact_replay(
    tmp_path, monkeypatch, short_state_dir,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    remote = git(engine.repo, "remote", "get-url", "origin").stdout.strip()
    hook = Path(remote) / "hooks" / "post-receive"
    effect = tmp_path / "publication-entered"
    release = tmp_path / "publication-release"
    hook.write_text(
        "#!/bin/sh\nwhile read old new ref; do\n"
        "case $ref in refs/heads/devlegate/candidate/*)\n"
        f"touch {shlex.quote(str(effect))}\n"
        "attempt=0\n"
        f"while ! test -e {shlex.quote(str(release))}; do\n"
        "attempt=$((attempt + 1)); test $attempt -lt 1000 || exit 1\n"
        "sleep .01; done;;\n"
        "esac\ndone\n"
    )
    hook.chmod(0o755)

    launches = tmp_path / "publication-worker-launches"
    worker = tmp_path / "publication-worker"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys\n"
        "assert sys.stdin.buffer.read()\n"
        f"with open({str(launches)!r}, 'a') as log: print(os.getpid(), file=log)\n"
        "pathlib.Path('effect.txt').write_text('one exact checkpoint\\n')\n"
        "claim = dict(outcome='completed', summary='done', "
        "remaining=[], questions=[])\n"
        "print(json.dumps(dict(type='tool_use', part=dict(type='tool', "
        "tool='devlegate_report', state=dict(status='completed', input=claim)))))\n"
    )
    worker.chmod(0o755)
    monkeypatch.setattr(engine._workers, "adapter", dataclasses.replace(
        engine._workers.adapter, opencode_bin=str(worker),
    ))
    run_git = engine._git_runtime

    def lose_observation(repo, *args, **kwargs):
        if release.exists() and args[0] == "ls-remote" and any(
            arg.startswith("refs/heads/devlegate/candidate/") for arg in args
        ):
            return subprocess.CompletedProcess(args, 1, "", "lost observation")
        return run_git(repo, *args, **kwargs)

    monkeypatch.setattr(engine, "_git_runtime", lose_observation)
    with disposable_service(engine, release=release.touch) as (service, result):
        deadline = time.monotonic() + 20
        while not effect.exists() and time.monotonic() < deadline:
            assert service.is_alive(), "service exited before candidate creation"
            time.sleep(.01)
        assert effect.exists(), "real candidate create barrier was not reached"
        wal = engine._runtime_store.load()
        execution_id = wal["execution_id"]
        candidate = engine._runtime_store.candidate(execution_id)
        source = engine._runtime_store.execution_source(execution_id)
        assert candidate is not None and not candidate.confirmed
        assert source.candidate_execution == execution_id
        assert source.checkpoint == candidate.checkpoint
        [leader] = launches.read_text().splitlines()
        with pytest.raises(ProcessLookupError):
            os.kill(int(leader), 0)
        assert wal["worker_identity"] is None
        assert (Path(wal["execution_path"]) / "effect.txt").read_text() == (
            "one exact checkpoint\n"
        )
        observed = git(engine.repo, "ls-remote", "origin", candidate.ref).stdout.split()
        assert observed[0] == candidate.checkpoint
        started = time.monotonic()
        stop = request(engine.ipc_socket_path, "publish-stop", "stop").result
        force = request(
            engine.ipc_socket_path, "publish-force", "stop", {"force": True},
        ).result
        elapsed = time.monotonic() - started
        assert elapsed < 3
        assert engine._locator.daemon_authority_present()
        assert not result.poll(), "owner exited while Git still outstanding"
        release.touch()
        assert result.poll(15), "publication service did not settle its stop"
        status, error = result.recv()
        assert error is None, error
        assert status == 0
        service.join(5)
        assert not service.is_alive()
    assert stop["request_id"] == force["request_id"] == "publish-stop"
    assert force["force"] is True
    wal = engine._runtime_store.load()
    assert wal["execution_stage"] == "publishing"
    assert not wal.get("manual_retry_required")
    ref = candidate.ref
    published = git(engine.repo, "ls-remote", "origin", ref).stdout.split()[0]
    assert published == candidate.checkpoint
    assert engine._runtime_store.candidate(execution_id) == candidate
    assert not git(
        engine.repo, "ls-remote", "origin", f"refs/heads/{wal['execution_branch']}",
        "refs/devlegate/publication/*",
    ).stdout
    outcome = cli.read_lifecycle_receipt(
        engine._locator, instance_id=stop["instance_id"], request_id=stop["request_id"],
    )
    assert outcome["state"] == "completed"

    recovered = ServiceEngine(engine.env_file)
    monkeypatch.setattr(
        recovered._workers, "run", lambda *_: pytest.fail("worker reran"),
    )
    recover_git = recovered._git_runtime
    pushes = []

    def trace_replay(repo, *args, **kwargs):
        if args[0] == "push":
            pushes.append(args)
        return recover_git(repo, *args, **kwargs)

    monkeypatch.setattr(recovered, "_git_runtime", trace_replay)
    assert run_test_iteration(recovered) == 0
    assert recovered._runtime_store.load()["phase"] == "idle"
    settled = recovered._runtime_store.candidate(execution_id)
    assert settled.confirmed
    assert settled.checkpoint == published
    assert recovered._runtime_store.execution_source(execution_id) == source
    [report] = ExecutionReportStore(recovered.control_worktree).list("T-1")
    assert report.execution_id == execution_id
    assert report.workspace_head == published
    assert report.publication_ref == ref
    assert report.publication_remote == remote
    assert launches.read_text().splitlines() == [leader]
    assert all(ref not in arg for args in pushes for arg in args)
    assert git(engine.repo, "ls-remote", "origin", ref).stdout.split()[0] == published
    print(f"stalled publication: graceful + force admission {elapsed:.3f}s")


@pytest.mark.parametrize("empty", [None, False])
def test_stop_preserves_worker_wal_when_leader_exits_without_containment_proof(
    tmp_path, monkeypatch, short_state_dir, empty,
):
    engine, _ = make_engine(tmp_path, monkeypatch, short_state_dir)
    launch = engine._workers.containment_provider.create

    def containment(execution_id):
        boundary = launch(execution_id)
        monkeypatch.setattr(boundary, "wait_empty", lambda _timeout: empty)
        return boundary

    monkeypatch.setattr(
        engine._workers.containment_provider, "create", containment,
    )
    monkeypatch.setattr(
        engine._workers.containment_provider, "observe", lambda _: "indeterminate",
    )
    record_identity = engine._record_worker_identity
    response = []

    def record(identity, **kwargs):
        record_identity(identity, **kwargs)
        response.append(request(engine.ipc_socket_path, "contained-stop", "stop"))

    monkeypatch.setattr(engine, "_record_worker_identity", record)
    worker = tmp_path / "short-worker"
    worker.write_text("#!/bin/sh\nsleep .3\nexit 1\n")
    worker.chmod(0o755)
    monkeypatch.setattr(engine._workers, "adapter", dataclasses.replace(
        engine._workers.adapter, opencode_bin=str(worker),
    ))
    with pytest.raises(DevlegateError, match="retirement is unproven"):
        daemon.run_service(engine)
    assert response[0].result["request_id"] == "contained-stop"
    state = engine._runtime_store.load()
    assert state["execution_stage"] == "worker-running"
    assert state["worker_identity"] is not None
    assert engine._workers.active_count == 0
    with pytest.raises(DevlegateError, match="stop blocked: .*retirement is unproven"):
        cli._wait_for_service_stop(
            engine._locator, "contained-stop", response[0].result["instance_id"],
        )


def test_unknown_owner_command_fails_closed(running_server):
    engine, _state, _server = running_server
    command = OperatorCommand("unknown", "unknown", "fingerprint", "T-1")

    with pytest.raises(DevlegateError, match="unsupported operator command: unknown"):
        engine._dispatch_operator_command(command, None)

@pytest.mark.parametrize("observed", [False, True])
def test_published_reads_do_not_observe_repository_during_owner_iteration(
    tmp_path, monkeypatch, short_state_dir, observed
):
    engine, _state = make_engine(tmp_path, monkeypatch, short_state_dir)
    engine.ensure_hosted_views()
    if observed:
        control = engine.control_worktree
        paths = engine._workflow_paths()
        git(control, "mv", f"{paths['todo']}/T-1.md", f"{paths['backlog']}/T-1.md")
        git(control, "commit", "-m", "keep scheduler idle")
        git(control, "push", "origin", "HEAD")
        assert run_test_iteration(engine) == 0
    started = threading.Event()
    release = threading.Event()
    stop_event = threading.Event()

    def run_iteration(_intent=None):
        started.set()
        assert release.wait(3)
        return 0

    def forbidden_repository_observation():
        raise DevlegateError("IPC read performed repository observation")

    monkeypatch.setattr(engine, "run_iteration", run_iteration)
    for method in ("status_view", "retry_candidates_view"):
        monkeypatch.setattr(
            engine,
            method,
            forbidden_repository_observation,
        )
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    owner = threading.Thread(
        target=engine.serve,
        args=(stop_event,),
        kwargs={"lock_handle": authority},
    )
    owner.start()
    try:
        assert started.wait(2)
        original_popen = subprocess.Popen

        def no_git(argv, *args, **kwargs):
            if not isinstance(argv, str) and Path(argv[0]).name == "git":
                raise AssertionError("published read launched Git")
            return original_popen(argv, *args, **kwargs)

        monkeypatch.setattr(subprocess, "Popen", no_git)
        responses = [
            request(engine.ipc_socket_path, f"read-{method}", method)
            for method in ("status", "retry-candidates")
        ]
        assert responses[0].ok
        if observed:
            assert responses[1].ok
            assert responses[1].result == {"candidates": []}
        else:
            assert not responses[1].ok
            assert responses[1].error["message"] == (
                "service retry candidates are not ready"
            )
    finally:
        release.set()
        stop_event.set()
        engine.wake()
        owner.join(timeout=3)
        server.stop()
        authority.close()
    assert not owner.is_alive()

def test_shutdown_unblocks_partial_client(tmp_path, monkeypatch, short_state_dir):
    engine, _state = make_engine(tmp_path, monkeypatch, short_state_dir)
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.connect(str(server.path))
    connection.sendall(b"\x00")
    started = time.monotonic()
    server.stop()
    elapsed = time.monotonic() - started
    connection.close()
    assert elapsed < 1
    assert not server.path.exists()

def test_retry_submission_runs_on_service_owner_thread(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _state = failed_engine(tmp_path, monkeypatch, short_state_dir)
    submitted_thread = []
    executed_thread = []
    executed = threading.Event()
    stop_event = threading.Event()

    original_submit = engine.submit_retry

    def submit(ticket_id, *, request_id):
        submitted_thread.append(threading.get_ident())
        return original_submit(ticket_id, request_id=request_id)

    def execute(ticket_id, _stop_event=None):
        assert ticket_id == "T-1"
        executed_thread.append(threading.get_ident())
        executed.set()
        return 0

    monkeypatch.setattr(engine, "submit_retry", submit)
    monkeypatch.setattr(engine, "_retry_owned", execute)
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    owner = threading.Thread(
        target=engine.serve,
        args=(stop_event,),
        kwargs={"lock_handle": authority},
    )
    owner.start()
    try:
        response = request(
            engine.ipc_socket_path,
            "retry",
            "retry",
            {"ticket_id": "T-1"},
        )
        assert response.ok
        assert response.result == {"accepted": True, "ticket_id": "T-1"}
        assert executed.wait(2)
        assert submitted_thread[0] != executed_thread[0]
        assert executed_thread[0] == owner.ident
    finally:
        stop_event.set()
        engine.wake()
        owner.join(timeout=2)
        server.stop()
        authority.close()
    assert not owner.is_alive()

def test_read_only_ipc_remains_available_while_owner_retry_is_active(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _state = failed_engine(tmp_path, monkeypatch, short_state_dir)
    started = threading.Event()
    release = threading.Event()
    stop_event = threading.Event()

    engine.ensure_hosted_views()

    def execute(_ticket_id, _stop_event=None):
        started.set()
        release.wait(2)
        return 0

    monkeypatch.setattr(engine, "_retry_owned", execute)
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    original_wake = engine.wake
    queued = threading.Event()

    def wake_after_queue():
        original_wake()
        queued.set()

    monkeypatch.setattr(engine, "wake", wake_after_queue)
    owner = threading.Thread(
        target=engine.serve,
        args=(stop_event,),
        kwargs={"lock_handle": authority},
    )
    retry_result = {}
    retry_client = threading.Thread(
        target=lambda: retry_result.setdefault(
            "response",
            request(
                engine.ipc_socket_path,
                "retry",
                "retry",
                {"ticket_id": "T-1"},
            ),
        )
    )
    retry_client.start()
    assert queued.wait(2)
    owner.start()
    try:
        retry_client.join(timeout=3)
        retry_response = retry_result["response"]
        assert retry_response.ok
        assert started.wait(2)
        status_response = request(engine.ipc_socket_path, "status", "status")
        assert status_response.ok
        assert status_response.result["execution"]["phase"] == "idle"
    finally:
        release.set()
        stop_event.set()
        engine.wake()
        owner.join(timeout=2)
        server.stop()
        authority.close()
    assert not owner.is_alive()

def test_shutdown_rejects_operator_command_waiting_for_owner_admission(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _state = failed_engine(tmp_path, monkeypatch, short_state_dir)
    admission_started = threading.Event()
    release_admission = threading.Event()
    stop_event = threading.Event()
    original_validate = engine._validate_operator_admission

    def validate(command):
        admission_started.set()
        assert release_admission.wait(3)
        original_validate(command)

    monkeypatch.setattr(engine, "_validate_operator_admission", validate)
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    owner = threading.Thread(
        target=engine.serve,
        args=(stop_event,),
        kwargs={"lock_handle": authority},
    )
    owner.start()
    result = {}

    def submit():
        result["response"] = request(
            engine.ipc_socket_path,
            "shutdown-race",
            "retry",
            {"ticket_id": "T-1"},
        )

    client = threading.Thread(target=submit)
    client.start()
    try:
        assert admission_started.wait(2)
        stop_event.set()
        engine.wake()
        release_admission.set()
        owner.join(timeout=2)
        assert not owner.is_alive()
        release_admission.set()
        client.join(timeout=3)
        assert not client.is_alive()
        response = result["response"]
        assert not response.ok
        assert response.error["code"] == "draining"
        assert engine._mutable_receipt("shutdown-race") is None
    finally:
        release_admission.set()
        stop_event.set()
        engine.wake()
        client.join(timeout=2)
        owner.join(timeout=2)
        server.stop()
        authority.close()

def test_retry_request_receipt_coalesces_duplicates_and_survives_restart(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _state = failed_engine(tmp_path, monkeypatch, short_state_dir)
    expected = engine._retry_binding("T-1")
    started = threading.Event()
    release = threading.Event()
    executions = []

    def execute(ticket_id, _stop_event=None):
        executions.append(ticket_id)
        started.set()
        assert release.wait(5)
        return 0

    monkeypatch.setattr(engine, "run_iteration", lambda _intent=None: 0)
    monkeypatch.setattr(engine, "_retry_owned", execute)
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    stop_event = threading.Event()
    owner = threading.Thread(
        target=engine.serve,
        args=(stop_event,),
        kwargs={"lock_handle": authority},
    )
    owner.start()
    try:
        first = request(
            engine.ipc_socket_path,
            "request-x",
            "retry",
            {"ticket_id": "T-1"},
        )
        assert first.ok
        assert started.wait(2)
        duplicate = request(
            engine.ipc_socket_path,
            "request-x",
            "retry",
            {"ticket_id": "T-1"},
        )
        assert duplicate.ok
        assert duplicate.result == first.result
        different = []
        different_client = threading.Thread(target=lambda: different.append(request(
            engine.ipc_socket_path, "request-y", "retry", {"ticket_id": "T-1"},
        )))
        different_client.start()
        from test_ipc_waiting import wait_for

        wait_for(engine, lambda: len(engine._operator_waiting) == 1)
        collision = request(
            engine.ipc_socket_path,
            "request-x",
            "retry",
            {"ticket_id": "T-2", **expected},
        )
        assert not collision.ok
        assert "request id collision" in collision.error["message"]
        assert executions == ["T-1"]
        release.set()
        different_client.join(3)
        assert not different_client.is_alive()
        assert different[0].ok
        assert executions == ["T-1", "T-1"]
    finally:
        release.set()
        stop_event.set()
        engine.wake()
        owner.join(timeout=3)
        server.stop()
        authority.close()
    assert not owner.is_alive()

    restarted = ServiceEngine(engine.env_file)
    replay = restarted.submit_retry("T-1", request_id="request-x", expected=expected)
    assert replay == {"accepted": True, "ticket_id": "T-1"}
    assert not restarted._operator_command_pending()

@pytest.mark.parametrize("interactive", [False, True])
@pytest.mark.parametrize("restart", [False, True])
def test_failed_retry_candidate_is_admitted_and_recovered_end_to_end(
    tmp_path, monkeypatch, short_state_dir, capsys, interactive, restart
):
    engine, _state = make_engine(tmp_path, monkeypatch, short_state_dir)
    monkeypatch.setattr(
        engine._workers,
        "run",
        lambda *_args, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    assert run_test_iteration(engine) == 1
    with pytest.raises(DevlegateError, match="retry candidates are not ready"):
        engine.retry_candidates_view()
    if restart:
        engine = ServiceEngine(engine.env_file)
        with pytest.raises(DevlegateError, match="retry candidates are not ready"):
            engine.retry_candidates_view()
    # Discovery is performed by the real owner on its next observation, not
    # by the informational IPC read or a guarded status refresh.
    assert run_test_iteration(engine) == 0
    assert engine.retry_candidates_view()[0]["id"] == "T-1"
    candidate_response = []
    recovered = threading.Event()
    original_retry_owned = engine._retry_owned

    def retry_owned(ticket_id, stop_event=None):
        recovered.set()
        candidate_response.append(ticket_id)
        result = original_retry_owned(ticket_id, stop_event)
        return result

    monkeypatch.setattr(engine, "_retry_owned", retry_owned)
    monkeypatch.setattr(engine, "run_iteration", lambda _intent=None: 0)
    engine.ensure_hosted_views()
    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    stop_event = threading.Event()
    owner = threading.Thread(
        target=engine.serve,
        args=(stop_event,),
        kwargs={"lock_handle": authority},
    )
    owner.start()
    try:
        candidates = request(
            engine.ipc_socket_path,
            "candidates",
            "retry-candidates",
        )
        assert candidates.ok
        assert candidates.result["candidates"][0]["id"] == "T-1"
        assert candidates.result["candidates"][0]["kind"] == "failed"
        if interactive:
            monkeypatch.setattr("devlegate.cli._interactive_terminal", lambda: True)
            monkeypatch.setattr("builtins.input", lambda _prompt: "1")
            argv = ["devlegate", "--env", str(engine.env_file), "retry"]
        else:
            argv = [
                "devlegate",
                "--env",
                str(engine.env_file),
                "retry",
                "T-1",
            ]
        monkeypatch.setattr(sys, "argv", argv)
        assert cli.main() == 0
        assert "retry accepted: T-1" in capsys.readouterr().out
        assert recovered.wait(5)
        assert candidate_response == ["T-1"]
    finally:
        stop_event.set()
        engine.wake()
        if owner is not None:
            owner.join(timeout=3)
        server.stop()
        authority.close()
    assert owner is None or not owner.is_alive()

@pytest.mark.parametrize(
    "payload",
    [
        {}, {"ticket_id": ""}, {"ticket_id": None}, {"ticket_id": "T-1", "extra": 1},
        {"ticket_id": "T-1", "expected_execution": "E1"},
        {"ticket_id": "T-1", "expected_execution": "bad/execution",
         "expected_cycle": "C1", "expected_generation": "a" * 64},
        {"ticket_id": "T-1", "expected_execution": "E1",
         "expected_cycle": "", "expected_generation": "a" * 64},
        {"ticket_id": "T-1", "expected_execution": "E1",
         "expected_cycle": "C1", "expected_generation": "unknown"},
    ],
)
def test_retry_mutation_payload_is_strict(payload):
    class FakeEngine:
        def submit_retry(self, _ticket_id):
            pytest.fail("invalid retry payload was queued")

    with pytest.raises(IPCProtocolError):
        dispatch_mutation(FakeEngine(), _request("retry", payload))

def test_force_retry_mutation_forwards_force_only_when_requested():
    calls = []

    class FakeEngine:
        def submit_retry(self, ticket_id, *, request_id, force=False):
            calls.append((ticket_id, force, request_id))
            return {"accepted": True, "ticket_id": ticket_id}

    result = dispatch_mutation(
        FakeEngine(), _request("retry", {"ticket_id": "T-1", "force": True})
    )
    assert result == {"accepted": True, "ticket_id": "T-1"}
    assert calls == [("T-1", True, "id")]

@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"ticket_id": "T-1"},
        {"ticket_id": "", "execution_id": "execution-1"},
        {"ticket_id": "T-1", "execution_id": ""},
        {"ticket_id": "T-1", "execution_id": "execution-1", "extra": 1},
    ],
)
def test_drop_mutation_payload_is_strict(payload):
    class FakeEngine:
        def submit_drop(self, _ticket_id, _execution_id, *, request_id):
            pytest.fail(f"invalid drop payload was queued: {request_id}")

    with pytest.raises(IPCProtocolError):
        dispatch_mutation(FakeEngine(), _request("drop", payload))

def test_drop_mutation_binds_ticket_and_execution_id():
    class FakeEngine:
        def submit_drop(self, ticket_id, execution_id, *, request_id):
            return {
                "accepted": True,
                "ticket_id": ticket_id,
                "execution_id": execution_id,
                "request_id": request_id,
            }

    result = dispatch_mutation(
        FakeEngine(),
        _request("drop", {"ticket_id": "T-1", "execution_id": "execution-1"}),
    )
    assert result == {
        "accepted": True,
        "ticket_id": "T-1",
        "execution_id": "execution-1",
        "request_id": "id",
    }

def test_matching_live_worker_rejects_retry_without_queueing(
    tmp_path, monkeypatch, short_state_dir
):
    engine, _state = make_engine(tmp_path, monkeypatch, short_state_dir)
    persist_agent_running(engine, engine.state_dir)
    identity = engine._state["worker_identity"]
    engine._save_state(
        "agent_running",
        execution_stage="worker-running",
        worker_identity=identity,
    )
    monkeypatch.setattr(
        engine._workers.containment_provider, "observe", lambda _: "matching-live"
    )

    engine.begin_hosted_owner()
    try:
        with pytest.raises(DevlegateError, match="worker is already running"):
            engine._validate_operator_admission(
                OperatorCommand("live-worker", "retry", "", "T-1")
            )
    finally:
        engine.end_hosted_owner()
    assert not engine._operator_command_pending()

def test_removed_recover_mutation_has_no_owner_route():
    class FakeEngine:
        def __getattr__(self, name):
            pytest.fail(f"removed recover reached owner method {name}")

    with pytest.raises(IPCProtocolError, match="unsupported method"):
        dispatch_mutation(
            FakeEngine(),
            _request("recover", {
                "ticket_id": "T-1", "execution_id": "execution-1",
                "observed_head": "a" * 40,
            }),
        )

def test_workspace_inventory_completes_while_mutation_owner_is_held(
    tmp_path, monkeypatch
):
    engine, state = make_engine(tmp_path, monkeypatch)
    monkeypatch.setattr(
        engine._workers,
        "run",
        lambda *_args, **_kwargs: WorkerRunResult(
            0, None, WorkerClaim("completed", "not integrated", (), ()), None
        ),
    )
    assert run_test_iteration(engine) == 0
    execution = next((state / "worktrees").glob("*/work/T-1"))
    before = dict(engine._state.get("mutable_receipts", {}))
    manager = ExecutionWorkspaceManager(
        engine.repo, engine.execution_worktree_root, "T-1"
    )
    registration_before = manager._registrations()

    authority = engine._lock()
    server = UnixIPCServer(engine, engine.ipc_socket_path)
    server.start()
    engine.begin_hosted_owner()
    engine._service_wake.clear()
    try:
        with engine._operator_command_lock:
            for method, payload in (("workspace-ls", {}),
                                    ("cleanup-workspaces", {"limit": 20})):
                response = request(server.path, method + "-request", method, payload)
                assert response.ok
                assert response.result["dry_run"] is True
                assert response.result["decisions"][0]["ticket_id"] == "T-1"
        assert not engine._service_wake.is_set()
    finally:
        server.stop()
        engine.end_hosted_owner()
        authority.close()

    assert execution.is_dir()
    assert engine._state.get("mutable_receipts", {}) == before
    assert manager._registrations() == registration_before
