# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Reviewed origin and interrupted worker generations are distinct lineages."""

import copy
import dataclasses
import json
import multiprocessing
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest
from _control_support import Devlegate, control_fixture, git, invoke
from native_worker_support import run_native_worker
from runtime_helpers import run_test_iteration

from devlegate.execution_result import ExecutionReport, ExecutionReportStore
from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.implementation_transfer import source_resolution_digest
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime import (
    DevlegateError,
    OperatorCommand,
    WorkflowBlockedError,
    WorkspacePreparationBlockedError,
)
from devlegate.transfer_transaction import ReworkTransfer
from devlegate.worker_egress import WorkerClaim, WorkerRunResult
from devlegate.worker_supervisor import _capture_worker_identity


class ProcessLoss(BaseException):
    pass


def completed():
    return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)


def publish_rework(owner, report):
    control = owner.control_worktree
    artifact = control / "reviews" / "T-1" / f"{report.execution_id}.md"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(
        "<!-- devlegate-review-v1\n"
        "ticket: T-1\n"
        f"execution: {report.execution_id}\n"
        f"checkpoint: {report.workspace_head}\n"
        f"control: {report.control_head}\n"
        "disposition: rework\n-->\nKeep both implementation commits.\n"
    )
    git(control, "mv", "kanban/review/T-1.md", "kanban/todo/T-1.md")
    git(control, "add", str(artifact.relative_to(control)))
    git(control, "commit", "-m", "request rework")
    git(control, "push", owner.remote_name, "devlegate/control")


@pytest.fixture
def multi_commit_rework(tmp_path, monkeypatch, request):
    repo, config, _ = control_fixture(tmp_path)
    if getattr(request, "param", None) == "canonical":
        git(repo, "remote", "rename", "origin", "canonical")
        config.write_text(config.read_text() + "REMOTE_NAME=canonical\n")
    parameters = getattr(getattr(request.node, "callspec", None), "params", {})
    changed = parameters.get("changed")
    if getattr(request, "param", None) == "dependency" or changed in {
        "dependency", "removed-dependency", "added-dependency", "renamed-dependency",
    }:
        monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
        dependency = tmp_path / "dependency"
        dependency.mkdir()
        git(dependency, "init", "-b", "main")
        git(dependency, "config", "user.name", "Dependency Test")
        git(dependency, "config", "user.email", "dependency@example.test")
        (dependency / "file").write_text("old dependency\n")
        git(dependency, "add", ".")
        git(dependency, "commit", "-m", "dependency H")
        git(repo, "submodule", "add", str(dependency), "dependency")
        git(repo, "commit", "-am", "product dependency")
        git(repo, "push", "origin", "HEAD:main")
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    for name in ("first.txt", "second.txt"):
        def work(workspace, _prompt, *, filename=name, **_kwargs):
            (workspace.path / filename).write_text(filename + "\n")
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "done", (), (), "Worker detail.\n"),
                None,
            )

        monkeypatch.setattr(owner._workers, "run", work)
        assert run_test_iteration(owner) == 0
        report = ExecutionReportStore(owner.control_worktree).read(
            "T-1", owner._state["execution_id"],
        )
        publish_rework(owner, report)
    return owner, config, report


@pytest.mark.parametrize("cut", ["before-transaction", "insert-rollback", "committed"])
def test_reviewed_advanced_launch_is_one_observable_transaction(
    multi_commit_rework, monkeypatch, cut,
):
    from concurrent.futures import ThreadPoolExecutor

    import devlegate.runtime_store as runtime_store
    from devlegate.worker_attempt import WorkerAttemptState

    owner, config, _reviewed = multi_commit_rework
    (owner.repo / "advanced.txt").write_text("independent product advance\n")
    git(owner.repo, "add", "advanced.txt")
    git(owner.repo, "commit", "-m", "Advance product before reviewed installation")
    git(owner.repo, "push", owner.remote_name, "HEAD:main")
    saved = {}
    inserted = []
    admit = runtime_store.admit_attempt
    commit = runtime_store.SQLiteRuntimeStore._commit
    save = owner._save_state

    def reopen():
        # A concurrent reader opens its own physical SQLite connection while
        # the owner's native INSERT is uncommitted.
        with ThreadPoolExecutor(max_workers=1) as readers:
            return readers.submit(Devlegate, config).result(timeout=10)

    def observe_pending():
        observed = reopen()
        assert observed._state == saved["pending"]
        assert observed._state["phase"] == "agent_pending"
        assert observed._state.get("execution_stage") is None
        assert isinstance(observed._state["transfer_progress"], dict)
        assert observed._state["rework_provenance"]
        assert observed._runtime_store.worker_attempt(
            observed._state["execution_id"],
        ) is None

    def save_launch(phase, **fields):
        if fields.get("worker_admission") is not None:
            saved["pending"] = copy.deepcopy(owner._state)
            observe_pending()
            if cut == "before-transaction":
                raise ProcessLoss()
        save(phase, **fields)

    def insert(connection, worker):
        observe_pending()
        admit(connection, worker)
        inserted.append(worker)
        observe_pending()
        if cut == "insert-rollback":
            raise ProcessLoss()

    def commit_launch(store, connection):
        commit(store, connection)
        if inserted:
            observed = reopen()
            assert observed._state["phase"] == "agent_running"
            assert observed._state["execution_stage"] == "worker-launch"
            assert observed._state["transfer_progress"] is None
            assert observed._state["worker_prompt_sha256"]
            assert observed._state["worker_prompt_directive"] == "rework"
            assert observed._runtime_store.worker_attempt(
                observed._state["execution_id"],
            ) == inserted[0]
            raise ProcessLoss()

    with monkeypatch.context() as patch:
        patch.setattr(owner, "_save_state", save_launch)
        patch.setattr(runtime_store, "admit_attempt", insert)
        patch.setattr(runtime_store.SQLiteRuntimeStore, "_commit", commit_launch)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    restored = reopen()
    if cut == "committed":
        worker = restored._runtime_store.worker_attempt(restored._state["execution_id"])
        assert worker.state == WorkerAttemptState.ADMITTED
        with pytest.raises(DevlegateError, match="unknown"):
            run_test_iteration(restored)
    else:
        observe_pending()
        def unexpected_worker(*_args, **_kwargs):
            pytest.fail("draining precommit continuation must not spawn")

        monkeypatch.setattr(restored._workers, "run", unexpected_worker)
        restored.request_lifecycle("stop", "precommit-drain")
        assert run_test_iteration(restored) == 0
    assert restored._runtime_store.formation(restored._state["execution_id"]) is None
    assert restored._state.get("pending_execution_report") is None


@pytest.mark.parametrize("multi_commit_rework", ["canonical"], indirect=True)
@pytest.mark.parametrize("decoy", [False, True], ids=["absent-origin", "decoy-origin"])
@pytest.mark.parametrize("cut", [False, True], ids=["uninterrupted", "nested-replay"])
def test_advanced_install_uses_admitted_remote_for_relative_dependencies(
    multi_commit_rework, tmp_path, monkeypatch, decoy, cut,
):
    import devlegate.runtime as runtime

    owner, config, reviewed = multi_commit_rework
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    endpoint = Path(git(owner.repo, "remote", "get-url", "canonical").stdout.strip())
    module, inner = (endpoint.parent / name for name in
                     ("canonical-module", "canonical-inner"))
    heads = []
    for location in (inner, module):
        location.mkdir()
        git(location, "init", "-b", "main")
        git(location, "config", "user.name", "Dependency")
        git(location, "config", "user.email", "dependency@example.test")
        (location / "file").write_text(location.name + "\n")
        git(location, "add", ".")
        git(location, "commit", "-m", "independent dependency")
        if location == module:
            git(module, "config", "-f", ".gitmodules", "submodule.inner.path", "inner")
            git(module, "config", "-f", ".gitmodules", "submodule.inner.url",
                "../canonical-inner")
            git(module, "update-index", "--add", "--cacheinfo",
                f"160000,{heads[0]},inner")
            git(module, "add", ".gitmodules")
            git(module, "commit", "-m", "nested relative dependency")
        heads.append(git(location, "rev-parse", "HEAD").stdout.strip())
    if decoy:
        decoy_endpoint = tmp_path / "unauthorized" / "product.git"
        decoy_endpoint.parent.mkdir()
        git(tmp_path, "init", "--bare", str(decoy_endpoint))
        git(owner.repo, "remote", "add", "origin", str(decoy_endpoint))
    publisher = tmp_path / "publisher"
    git(tmp_path, "clone", "-b", "main", str(endpoint), str(publisher))
    git(publisher, "config", "user.name", "Publisher")
    git(publisher, "config", "user.email", "publisher@example.test")
    git(publisher, "config", "-f", ".gitmodules", "submodule.new.path", "new")
    git(publisher, "config", "-f", ".gitmodules", "submodule.new.url",
        "../canonical-module")
    git(publisher, "update-index", "--add", "--cacheinfo", f"160000,{heads[1]},new")
    git(publisher, "add", ".gitmodules")
    git(publisher, "commit", "-m", "advanced product with relative dependencies")
    git(publisher, "push", "origin", "HEAD:main")
    target = git(publisher, "rev-parse", "HEAD").stdout.strip()
    git(owner.repo, "fetch", "--no-recurse-submodules", "canonical", target)
    git(owner.repo, "merge", "--ff-only", target)
    binding = owner._execution_generation_binding()
    path = binding.manager.path
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    identity = [p.stat().st_ino for p in (path, admin)]
    operator_head = git(owner.repo, "rev-parse", "HEAD").stdout.strip()
    operator_index = (owner.repo / ".git/index").read_bytes()
    operator_status = git(owner.repo, "status", "--porcelain=v1").stdout
    operator_modules = (owner.repo / ".gitmodules").read_bytes()
    assert not (owner.repo / "new/file").exists()
    for head in heads:
        assert runtime._git(owner.repo, "cat-file", "-e", f"{head}^{{commit}}",
                            check=False).returncode
    original = runtime._git
    calls = []
    fired = False

    def interrupt(directory, *args, **kwargs):
        nonlocal fired
        calls.append((directory, args))
        result = original(directory, *args, **kwargs)
        if cut and not fired and "read-tree" in args and "-u" in args and (
            f"--work-tree={path / 'new/inner'}" in args
        ):
            fired = True
            raise ProcessLoss()
        return result

    monkeypatch.setattr(runtime, "_git", interrupt)
    launches = []

    def work(workspace, _prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.path == path and workspace.base_head == target
        assert [p.stat().st_ino for p in (path, admin)] == identity
        for relative, location, head in (
            ("new", module, heads[1]), ("new/inner", inner, heads[0]),
        ):
            assert git(path / relative, "rev-parse", "HEAD").stdout.strip() == head
            remote = git(path / relative, "remote", "get-url", "origin").stdout.strip()
            assert remote == str(location)
            assert (path / relative / "file").read_text() == location.name + "\n"
        return completed()

    monkeypatch.setattr(owner._workers, "run", work)
    if cut:
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
        assert fired and not launches
        owner = Devlegate(config)
        monkeypatch.setattr(owner._workers, "run", work)
    assert run_test_iteration(owner) == 0
    assert len(launches) == 1
    assert sum(directory == path and "read-tree" in args and "-u" in args
               for directory, args in calls) == 1
    fetches = [args for _directory, args in calls if "fetch" in args]
    for location, head in ((inner, heads[0]), (module, heads[1])):
        assert any(args[-2:] == (str(location), head) for args in fetches)
    assert not any("unauthorized" in arg for args in fetches for arg in args)
    assert not any(directory == owner.repo and args == ("remote", "get-url", "origin")
                   for directory, args in calls)
    assert git(owner.repo, "rev-parse", "HEAD").stdout.strip() == operator_head
    assert (owner.repo / ".git/index").read_bytes() == operator_index
    assert git(owner.repo, "status", "--porcelain=v1").stdout == operator_status
    assert (owner.repo / ".gitmodules").read_bytes() == operator_modules
    assert not (owner.repo / "new/file").exists()
    assert reviewed in ExecutionReportStore(owner.control_worktree).list("T-1")


@pytest.mark.parametrize("multi_commit_rework", ["dependency"], indirect=True)
@pytest.mark.parametrize("cut", [
    "outer-index", "nested-index", "nested-ref", None,
    "nested-index-exit", "nested-ref-exit", "overlap-reset-exit",
    "remove-outer-index", "removal-exit", "removal-reset-exit",
    "missing-root-exit", "foreign-root-exit",
])
def test_changed_dependency_advanced_rework_replays_exact_attempt(
    multi_commit_rework, monkeypatch, short_state_dir, cut,
):
    import devlegate.runtime as runtime

    owner, config, reviewed = multi_commit_rework
    path = owner._execution_generation_binding().manager.path
    nested = path / "dependency"
    old = git(nested, "rev-parse", "HEAD").stdout.strip()
    product_dependency = owner.repo / "dependency"
    removing = cut in {"remove-outer-index", "removal-exit", "removal-reset-exit"}
    if removing:
        new = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        git(owner.repo, "rm", "-f", "dependency")
    else:
        (product_dependency / "file").write_text("new dependency\n")
        git(product_dependency, "commit", "-am", "dependency C")
        new = git(product_dependency, "rev-parse", "HEAD").stdout.strip()
        git(owner.repo, "add", "dependency")
    target = advance_product(owner.repo)
    # C was created after the source module clone. The implementation must root
    # it independently from the product module, without touching its index.
    product_index = (owner.repo / ".git/index").read_bytes()
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    nested_admin = Path(git(nested, "rev-parse", "--absolute-git-dir").stdout.strip())
    identity = [p.stat().st_ino for p in (path, admin, nested, nested_admin)]
    (admin / "dependency-ignore").write_text("environment/\n")
    environment_owner = path if removing else nested
    git(environment_owner, "config", "core.excludesFile",
        str(admin / "dependency-ignore"))
    (environment_owner / "environment").mkdir()
    (environment_owner / "environment/config").write_bytes(
        b"independent nested bytes\x00",
    )
    original = runtime._git
    fired = False
    effects = []
    native_cut = "nested-index" if cut in {
        "overlap-reset-exit", "missing-root-exit", "foreign-root-exit",
    } else (
        cut.removesuffix("-exit") if cut else None
    )
    if cut == "remove-outer-index":
        native_cut = "outer-index"
    from devlegate.workspace_application import NativeApplication

    original_remove = NativeApplication._remove_empty_dependency

    def interrupt_removal(dependency):
        nonlocal fired
        original_remove(dependency)
        if cut in {"removal-exit", "removal-reset-exit"} and not fired:
            fired = True
            os._exit(79)

    monkeypatch.setattr(NativeApplication, "_remove_empty_dependency",
                        staticmethod(interrupt_removal))

    def interrupt(directory, *args, **kwargs):
        nonlocal fired
        result = original(directory, *args, **kwargs)
        if "read-tree" in args and "-u" in args:
            effects.append(directory)
        hit = ((native_cut == "outer-index" and directory == path
                and "read-tree" in args and "-u" in args)
               or (native_cut == "nested-index" and directory == nested
                   and "read-tree" in args and "-u" in args)
               or (native_cut == "nested-ref" and directory == nested
                   and "update-ref" in args and "HEAD" in args))
        if hit and not fired:
            fired = True
            if cut.endswith("-exit"):
                os._exit(79)
            raise ProcessLoss()
        return result

    monkeypatch.setattr(runtime, "_git", interrupt)
    launches = []

    def work(workspace, _prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.path == path and workspace.base_head == target
        if removing:
            assert not nested.exists()
            assert [p.stat().st_ino for p in (path, admin, nested_admin)] == (
                identity[:2] + identity[3:]
            )
        else:
            assert git(nested, "rev-parse", "HEAD").stdout.strip() == new
            assert (nested / "file").read_text() == "new dependency\n"
            assert [p.stat().st_ino for p in (path, admin, nested, nested_admin)] == (
                identity
            )
        assert (environment_owner / "environment/config").read_bytes() == (
            b"independent nested bytes\x00"
        )
        return completed()

    monkeypatch.setattr(owner._workers, "run", work)
    if cut:
        if cut.endswith("-exit"):
            process = multiprocessing.get_context("fork").Process(
                target=run_test_iteration, args=(owner,),
            )
            process.start()
            try:
                process.join(timeout=30)
                assert process.exitcode == 79
            finally:
                if process.is_alive():
                    process.kill()
                    process.join(timeout=10)
            fired = True
            owner = Devlegate(config)
        else:
            with pytest.raises(ProcessLoss):
                run_test_iteration(owner)
        assert fired and not launches
        attempt = owner._resource_intent()["installation_attempt"]
        admitted = owner._runtime_store.installation_application(attempt)
        assert [(d.path, d.before, d.after) for d in admitted.dependencies] == [
            ("dependency", old, new),
        ]
        if cut in {"missing-root-exit", "foreign-root-exit"}:
            root = f"refs/devlegate/dependencies/{old}"
            assert git(owner.repo, "rev-parse", root).stdout.strip() == old
            if cut == "missing-root-exit":
                git(owner.repo, "update-ref", "-d", root, old)
            else:
                git(owner.repo, "update-ref", root, target, old)
        owner = Devlegate(config)
        monkeypatch.setattr(owner._workers, "run", work)
        if cut == "foreign-root-exit":
            index = (admin / "index").read_bytes()
            with pytest.raises(WorkspacePreparationBlockedError,
                               match="dependency root differs"):
                run_test_iteration(owner)
            assert not launches
            assert (admin / "index").read_bytes() == index
            assert (environment_owner / "environment/config").read_bytes() == (
                b"independent nested bytes\x00"
            )
            assert git(owner.repo, "rev-parse", root).stdout.strip() == target
            assert (owner.repo / ".git/index").read_bytes() == product_index
            return
        if cut in {"overlap-reset-exit", "removal-reset-exit"}:
            from _ipc_support import request

            from devlegate.ipc_server import UnixIPCServer
            from devlegate.ticket_reset import advance
            from tools import ticket_source

            execution = owner._state["execution_id"]
            overlap = path / ".gitmodules" if removing else nested / "file"
            overlap.write_bytes(b"operator material after nested effect\x00")
            nested_index = (nested_admin / "index").read_bytes()
            with pytest.raises(WorkspacePreparationBlockedError,
                               match="raw/index|partial"):
                run_test_iteration(owner)
            assert not launches and not owner._runtime_store.worker_admitted(execution)
            assert (nested_admin / "index").read_bytes() == nested_index
            owner.ensure_hosted_views()
            monkeypatch.setattr(owner, "run_iteration", lambda _intent=None: 0)
            authority = owner._lock()
            stop = threading.Event()
            server = UnixIPCServer(owner, short_state_dir / "dependency.sock")
            server.start()
            thread = threading.Thread(target=owner.serve, args=(stop,),
                                      kwargs={"lock_handle": authority})
            thread.start()
            try:
                response = request(server.path, "discard-dependency-overlap", "reset",
                                   {"ticket_id": "T-1"})
                assert response.ok, response.error
                assert response.result["accepted"]
                assert owner._state["ticket_reset"]["installation_attempt"] == attempt
                assert overlap.read_bytes() == (
                    b"operator material after nested effect\x00"
                )
            finally:
                stop.set()
                owner.wake()
                thread.join(timeout=10)
                server.stop()
                authority.close()
            assert not thread.is_alive()
            disposed = Devlegate(config)
            with disposed._lock():
                advance(disposed)
            assert disposed._state["ticket_reset"]["status"] == "queued"
            assert not path.exists() and not nested_admin.exists()
            assert disposed._runtime_store.installation(attempt)[1:] == (False, False)
            assert not disposed._runtime_store.worker_admitted(execution)
            # Packaging after actual native admin retirement reads independent
            # nested roots, not an outer gitlink or discarded scratch/admin.
            target_source = short_state_dir / "historical-dependency"
            ticket_source.clone_at(owner.repo, target_source, reviewed.workspace_head)
            ticket_source.prepare_submodules(owner.repo, target_source,
                                            reviewed.workspace_head, live=False)
            assert (target_source / "dependency/file").read_text() == "old dependency\n"
            assert (owner.repo / ".git/index").read_bytes() == product_index
            return
    assert run_test_iteration(owner) == 0
    assert len(launches) == 1
    assert effects == ([] if cut and cut.endswith("-exit") else [path, nested])
    assert (owner.repo / ".git/index").read_bytes() == product_index
    for pinned in ((old,) if removing else (old, new)):
        assert git(owner.repo, "rev-parse",
                   f"refs/devlegate/dependencies/{pinned}").stdout.strip() == pinned
    assert reviewed in ExecutionReportStore(owner.control_worktree).list("T-1")


@pytest.mark.parametrize("multi_commit_rework", ["dependency"], indirect=True)
@pytest.mark.parametrize("transition", ["add", "rename", "rename-admin"])
@pytest.mark.parametrize("disposition", ["resume", "reset"])
def test_added_dependency_owner_exit_replay_and_ipc_disposition(
    multi_commit_rework, monkeypatch, short_state_dir, transition, disposition,
):
    from _ipc_support import request

    import devlegate.runtime as runtime
    from devlegate.ipc_server import UnixIPCServer
    from devlegate.ticket_reset import advance

    owner, config, reviewed = multi_commit_rework
    path = owner._execution_generation_binding().manager.path
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    identity = [p.stat().st_ino for p in (path, admin)]
    if transition == "add":
        git(owner.repo, "submodule", "add", "--name", "added",
            str(owner.repo / "dependency"), "new")
    else:
        git(owner.repo, "mv", "dependency", "new")
        if transition == "rename-admin":
            git(owner.repo, "config", "-f", ".gitmodules", "--rename-section",
                "submodule.dependency", "submodule.moved")
    git(owner.repo, "add", ".")
    target = advance_product(owner.repo)
    product_index = (owner.repo / ".git/index").read_bytes()
    original = runtime._git

    def interrupt(directory, *args, **kwargs):
        result = original(directory, *args, **kwargs)
        if ("read-tree" in args and "-u" in args
                and f"--work-tree={path / 'new'}" in args):
            os._exit(79)
        return result

    monkeypatch.setattr(runtime, "_git", interrupt)
    process = multiprocessing.get_context("fork").Process(
        target=run_test_iteration, args=(owner,),
    )
    process.start()
    try:
        process.join(timeout=30)
        assert process.exitcode == 79
    finally:
        if process.is_alive():
            process.kill()
            process.join(timeout=10)
    monkeypatch.setattr(runtime, "_git", original)
    owner = Devlegate(config)
    attempt = owner._resource_intent()["installation_attempt"]
    facts = owner._runtime_store.installation_application(attempt).dependencies
    assert any(fact.effect == "add" and fact.path == "new" for fact in facts)
    assert [p.stat().st_ino for p in (path, admin)] == identity
    launches = []

    def work(workspace, _prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.path == path and workspace.base_head == target
        assert (path / "new/file").read_text() == "old dependency\n"
        if transition != "add":
            assert not (path / "dependency").exists()
        return completed()

    monkeypatch.setattr(owner._workers, "run", work)
    if disposition == "resume":
        assert run_test_iteration(owner) == 0
        assert len(launches) == 1
    else:
        precious = path / "new/file"
        precious.write_bytes(b"operator bytes after admitted effect\x00")
        with pytest.raises(WorkspacePreparationBlockedError, match="raw/index|partial"):
            run_test_iteration(owner)
        owner.ensure_hosted_views()
        monkeypatch.setattr(owner, "run_iteration", lambda _intent=None: 0)
        authority = owner._lock()
        stop = threading.Event()
        server = UnixIPCServer(owner, short_state_dir / "added-dependency.sock")
        server.start()
        thread = threading.Thread(target=owner.serve, args=(stop,),
                                  kwargs={"lock_handle": authority})
        thread.start()
        try:
            response = request(server.path, "discard-added-overlap", "reset",
                               {"ticket_id": "T-1"})
            assert response.ok, response.error
            assert response.result["accepted"]
            assert precious.read_bytes() == b"operator bytes after admitted effect\x00"
        finally:
            stop.set()
            owner.wake()
            thread.join(timeout=10)
            server.stop()
            authority.close()
        assert not thread.is_alive()
        owner = Devlegate(config)
        with owner._lock():
            advance(owner)
        assert owner._state["ticket_reset"]["status"] == "queued"
        assert not path.exists()
        assert not launches
    assert (owner.repo / ".git/index").read_bytes() == product_index
    assert reviewed in ExecutionReportStore(owner.control_worktree).list("T-1")


def advance_product(repo):
    (repo / "advanced.txt").write_text("new product\n")
    git(repo, "add", "advanced.txt")
    git(repo, "commit", "-m", "advance product")
    git(repo, "push", "origin", "HEAD:main")
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def test_advanced_rework_changed_attributes_preserves_cycle_material(
    multi_commit_rework, monkeypatch,
):
    owner, _config, reviewed = multi_commit_rework
    source = owner._execution_generation_binding()
    path = source.manager.path
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    (owner.repo / ".gitattributes").write_text("*.txt text eol=crlf\n")
    git(owner.repo, "add", ".gitattributes")
    target = advance_product(owner.repo)
    # This ignored artifact is absent from every tree and ordinary clean status.
    git(path, "config", "core.excludesFile", str(admin / "local-ignore"))
    (admin / "local-ignore").write_text("environment/\n")
    (path / "environment").mkdir()
    (path / "environment/config").write_bytes(b"operator environment\x00\xff")
    identity = [(p.stat().st_dev, p.stat().st_ino) for p in (path, admin)]
    product_index = (owner.repo / ".git/index").read_bytes()
    launches = []

    def worker(workspace, prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.path == path and workspace.base_head == target
        assert "Keep both implementation commits" in prompt
        assert [(p.stat().st_dev, p.stat().st_ino) for p in (path, admin)] == identity
        for name in ("first.txt", "second.txt"):
            assert (path / name).read_bytes() == (name + "\r\n").encode()
        assert (path / "environment/config").read_bytes() == (
            b"operator environment\x00\xff"
        )
        binding = owner._execution_generation_binding()
        assert binding.installation()[1:] == (True, True)
        assert git(path, "diff-index", "--cached", "HEAD").stdout == ""
        return completed()

    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0
    assert len(launches) == 1
    assert (owner.repo / ".git/index").read_bytes() == product_index
    assert git(owner.repo, "rev-parse",
               f"refs/devlegate/recovery/workspace/T-1/{reviewed.execution_id}"
               ).stdout.strip() == reviewed.workspace_head
    assert reviewed in ExecutionReportStore(owner.control_worktree).list("T-1")


@pytest.mark.parametrize("cut", [
    "unpack", "cache", "conversion", "settled", "overlap-reset",
])
def test_attribute_installation_real_owner_exit_reopens_exact_native_cut(
    multi_commit_rework, monkeypatch, short_state_dir, cut,
):
    """Exit the actual owner without Python unwinding or SQLite/scratch cleanup."""
    import devlegate.runtime as runtime
    from devlegate.runtime_store import SQLiteRuntimeStore

    owner, config, reviewed = multi_commit_rework
    source = owner._execution_generation_binding()
    path = source.manager.path
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    (owner.repo / ".gitattributes").write_text("*.txt text eol=crlf\n")
    git(owner.repo, "add", ".gitattributes")
    advance_product(owner.repo)
    (admin / "local-ignore").write_text("environment/\n")
    git(path, "config", "core.excludesFile", str(admin / "local-ignore"))
    (path / "environment").mkdir()
    (path / "environment/config").write_bytes(b"operator environment\x00\xff")
    identity = [(p.stat().st_dev, p.stat().st_ino) for p in (path, admin)]
    product_index = (owner.repo / ".git/index").read_bytes()
    original_git = runtime._git
    original_record = SQLiteRuntimeStore.record_installation

    def exit_after_git(repo, *args, **kwargs):
        result = original_git(repo, *args, **kwargs)
        if repo == path and (
            (cut in {"unpack", "overlap-reset"}
             and "read-tree" in args and "-u" in args)
            or (cut == "cache" and "update-index" in args)
            or (cut == "conversion" and "restore" in args)
        ):
            os._exit(73)
        return result

    def exit_after_settlement(store, *args, **kwargs):
        original_record(store, *args, **kwargs)
        if cut == "settled" and kwargs.get("settled"):
            os._exit(73)

    def run_owner():
        runtime._git = exit_after_git
        SQLiteRuntimeStore.record_installation = exit_after_settlement
        owner._workers.run = lambda *_a, **_k: os._exit(74)
        run_test_iteration(owner)

    process = multiprocessing.get_context("fork").Process(target=run_owner)
    process.start()
    try:
        process.join(timeout=30)
        assert process.exitcode == 73
    finally:
        if process.is_alive():
            process.kill()
            process.join(timeout=10)
    resumed = Devlegate(config)
    execution = resumed._state["execution_id"]
    attempt = resumed._resource_intent()["installation_attempt"]
    candidate, applied, settled = resumed._runtime_store.installation(attempt)
    assert settled == (cut == "settled")
    assert applied == settled
    assert candidate and execution != reviewed.execution_id
    assert not resumed._runtime_store.worker_admitted(execution)
    if cut != "settled":
        assert git(path, "rev-parse", "HEAD").stdout.strip() == reviewed.workspace_head
    if cut == "overlap-reset":
        from _ipc_support import request

        from devlegate.ipc_server import UnixIPCServer
        from devlegate.ticket_reset import advance

        (path / "first.txt").write_bytes(b"operator material after lost owner\x00\xff")
        index = (admin / "index").read_bytes()
        monkeypatch.setattr(resumed._workers, "run",
                            lambda *_a, **_k: pytest.fail("overlap launch"))
        with pytest.raises(WorkspacePreparationBlockedError, match="raw/index|partial"):
            run_test_iteration(resumed)
        assert (admin / "index").read_bytes() == index
        assert (path / "first.txt").read_bytes() == (
            b"operator material after lost owner\x00\xff"
        )
        assert not resumed._runtime_store.worker_admitted(execution)
        # Actual socket admission crosses into the serialized owner. Admission
        # is deliberately separated from explicit retirement, so the HOLD's raw
        # material is still observable until the authorized disposition runs.
        resumed.ensure_hosted_views()
        monkeypatch.setattr(resumed, "run_iteration", lambda _intent=None: 0)
        authority = resumed._lock()
        stop = threading.Event()
        server = UnixIPCServer(resumed, short_state_dir / "application.sock")
        server.start()
        thread = threading.Thread(target=resumed.serve, args=(stop,),
                                  kwargs={"lock_handle": authority})
        thread.start()
        try:
            response = request(server.path, "discard-attribute-overlap", "reset",
                               {"ticket_id": "T-1"})
            assert response.ok, response.error
            assert response.result["accepted"]
            assert resumed._state["ticket_reset"]["installation_attempt"] == attempt
            assert (admin / "index").read_bytes() == index
            assert path.exists()
        finally:
            stop.set()
            resumed.wake()
            thread.join(timeout=10)
            server.stop()
            authority.close()
        assert not thread.is_alive()
        disposed = Devlegate(config)
        with disposed._lock():
            advance(disposed)
        assert disposed._state["ticket_reset"]["status"] == "queued"
        assert not path.exists()
        assert disposed._runtime_store.installation(attempt) == (
            candidate, False, False,
        )
        for identity_execution, head in (
            (reviewed.execution_id, reviewed.workspace_head), (execution, candidate),
        ):
            assert git(owner.repo, "rev-parse",
                       f"refs/devlegate/executions/T-1/{identity_execution}"
                       ).stdout.strip() == head
        assert (owner.repo / ".git/index").read_bytes() == product_index
        return
    calls, launches = [], []

    def observe(repo, *args, **kwargs):
        calls.append(args)
        return original_git(repo, *args, **kwargs)

    def worker(workspace, _prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.path == path
        for name in ("first.txt", "second.txt"):
            assert (path / name).read_bytes() == (name + "\r\n").encode()
        assert [(p.stat().st_dev, p.stat().st_ino) for p in (path, admin)] == identity
        assert (path / "environment/config").read_bytes() == (
            b"operator environment\x00\xff"
        )
        return completed()

    monkeypatch.setattr(runtime, "_git", observe)
    monkeypatch.setattr(resumed._workers, "run", worker)
    assert run_test_iteration(resumed) == 0
    assert launches == [execution]
    assert not any("read-tree" in args and "-u" in args for args in calls)
    assert any("restore" in args for args in calls) == (cut in {"unpack", "cache"})
    assert resumed._runtime_store.installation(attempt) == (candidate, True, True)
    assert (owner.repo / ".git/index").read_bytes() == product_index
    assert git(owner.repo, "rev-parse",
               f"refs/devlegate/recovery/workspace/T-1/{reviewed.execution_id}"
               ).stdout.strip() == reviewed.workspace_head
    again = Devlegate(config)
    monkeypatch.setattr(again._workers, "run",
                        lambda *_a, **_k: pytest.fail("duplicate"))
    assert run_test_iteration(again) == 0


@pytest.mark.parametrize("cut", [
    "reserve-before", "reserve-after", "release-before", "release-after",
    "rename-before", "rename-after", "partial-removal", "remove-after",
    "ack-before", "ack-after", "reserve-uncommitted", "release-uncommitted",
    "ack-uncommitted",
])
def test_scratch_real_owner_exit_reopens_exact_cleanup(
    multi_commit_rework, monkeypatch, cut,
):
    """Native Git/SQLite and real process loss around scratch custody and effects."""
    from dataclasses import replace

    from devlegate import implementation_transfer, runtime
    from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore
    from devlegate.transfer_scratch import ScratchDisposition

    owner, config, reviewed = multi_commit_rework
    source = owner._execution_generation_binding()
    path = source.manager.path
    identities = path.stat().st_ino, (path / ".git").read_bytes()
    advance_product(owner.repo)
    index = (owner.repo / ".git/index").read_bytes()
    record = SQLiteRuntimeStore.record_transfer_scratch
    rename, remove = Path.rename, implementation_transfer.shutil.rmtree

    def transition(store, scratch, **kwargs):
        boundary = {
            ScratchDisposition.OPEN: "reserve",
            ScratchDisposition.REMOVE: "release",
            ScratchDisposition.REMOVED: "ack",
        }[scratch.disposition]
        if cut == boundary + "-before":
            os._exit(73)
        if cut == boundary + "-uncommitted":
            store._commit = lambda _connection: os._exit(73)
        record(store, scratch, **kwargs)
        if cut == boundary + "-after":
            os._exit(73)

    def renamed(directory, target):
        if directory.parent.name == "transfers":
            if cut == "rename-before":
                os._exit(73)
            result = rename(directory, target)
            if cut == "rename-after":
                os._exit(73)
            return result
        return rename(directory, target)

    def removed(directory, *args, **kwargs):
        directory = Path(directory)
        if (directory.parent.name == "transfers"
                and directory.name.endswith(".released")):
            if cut == "partial-removal":
                remove(next(directory.glob("candidate-*")))
                os._exit(73)
            result = remove(directory, *args, **kwargs)
            if cut == "remove-after":
                os._exit(73)
            return result
        return remove(directory, *args, **kwargs)

    def child():
        SQLiteRuntimeStore.record_transfer_scratch = transition
        Path.rename = renamed
        implementation_transfer.shutil.rmtree = removed
        owner._workers.run = lambda *_a, **_k: os._exit(74)
        run_test_iteration(owner)

    process = multiprocessing.get_context("fork").Process(target=child)
    process.start()
    try:
        process.join(timeout=30)
        assert process.exitcode == 73
    finally:
        if process.is_alive():
            process.kill()
            process.join(timeout=10)
    resumed = Devlegate(config)
    attempt = resumed._resource_intent()["installation_attempt"]
    execution = resumed._state["execution_id"]
    assert not resumed._runtime_store.worker_admitted(execution)
    if not cut.startswith("reserve"):
        assert resumed._runtime_store.installation(attempt)[1:] == (True, True)
        # Source lineage is already proved by installation, independently of
        # whether scratch removal has even been admitted.
        resumed._execution_generation_binding().require_unlaunched_install()
    launches, calls = [], []
    original_git = runtime._git

    def observed(repo, *args, **kwargs):
        calls.append(args)
        return original_git(repo, *args, **kwargs)

    def work(workspace, _prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.path == path
        assert (path.stat().st_ino, (path / ".git").read_bytes()) == identities
        return completed()

    monkeypatch.setattr(runtime, "_git", observed)
    monkeypatch.setattr(resumed._workers, "run", work)
    assert run_test_iteration(resumed) == 0
    assert launches == [execution]
    scratch = resumed._runtime_store.transfer_scratch(attempt)
    assert scratch.disposition == ScratchDisposition.REMOVED
    root = resumed.execution_worktree_root / "transfers"
    assert not (root / scratch.storage).exists()
    assert not (root / (scratch.storage + ".released")).exists()
    assert not list(root.glob("*.json"))
    if not cut.startswith("reserve"):
        assert not any("cherry-pick" in args or ("read-tree" in args and "-u" in args)
                       for args in calls)
    if cut in {"reserve-before", "reserve-uncommitted"}:
        # Unpublished pools remain unknown; no discovery or adopted deletion.
        assert len(list(root.iterdir())) == 1
    else:
        assert not list(root.iterdir())
    assert (owner.repo / ".git/index").read_bytes() == index
    assert git(owner.repo, "rev-parse", source.intent["ref"]).stdout.strip()
    assert git(owner.repo, "rev-parse",
               f"refs/devlegate/recovery/workspace/T-1/{reviewed.execution_id}"
               ).stdout.strip() == reviewed.workspace_head
    with pytest.raises(RuntimeStoreError, match="scratch release"):
        resumed._runtime_store.record_transfer_scratch(
            replace(scratch, disposition=ScratchDisposition.OPEN),
            expected_revision=resumed._runtime_store.observe()[1],
        )
    again = Devlegate(config)
    monkeypatch.setattr(again._workers, "run",
                        lambda *_a, **_k: pytest.fail("duplicate"))
    assert run_test_iteration(again) == 0


@pytest.mark.parametrize(("advanced", "changed"), [
    pytest.param(advanced, changed, id=f"{base}-{changed}")
    for advanced, base, changes in [
        # Without product movement, "resolved" is the same edit as True;
        # material installation and conflict resolution need an advanced base.
        (False, "same-base", [False, True, "net-zero"]),
        (True, "advanced-base", [False, True, "net-zero", "resolved", "attributes",
                                "dependency", "removed-dependency",
                                "added-dependency", "renamed-dependency"]),
    ]
    for changed in changes
])
def test_reviewed_route_effect_measurement(
    multi_commit_rework, monkeypatch, changed, advanced,
):
    """Count actual owner commands and SQLite statements for a reviewed attempt."""
    from devlegate import runtime, runtime_store
    from devlegate.runtime_store import SQLiteRuntimeStore

    owner, _config, report = multi_commit_rework
    original_binding = owner._execution_generation_binding()
    if advanced:
        if changed == "dependency":
            dependency = owner.repo / "dependency"
            (dependency / "file").write_text("new dependency\n")
            git(dependency, "commit", "-am", "dependency C")
            git(owner.repo, "add", "dependency")
        elif changed == "removed-dependency":
            git(owner.repo, "rm", "-f", "dependency")
        elif changed == "added-dependency":
            git(owner.repo, "submodule", "add", "--name", "added",
                str(owner.repo / "dependency"), "new")
            git(owner.repo, "add", ".")
        elif changed == "renamed-dependency":
            git(owner.repo, "mv", "dependency", "new")
            git(owner.repo, "add", ".")
        if changed == "attributes":
            (owner.repo / ".gitattributes").write_text("*.txt text eol=crlf\n")
            git(owner.repo, "add", ".gitattributes")
        if changed == "resolved":
            (owner.repo / "first.txt").write_text("conflicting product\n")
            git(owner.repo, "add", "first.txt")
        advance_product(owner.repo)
    commands, statements = [], []
    sql_calls, setup_pragmas, changes = Counter(), [], []
    connections = []
    validations = []
    predicates, fsyncs = Counter(), Counter()
    phases = {}

    def phase():
        frame = sys._getframe(1)
        stack = []
        while frame is not None:
            stack.append((frame.f_globals.get("__name__", ""), frame.f_code.co_name))
            frame = frame.f_back
        if any(name == "install_transfer" for _, name in stack):
            return "installation"
        if ("devlegate.implementation_transfer", "release") in stack:
            return "release"
        if any(mod == "devlegate.abandonment_refs" for mod, _ in stack):
            return "retention"
        if any(mod == "devlegate.implementation_transfer" or name in {
            "transfer_fact", "record_transfer_fact",
        } for mod, name in stack):
            return "computation_and_source_proof"
        if ("devlegate.transfer_transaction", "_prepare") in stack:
            return "handoff_and_import"
        if any(mod.startswith("devlegate.") and name in {
            "run_iteration", "_run_iteration_body", "__init__",
            "_admit_operator_command",
        } for mod, name in stack):
            return "lifecycle"
        return "test_observation"

    def metric(group, key, amount=1):
        phases.setdefault(group, Counter())[key] += amount
    original_git = runtime._git
    original_connect = SQLiteRuntimeStore._connect
    original_sqlite_connect = runtime_store.sqlite3.connect
    original_validate = SQLiteRuntimeStore._validate_schema
    original_fsync = os.fsync
    original_scandir, original_link = os.scandir, os.link
    scans, publications = [], []

    def boundary():
        frame = sys._getframe(2)
        callers = []
        while frame is not None:
            module = frame.f_globals.get("__name__", "")
            if module.startswith("devlegate."):
                callers.append(f"{module.removeprefix('devlegate.')}:{frame.f_code.co_name}")
            frame = frame.f_back
        return " <- ".join(callers[:4])

    def fsync(descriptor):
        fsyncs[boundary()] += 1
        metric(phase(), "python_fsync")
        return original_fsync(descriptor)

    def scandir(path):
        scans.append(phase())
        metric(phase(), "python_scandir")
        return original_scandir(path)

    def link(source, target, **kwargs):
        if Path(target).is_relative_to(owner.execution_worktree_root):
            publications.append(str(Path(target).relative_to(owner.execution_worktree_root)))
            metric(phase(), "worker_file_publication")
        return original_link(source, target, **kwargs)

    class MeasuredConnection(runtime_store.sqlite3.Connection):
        traced = False

        def execute(self, sql, *args, **kwargs):
            sql_calls[sql.split()[0]] += 1
            metric(phase(), "execute_" + sql.split()[0])
            if not self.traced and sql.startswith("PRAGMA"):
                setup_pragmas.append(sql)
            return super().execute(sql, *args, **kwargs)

        def close(self):
            changes.append(self.total_changes)
            metric(getattr(self, "phase", phase()), "row_changes", self.total_changes)
            return super().close()

    def sqlite_connect(*args, **kwargs):
        return original_sqlite_connect(*args, **kwargs, factory=MeasuredConnection)

    def validate(connection):
        validations.append(True)
        metric(phase(), "schema_validations")
        return original_validate(connection)

    def observed_git(repo, *args, **kwargs):
        commands.append(args)
        location = ("product" if repo == owner.repo else "control"
                    if repo == owner.control_worktree else "workspace")
        predicates[(location, args, boundary())] += 1
        metric(phase(), "git_" + effect(args))
        started = time.monotonic()
        result = original_git(repo, *args, **kwargs)
        metric(phase(), "git_seconds", time.monotonic() - started)
        return result

    def connected(store, *args, **kwargs):
        connection = original_connect(store, *args, **kwargs)
        connections.append(kwargs["read_only"])
        connection.phase = phase()
        metric(connection.phase, "readonly" if kwargs["read_only"] else "writable")
        connection.traced = True
        def trace(sql):
            statements.append(sql.split()[0])
            metric(connection.phase, "trace_" + sql.split()[0])
        connection.set_trace_callback(trace)
        return connection

    root = owner.execution_worktree_root
    before = {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}
    monkeypatch.setattr(runtime, "_git", observed_git)
    monkeypatch.setattr(SQLiteRuntimeStore, "_connect", connected)
    monkeypatch.setattr(runtime_store.sqlite3, "connect", sqlite_connect)
    monkeypatch.setattr(SQLiteRuntimeStore, "_validate_schema", staticmethod(validate))
    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(os, "link", link)

    def work(workspace, *_args, **_kwargs):
        if changed == "dependency":
            assert (workspace.path / "dependency/file").read_text() == (
                "new dependency\n"
            )
        elif changed == "removed-dependency":
            assert not (workspace.path / "dependency").exists()
        elif changed in {"added-dependency", "renamed-dependency"}:
            assert (workspace.path / "new/file").read_text() == "old dependency\n"
        elif changed == "attributes":
            for name in ("first.txt", "second.txt"):
                assert (workspace.path / name).read_bytes() == (name + "\r\n").encode()
        elif changed == "net-zero":
            (workspace.path / "first.txt").unlink()
            git(workspace.path, "add", "-u", "first.txt")
            (workspace.path / "second.txt").unlink()
        elif changed:
            (workspace.path / "third.txt").write_text("third contribution\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", work)
    def effect(args):
        if "ls-remote" in args:
            return "remote_read"
        if "push" in args:
            return "remote_write"
        if "hash-object" in args:
            return "local_mutation" if "-w" in args else "local_read"
        if "config" in args and any(
            arg in {"core.bare", "core.worktree"} for arg in args[-2:-1]
        ):
            return "local_mutation"
        if any(arg in {"fetch", "add", "commit", "update-ref", "checkout", "reset",
                       "merge", "read-tree", "write-tree", "commit-tree", "update",
                       "remove", "init", "cherry-pick", "update-index", "restore"}
               for arg in args):
            return "local_mutation"
        return "local_read"

    started = time.monotonic()
    if advanced and changed == "resolved":
        with pytest.raises(WorkspacePreparationBlockedError, match="source resolution"):
            run_test_iteration(owner)
        conflict = owner._state["transfer_progress"]["conflict"]
        candidate = Path(conflict["path"])
        (candidate / "first.txt").write_text("explicit resolution\n")
        with owner._lock():
            owner._admit_operator_command(OperatorCommand(
                request_id="measure-resolution", method="reconcile-resolve",
                fingerprint="measure-resolution", ticket_id="T-1", onto=str(candidate),
                plan_digest=source_resolution_digest(candidate),
            ))
    assert run_test_iteration(owner) == 0
    elapsed = time.monotonic() - started
    route_scans, route_publications = len(scans), list(publications)
    after = {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}
    current = ExecutionReportStore(owner.control_worktree).read(
        "T-1", owner._state["execution_id"],
    )
    assert current.execution_id != report.execution_id
    binding = owner._execution_generation_binding()
    assert binding.intent["generation"] == original_binding.intent["generation"]
    assert binding.manager.path == original_binding.manager.path
    if not advanced:
        assert (current.workspace_head != report.workspace_head) == bool(changed)
        assert not any("worktree" in args and any(
            op in args for op in ("add", "remove")) for args in commands)
        assert not any("checkout" in args or "reset" in args
                       or ("submodule" in args and "update" in args)
                       for args in commands)
        ref_updates = [args for args in commands if "update-ref" in args]
        assert len(ref_updates) == int(bool(changed))
        if changed:
            assert ref_updates[0] == (
                "update-ref", "--no-deref", binding.intent["ref"],
                current.code_base_head, report.workspace_head,
            )
        if changed != "net-zero":
            assert git(binding.manager.path, "show", "-s", "--format=%P",
                       current.workspace_head).stdout.strip() == current.code_base_head
        assert not any("recovery/" in arg for args in commands for arg in args)
        assert not any(path.startswith("transfers/") or "/pins/" in path
                       for path in after - before)
    if changed == "net-zero":
        assert current.workspace_head == current.code_base_head
        assert not any(args[0] == "commit" and "(completed)" not in args[-1]
                       for args in commands)
        assert not any(args[0] == "push" and any(
            "candidate/" in arg for arg in args) for args in commands)
    measurement = {"advanced": advanced, "changed": changed,
           "elapsed": elapsed, "git": len(commands),
           "git_effects": dict(Counter(effect(args) for args in commands)),
           "git_arguments": {kind: list(Counter(
               args for args in commands if effect(args) == kind
           ).items()) for kind in (
               "remote_read", "remote_write", "local_mutation", "local_read",
           )},
           "repeated_predicates": [(*predicate, count)
                                   for predicate, count in predicates.items()
                                   if count > 1],
           "python_fsync": dict(fsyncs),
           "worktree": list(Counter(
               args for args in commands if "worktree" in args).items()),
           "refs": list(Counter(
               args for args in commands if "update-ref" in args).items()),
           "metadata_added": sorted(after - before),
            "metadata_removed": sorted(before - after),
            "python_scandir": route_scans,
            "worker_file_publications": route_publications,
            "sqlite_trace": dict(Counter(statements)),
            "sqlite_execute": dict(sql_calls),
            "sqlite_connections": dict(Counter(connections)),
            "sqlite_schema_validations": len(validations),
            "sqlite_setup_pragmas_before_trace": dict(Counter(setup_pragmas)),
             "sqlite_total_row_changes_including_triggers": sum(changes)}
    print(measurement)
    print("summary", {key: measurement[key] for key in (
        "advanced", "changed", "elapsed", "git", "git_effects", "sqlite_trace",
        "sqlite_execute", "sqlite_connections", "sqlite_schema_validations",
        "sqlite_total_row_changes_including_triggers",
    )}, "python_fsync", sum(fsyncs.values()), "python_scandir", route_scans,
          "worker_file_publications", route_publications)
    print("transfer_phases", advanced, changed, phases)
    for group, metrics in phases.items():
        print("phase_summary", advanced, changed, group, dict(metrics))
    for kind in ("remote_read", "remote_write", "local_mutation"):
        for arguments, count in measurement["git_arguments"][kind]:
            print("effect", advanced, changed, kind, count, arguments)

    # Keep warm-state process startup and one idle cleanup pass outside the
    # continuation sample. These do not launch another execution.
    for separate_phase in ("startup", "background"):
        git_start, sql_start = len(commands), len(statements)
        connection_start, validation_start = len(connections), len(validations)
        rows_start, fsync_start = sum(changes), sum(fsyncs.values())
        scans_start, publications_start = len(scans), len(publications)
        started = time.monotonic()
        if separate_phase == "startup":
            restarted = Devlegate(_config)
        else:
            with restarted._lock():
                restarted._reconcile_workspace_backlog()
        print("separate", separate_phase, advanced, changed, {
            "elapsed": time.monotonic() - started,
            "git": len(commands) - git_start,
            "git_effects": dict(Counter(effect(args)
                                        for args in commands[git_start:])),
            "sqlite_connections": dict(Counter(connections[connection_start:])),
            "sqlite_schema_validations": len(validations) - validation_start,
            "sqlite_trace": dict(Counter(statements[sql_start:])),
            "sqlite_total_row_changes_including_triggers": sum(changes) - rows_start,
            "python_fsync": sum(fsyncs.values()) - fsync_start,
            "python_scandir": len(scans) - scans_start,
            "worker_file_publications": len(publications) - publications_start,
        })


def test_closed_admission_keeps_advanced_installation_and_exact_real_retry(
    multi_commit_rework, monkeypatch, tmp_path,
):
    from devlegate.worker_attempt import WorkerAttemptState
    from devlegate.worker_supervisor import WorkerSupervisor

    owner, config, prior = multi_commit_rework
    target = advance_product(owner.repo)
    original_admit = ResourceBinding.prepare_worker_admission
    starts = []

    def admission(binding, start, launch_id, launch):
        assert binding.is_unlaunched_transfer()
        binding.require_unlaunched_install()
        starts.append(start)
        return original_admit(binding, start, launch_id, launch)

    def closed(*args, **kwargs):
        owner._workers.begin_drain()
        return WorkerSupervisor.run(owner._workers, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ResourceBinding, "prepare_worker_admission", admission)
        patch.setattr(owner._workers, "run", closed)
        assert run_test_iteration(owner) == 0
    binding = owner._execution_generation_binding()
    first = binding.worker_attempt()
    assert first.state == WorkerAttemptState.CLOSED
    assert first.start == starts[0] != target
    assert not binding.is_unlaunched_transfer()
    with pytest.raises(ExecutionWorkspaceError, match="launch absence is unproved"):
        binding.require_unlaunched_install()
    assert owner._runtime_store.formation(first.execution_id) is None
    worker = tmp_path / "advanced-reporting-worker"
    launches = tmp_path / "advanced-launches"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json,pathlib,sys,time\n"
        "assert sys.stdin.read()\n"
        f"with pathlib.Path({str(launches)!r}).open('a') as log:\n"
        "    log.write('launch\\n')\n"
        "pathlib.Path('third.txt').write_text('real advanced retry\\n')\n"
        "time.sleep(.1)\n"
        "print(json.dumps({'type':'tool_use','part':{'type':'tool',"
        "'tool':'devlegate_report','state':{'status':'completed','input':{"
        "'outcome':'completed','summary':'advanced retry','remaining':[],"
        "'questions':[]}}}}))\n",
    )
    worker.chmod(0o700)
    restarted = Devlegate(config)
    restarted._workers.adapter = dataclasses.replace(
        restarted._workers.adapter, opencode_bin=str(worker),
    )
    assert run_test_iteration(restarted) == 0
    final = restarted._execution_generation_binding().worker_attempt()
    assert final.execution_id == first.execution_id
    assert final.attempt == 2 and final.launch_id != first.launch_id
    assert final.start == first.start
    assert final.state == WorkerAttemptState.RETIRED
    assert launches.read_text() == "launch\n"
    report = ExecutionReportStore(restarted.control_worktree).read(
        "T-1", final.execution_id,
    )
    assert report.resource_generation == prior.resource_generation
    assert report.code_base_head == target
    assert restarted._runtime_store.formation(final.execution_id).start == first.start


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize("advanced", [False, True], ids=["same-base", "advanced-base"])
def test_real_reviewed_worker_preserves_workspace_and_submodule(
    tmp_path, monkeypatch, changed, advanced,
):
    from devlegate import runtime

    repo, config, _state = control_fixture(tmp_path)
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    dependency = tmp_path / "dependency"
    dependency.mkdir()
    git(dependency, "init")
    git(dependency, "config", "user.name", "Test")
    git(dependency, "config", "user.email", "test@example.test")
    (dependency / "content.txt").write_text("dependency\n")
    (dependency / ".gitignore").write_text("ignored-cache\n")
    git(dependency, "add", ".")
    git(dependency, "commit", "-m", "dependency")
    git(repo, "submodule", "add", str(dependency), "dependency")
    (repo / ".gitignore").write_text("ignored-cache\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "product with dependency")
    git(repo, "push", "origin", "HEAD:main")
    worker = tmp_path / "worker.py"
    observed = tmp_path / "observed.json"
    worker.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, subprocess, sys\n"
        "root = pathlib.Path(sys.argv[sys.argv.index('--dir') + 1])\n"
        "prompt = sys.stdin.read()\n"
        "implementation = root / 'implementation.txt'\n"
        "if implementation.exists():\n"
        "    assert 'Keep both implementation commits.' in prompt\n"
        "    assert (root / 'ignored-cache').read_text() == 'retain me'\n"
        "    assert (root / 'dependency/ignored-cache').read_text() == (\n"
        "        'submodule cache')\n"
        f"    pathlib.Path({str(observed)!r}).write_text(json.dumps({{\n"
        "        'inode': root.stat().st_ino,\n"
        "        'submodule_inode': (root / 'dependency/content.txt').stat().st_ino,\n"
        "        'head': subprocess.check_output(['git', 'rev-parse', 'HEAD'],\n"
        "             cwd=root, text=True).strip()}))\n"
        f"    if {changed!r}: implementation.write_text('reworked\\n')\n"
        "else: implementation.write_text('original\\n')\n"
        "print(json.dumps({'type': 'tool_use', 'part': {'type': 'tool',\n"
        " 'tool': 'devlegate_report', 'state': {'status': 'completed',\n"
        " 'input': {'outcome': 'completed', 'summary': 'implemented',\n"
        " 'remaining': [], 'questions': []}}}}), flush=True)\n"
    )
    worker.chmod(0o755)
    config.write_text(config.read_text().replace("OPENCODE_BIN=true",
                                                f"OPENCODE_BIN={worker}"))
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    assert run_test_iteration(owner) == 0
    first = owner._published_report(owner._state["execution_id"])[1]
    path = Path(first.execution_path)
    inode = path.stat().st_ino
    submodule_inode = (path / "dependency/content.txt").stat().st_ino
    (path / "ignored-cache").write_text("retain me")
    (path / "dependency/ignored-cache").write_text("submodule cache")
    original = owner._execution_generation_binding()
    original.require_worker_retirement()
    git(path, "config", "submodule.recurse", "true")
    publish_rework(owner, first)
    if advanced:
        advance_product(repo)
    commands = []
    original_git = runtime._git

    def observed_git(repo, *args, **kwargs):
        commands.append(args)
        return original_git(repo, *args, **kwargs)

    monkeypatch.setattr(runtime, "_git", observed_git)
    assert run_test_iteration(owner) == 0
    start = owner._execution_generation_binding().worker_attempt().start
    assert json.loads(observed.read_text()) == {
        "inode": inode, "submodule_inode": submodule_inode,
        "head": start,
    }
    second = owner._published_report(owner._state["execution_id"])[1]
    assert second.execution_id != first.execution_id
    assert (second.workspace_head != first.workspace_head) == (changed or advanced)
    source = owner._runtime_store.execution_source(second.execution_id)
    assert source.candidate_execution == (
        second.execution_id if changed or advanced else first.execution_id
    )
    if not changed and not advanced:
        assert source.validation_execution == first.execution_id
    assert owner._execution_generation_binding().intent["predecessor_execution"] == (
        first.execution_id
    )
    second_binding = owner._execution_generation_binding()
    second_binding.require_worker_retirement()
    assert second_binding.intent["execution_id"] != original.intent["execution_id"]
    assert second.resource_generation == first.resource_generation
    assert second.execution_path == first.execution_path
    assert second.execution_branch == first.execution_branch
    publish_rework(owner, second)
    assert run_test_iteration(owner) == 0
    third = owner._published_report(owner._state["execution_id"])[1]
    assert third.execution_id not in {first.execution_id, second.execution_id}
    assert third.workspace_head == second.workspace_head
    assert third.resource_generation == first.resource_generation
    assert third.execution_path == first.execution_path
    assert path.stat().st_ino == inode
    owner._execution_generation_binding().require_worker_retirement()
    with owner._runtime_store._connect(read_only=True) as connection:
        for table in ("resource_intent", "resource_custody"):
            count = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
            assert count == (1,)
        assert connection.execute(
            "SELECT role FROM resource_custody",
        ).fetchone() == ("current",)
        assert connection.execute("SELECT count(*) FROM execution").fetchone() == (3,)
        assert connection.execute(
            "SELECT count(*) FROM worker_attempt",
        ).fetchone() == (3,)
        assert connection.execute(
            "SELECT count(*) FROM report_publication",
        ).fetchone() == (3,)
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'resource_admission'",
        ).fetchone() is None
    assert not any("worktree" in args and any(op in args for op in ("add", "remove"))
                   for args in commands)
    assert not any(("checkout" in args and "--detach" not in args) or "reset" in args
                    or ("submodule" in args and "update" in args) for args in commands)
    if not advanced:
        assert len([args for args in commands if "update-ref" in args]) == int(changed)
    assert git(path, "show", "-s", "--format=%P",
               third.workspace_head).stdout.strip() == third.code_base_head
    if not advanced:
        assert not any("recovery/" in arg for args in commands for arg in args)
    control = owner.control_worktree
    git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
    git(control, "commit", "-m", "accept exact reviewed implementation")
    git(control, "push", "origin", "devlegate/control")
    assert run_test_iteration(owner) == 0
    assert (control / "kanban/done/T-1.md").is_file()
    assert git(repo, "ls-remote", "origin", "refs/heads/main").stdout.split()[0] == (
        third.workspace_head
    )
    assert not path.exists()


def test_settled_rework_reopens_without_physical_handoff_files(multi_commit_rework):
    owner, config, report = multi_commit_rework
    retained = [
        owner._runtime_store.disposition(publication.execution_id)
        for publication in owner._runtime_store.live_publications("T-1")
    ]
    assert any(
        item is not None and item.disposition == "rework" for item in retained
    )
    with owner._lock():
        current = owner._execution_generation_binding()
        assert "prior_remote" not in current.intent
        assert current.custody()[0] == "current"
    restarted = Devlegate(config)
    with restarted._lock():
        binding = restarted._execution_generation_binding()
        workspace = binding.require_local(clean=True, read_only=True)
        assert workspace.head == report.workspace_head
        source = restarted._runtime_store.execution_source(report.execution_id)
        candidate = restarted._runtime_store.candidate(source.candidate_execution)
        assert candidate.confirmed and candidate.checkpoint == report.workspace_head
        assert not binding.intent.get("transfer_origin")
        assert binding.intent.get("predecessor_execution")
        assert binding.store(binding.manager).worker_admitted(
            binding.intent["execution_id"],
        )
        worker = binding.worker_attempt()
        assert not binding.is_unlaunched_transfer()
        with pytest.raises(ExecutionWorkspaceError, match="launch absence"):
            binding.require_unlaunched_install()
        assert binding.worker_attempt() == worker


def test_same_base_retained_rework_keeps_independent_worker_start(
    multi_commit_rework, monkeypatch,
):
    owner, _config, rework_report = multi_commit_rework
    repo = owner.repo
    base = git(repo, "rev-parse", "HEAD").stdout.strip()
    assert rework_report.code_base_head == base
    start = rework_report.workspace_head
    assert start != base

    before_reports = ExecutionReportStore(owner.control_worktree).list("T-1")
    calls = []

    def work(workspace, _prompt, **_kwargs):
        calls.append(workspace.head)
        (workspace.path / "third.txt").write_text("retained rework\n")
        (repo / "operator-edit.txt").write_text("temporary drift\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", work)
    assert run_test_iteration(owner) == 1
    assert calls == [start]
    reconciliation = owner._state["reconciliation"]
    assert reconciliation["original_base"] == base
    assert reconciliation["worker_checkpoint"] != start
    reports = ExecutionReportStore(owner.control_worktree).list("T-1")
    assert len(reports) == len(before_reports)
    current = ExecutionReport.from_dict(reconciliation["execution_report"])
    checkpoint = current.workspace_head
    assert checkpoint != start
    assert reconciliation["worker_checkpoint"] == checkpoint
    binding = ResourceBinding.for_execution(
        owner.recovery_workspace_manager("T-1"), reconciliation["execution_id"]
    )
    assert binding.worker_attempt().start == start
    binding.require_checkpoint_result(checkpoint, before=start)

    (repo / "operator-edit.txt").unlink()
    assert run_test_iteration(owner) == 0
    assert calls == [start]
    settled = owner._execution_generation_binding()
    assert settled.worker_attempt().attempt == 1
    assert owner._runtime_store.formation(current.execution_id).stage == "completed"
    assert owner._state["reconciliation"]["status"] == "resolved"
    review = owner.control_worktree / "kanban/review/T-1.md"
    assert review.is_file()
    published = ExecutionReportStore(owner.control_worktree).list("T-1")
    assert len(published) == len(reports) + 1
    settled_report = ExecutionReportStore(owner.control_worktree).read(
        "T-1", current.execution_id
    )
    assert settled_report.workspace_head == checkpoint
    assert git(
        repo, "ls-remote", "origin", settled_report.publication_ref,
    ).stdout.split()[0] == checkpoint


@pytest.mark.parametrize("boundary", [
    "candidate", "cas", "cas-reset", "publication", "remote", "control",
    "generation", "incorporated", "supersede", "chain",
])
def test_published_active_transfer_replay(multi_commit_rework, monkeypatch, boundary):
    from devlegate import runtime
    from devlegate.runtime_store import SQLiteRuntimeStore

    owner, config, published = multi_commit_rework
    repo = owner.repo

    def drift(workspace, _prompt, **_kwargs):
        (workspace.path / "third.txt").write_text("active checkpoint\n")
        if boundary == "incorporated":
            (repo / "first.txt").write_text((workspace.path / "first.txt").read_text())
            git(repo, "add", "first.txt")
        advance_product(repo)
        return completed()

    monkeypatch.setattr(owner._workers, "run", drift)
    assert run_test_iteration(owner) == 1
    source = owner._state["reconciliation"]
    source_admission = owner._execution_admission(source["execution_id"])
    target, head = source["observed_product"], source["worker_checkpoint"]
    ref = f"refs/heads/{source['execution_branch']}"
    path = Path(source["execution_path"])
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    identities = (path.stat().st_ino, admin.stat().st_ino)
    common = Path(git(path, "rev-parse", "--git-common-dir").stdout.strip())
    excluded = common / "info/exclude"
    excluded.write_text(excluded.read_text() + "\nactive-environment\n")
    (path / "active-environment").write_bytes(b"independent environment\x00\xff")
    assert "execution_remote_head" not in source
    count = git(path, "rev-list", "--count", f"{source['original_base']}..HEAD").stdout
    assert count == "1\n"
    reports = ExecutionReportStore(owner.control_worktree).list("T-1")
    if boundary == "incorporated":
        assert run_test_iteration(owner) == 0
        assert git(path, "show", "HEAD:first.txt").stdout == "first.txt\n"
        assert git(path, "show", "HEAD:second.txt").stdout == "second.txt\n"
        assert git(path, "show", "HEAD:third.txt").stdout == "active checkpoint\n"
        assert not git(repo, "ls-remote", "origin", ref).stdout
        assert git(
            repo, "ls-remote", "origin", published.publication_ref,
        ).stdout.split()[0] == published.workspace_head
        assert owner._state["reconciliation"]["status"] == "resolved"
        return

    if boundary == "generation":
        with pytest.raises(DevlegateError,
                           match="resource generation execution mismatch"):
            owner._save_state("idle", execution_resource_generation="f" * 64)
        assert owner._state.get("transfer_progress") is None
        assert git(path, "rev-parse", "HEAD").stdout.strip() == head
        return

    original_git = runtime._git
    original_publish = SQLiteRuntimeStore.record_transfer_fact
    effects = []
    fired = False

    def interrupt_record(store, attempt, kind, value, **kwargs):
        nonlocal fired
        original_publish(store, attempt, kind, value, **kwargs)
        if (boundary in {"candidate", "supersede"}
                and kind == "outcome" and not fired):
            fired = True
            raise ProcessLoss()

    def interrupt_git(cwd, *args, **kwargs):
        nonlocal fired
        cas = args[:1] == ("update-ref",) and ref in args
        push = f"--force-with-lease={source['evidence_ref']}:" in args
        if push and boundary == "remote" and not fired:
            git(repo, "push", "--force", "origin", f"{head}:{ref}")
            fired = True
        result = original_git(cwd, *args, **kwargs)
        if cas or push:
            effects.append(("cas" if cas else "publication", result.returncode))
        if not fired and ((cas and boundary in {"cas", "cas-reset", "control", "chain"})
                           or (push and boundary == "publication")):
            fired = True
            assert result.returncode == 0
            raise ProcessLoss()
        return result

    monkeypatch.setattr(runtime, "_git", interrupt_git)
    monkeypatch.setattr(SQLiteRuntimeStore, "record_transfer_fact", interrupt_record)
    expected = DevlegateError if boundary == "remote" else ProcessLoss
    with pytest.raises(expected):
        run_test_iteration(owner)
    assert fired
    assert owner._state["reconciliation"] == source
    assert ExecutionReportStore(owner.control_worktree).list("T-1") == reports
    attempt = owner._state["transfer_progress"]["active_installation"]
    subject = owner._runtime_store.resource_for_operation(attempt)
    assert subject.admission is None
    intent = ResourceBinding.from_subject(
        owner._execution_generation_binding().manager, subject,
    ).intent
    assert owner._runtime_store.open_cycle("T-1") == source_admission
    from devlegate.runtime_store import RuntimeStoreError

    with pytest.raises(RuntimeStoreError, match="missing execution admission"):
        owner._runtime_store.execution(intent["execution_id"])
    assert git(repo, "rev-parse", source["evidence_ref"]).stdout.strip() == head
    if boundary not in {"candidate", "supersede"}:
        pinned = git(repo, "ls-remote", "origin", source["evidence_ref"]).stdout
        assert pinned.split()[0] == head

    if boundary == "control":
        control = owner.control_worktree
        git(control, "commit", "--allow-empty", "-m", "move the control authority")
        git(control, "push", "origin", "devlegate/control")
    elif boundary in {"chain", "supersede"}:
        (repo / "later.txt").write_text("C\n")
        git(repo, "add", "later.txt")
        git(repo, "commit", "-m", "move the product authority")
        git(repo, "push", "origin", "HEAD:main")

    final_target = git(repo, "rev-parse", "HEAD").stdout.strip()

    restarted = Devlegate(config)
    if boundary == "cas-reset":
        from devlegate.ticket_reset import admit, advance

        with restarted._lock():
            assert admit(restarted, "T-1")["accepted"]
            assert restarted._state["ticket_reset"]["installation_attempt"] == attempt
        assert restarted._state["reconciliation"] == source
        assert restarted._state["transfer_progress"]["active_installation"] == attempt
        assert path.exists()
        assert git(path, "rev-parse", "HEAD").stdout.strip() != head
        assert ExecutionReportStore(restarted.control_worktree).list("T-1") == reports
        with restarted._lock():
            advance(restarted)
        assert not path.exists()
        assert restarted._state["ticket_reset"]["status"] == "queued"
        assert restarted._runtime_store.installation(attempt)[2] is False
        assert ExecutionReportStore(restarted.control_worktree).list("T-1") == reports
        assert git(repo, "rev-parse", source["evidence_ref"]).stdout.strip() == head
        return
    launches = []

    def worker(workspace, prompt, *, execution_id, revisions, **_kwargs):
        launches.append(execution_id)
        assert workspace.base_head == final_target
        assert "## Work Directive\nRESUME:" in prompt
        assert "Keep both implementation commits" not in prompt
        if boundary != "chain":
            assert revisions.namespace.resolve("HEAD").identity == head
        assert [item["path"] for item in revisions.explorer.changes(
            "BASE", "WORKTREE",
        )["records"]] == ["first.txt", "second.txt", "third.txt"]
        return completed()

    monkeypatch.setattr(restarted._workers, "run", worker)
    if boundary in {"control", "remote"}:
        with pytest.raises(WorkspacePreparationBlockedError):
            run_test_iteration(restarted)
        assert not launches
        assert restarted._state["reconciliation"] == source
        assert restarted._state["transfer_progress"]["active_installation"] == attempt
        assert ExecutionReportStore(restarted.control_worktree).list("T-1") == reports
        assert sum(name == "cas" for name, _ in effects) == (
            0 if boundary == "remote" else 1
        )
        return
    assert run_test_iteration(restarted) == 0
    assert not launches
    if boundary == "chain":
        first_install = restarted._state["reconciliation"]
        installed_admission = restarted._execution_admission()
        assert installed_admission.cycle_id == source_admission.cycle_id
        assert installed_admission.predecessor_id == source_admission.execution_id
        assert first_install["effective_base"] == target
        assert run_test_iteration(restarted) == 0
        assert restarted._state["reconciliation"]["installed_source"] == first_install
        assert run_test_iteration(restarted) == 0
    final_execution = restarted._state["execution_id"]
    final_admission = restarted._execution_admission()
    assert final_admission.cycle_id == source_admission.cycle_id
    assert final_admission.predecessor_id == (
        installed_admission.execution_id if boundary == "chain"
        else source_admission.execution_id
    )
    assert restarted._runtime_store.execution(source_admission.execution_id) == (
        source_admission
    )
    if boundary in {"chain", "supersede"}:
        assert final_execution != intent["execution_id"]
    assert run_test_iteration(restarted) == 0
    assert launches == [final_execution]
    assert (path.stat().st_ino, admin.stat().st_ino) == identities
    assert (path / "active-environment").read_bytes() == (
        b"independent environment\x00\xff"
    )
    # Installation(s), then aggregate formation positions the same cycle ref on B.
    assert effects.count(("cas", 0)) == (3 if boundary == "chain" else 2)
    assert effects.count(("publication", 0)) == 1
    new_reports = ExecutionReportStore(restarted.control_worktree).list("T-1")
    assert published in new_reports
    assert {report.execution_id for report in new_reports} - {
        report.execution_id for report in reports
    } == set(launches)
    if boundary == "chain":
        binding = restarted._execution_generation_binding()
        report = next(r for r in new_reports if r.execution_id == final_execution)
        restarted._require_report_source(report, available=True)
        intermediate = ResourceBinding(binding.manager, intent)
        assert intermediate.is_unlaunched_transfer()
        intermediate.require_unlaunched_install()
        assert intermediate.find_worker_attempt() is None
        with pytest.raises(ExecutionWorkspaceError, match="worker launch admission"):
            intermediate.require_worker_retirement()
        assert not list((binding.manager.root / "transfers").glob("*.json"))
        intermediate.require_unlaunched_install()
        # Candidate availability is not recursive historical custody proof.
        restarted._require_report_source(report, available=True)


@pytest.mark.parametrize("boundary", ["reservation", "link"])
def test_owner_active_transfer_transaction_rollback(
    multi_commit_rework, monkeypatch, boundary,
):
    import sqlite3

    from devlegate.runtime_store import RuntimeStoreError

    owner, config, _reviewed = multi_commit_rework

    def drift(workspace, _prompt, **_kwargs):
        (workspace.path / "third.txt").write_text("active checkpoint\n")
        advance_product(owner.repo)
        return completed()

    monkeypatch.setattr(owner._workers, "run", drift)
    assert run_test_iteration(owner) == 1
    source = owner._execution_admission()
    commit = owner._runtime_store._commit
    attempted = []

    def fail(connection):
        targets = connection.execute(
            "SELECT i.execution_id, i.attempt, e.execution_id "
            "FROM workspace_installation i LEFT JOIN execution e USING (execution_id)",
        ).fetchall()
        if targets and (boundary == "reservation" or targets[-1][2] is not None):
            attempted.append(targets[-1][:2])
            raise sqlite3.OperationalError("injected active transfer commit failure")
        commit(connection)

    monkeypatch.setattr(owner._runtime_store, "_commit", fail)
    with pytest.raises(DevlegateError, match="injected active transfer commit failure"):
        run_test_iteration(owner)
    execution, attempt = attempted.pop()
    assert not attempted and owner._state_write_uncertain
    store = owner._runtime_store
    assert store.open_cycle("T-1") == source
    assert store.find_execution(execution) is None
    if boundary == "reservation":
        assert store.load().get("transfer_progress") is None
        with pytest.raises(RuntimeStoreError, match="missing workspace installation"):
            store.resource_for_operation(attempt)
    else:
        assert store.load()["transfer_progress"]["active_installation"] == attempt
        subject = store.resource_for_operation(attempt)
        assert subject.admission is None
        target = ResourceBinding.from_subject(
            owner._execution_generation_binding().manager, subject,
        )
        def native_pins():
            with store.pin_facts(read_only=True) as facts:
                return facts.connection.execute(
                    "SELECT * FROM preservation_pin WHERE installation = ?",
                    (attempt,),
                ).fetchall()

        before = native_pins()
        refs = git(owner.repo, "for-each-ref").stdout
        candidate, applied, settled = store.installation(attempt)
        assert applied and settled
        assert before == [(
            f"refs/devlegate/reconciliation/T-1/{execution}", None, attempt,
            candidate, 1, 0,
        )]
        assert git(owner.repo, "rev-parse", "--verify",
                   before[0][0]).stdout.strip() == candidate
        with pytest.raises(
            ExecutionWorkspaceError, match="worker attempt admission|worker launch",
        ):
            run_native_worker(target)
        from devlegate.checkpoint_formation import Formation

        state, revision = store.observe()
        with pytest.raises(RuntimeStoreError, match="exclusive current execution"):
            store.advance_formation(state, Formation(
                target.intent["execution_id"], source.admitted_base,
                source.admitted_base, "a" * 40, "reserved", "review",
            ), expected_revision=revision)
        assert native_pins() == before
        assert git(owner.repo, "for-each-ref").stdout == refs
        from devlegate.checkpoint_candidate import CandidateError

        with owner._lock(), pytest.raises(
            CandidateError, match="no admitted execution",
        ):
            owner._checkpoint_candidates().publish(
                target.intent["execution_id"], source.admitted_base,
                source.admitted_base, require_checkpoint=lambda: None,
                require_local_source=lambda: pytest.fail("reserved source publication"),
            )
        assert store.candidate(target.intent["execution_id"]) is None
        assert target.find_worker_attempt() is None
        assert store.formation(target.intent["execution_id"]) is None
        assert native_pins() == before
        assert git(owner.repo, "for-each-ref").stdout == refs

    restarted = Devlegate(config)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("reservation launch"),
    )
    assert run_test_iteration(restarted) == 0
    admitted = restarted._execution_admission()
    assert admitted.cycle_id == source.cycle_id
    assert admitted.predecessor_id == source.execution_id
    if boundary == "link":
        assert admitted.execution_id == execution
        assert store.resource_for_operation(attempt).admission == admitted


@pytest.mark.parametrize(("source_kind", "advanced"), [
    ("no-op", False), ("no-op", True), ("incorporated", True),
    ("exact-incorporated", True), ("same-tree-incorporated", True),
])
def test_rework_tree_already_present(tmp_path, monkeypatch, source_kind, advanced):
    from devlegate import runtime

    repo, config, _ = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def first(workspace, _prompt, **_kwargs):
        if "incorporated" in source_kind:
            (workspace.path / "implementation.txt").write_text("already included\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", first)
    assert run_test_iteration(owner) == 0
    control = owner.control_worktree
    source = ExecutionReportStore(control).list("T-1")[0]
    if "incorporated" in source_kind:
        git(repo, "merge", "--ff-only", source.workspace_head)
    if source_kind == "same-tree-incorporated":
        git(repo, "commit", "--allow-empty", "-m", "same tree advanced identity")
    if source_kind in {"exact-incorporated", "same-tree-incorporated"}:
        git(repo, "push", "origin", "HEAD:main")
        target = git(repo, "rev-parse", "HEAD").stdout.strip()
    else:
        target = advance_product(repo) if advanced else source.code_base_head
    publish_rework(owner, source)
    launches = []

    def second(workspace, prompt, **_kwargs):
        launches.append(workspace.head)
        assert workspace.base_head == workspace.head == target
        assert "## Work Directive\nREWORK:" in prompt
        assert "Keep both implementation commits" in prompt
        return completed()

    monkeypatch.setattr(owner._workers, "run", second)
    commands = []
    original_git = runtime._git

    def observed_git(repo, *args, **kwargs):
        commands.append(args)
        return original_git(repo, *args, **kwargs)

    monkeypatch.setattr(runtime, "_git", observed_git)
    assert run_test_iteration(owner) == 0
    assert launches == [target]
    reports = ExecutionReportStore(control).list("T-1")
    assert len(reports) == 2 and source in reports
    new = next(item for item in reports if item != source)
    if not advanced:
        assert new.resource_generation == source.resource_generation
        assert new.execution_path == source.execution_path
    assert new.workspace_head == new.code_base_head == target
    if source_kind in {"exact-incorporated", "same-tree-incorporated"}:
        assert not any("read-tree" in args for args in commands)
        ref = f"refs/heads/{source.execution_branch}"
        updates = [args for args in commands if "update-ref" in args and ref in args]
        assert len(updates) == int(source_kind == "same-tree-incorporated")
    if not advanced:
        assert not owner._resource_intent().get("transfer_origin")
        assert not list((owner.execution_worktree_root / "transfers").glob("*.json"))
        previous_source = owner._runtime_store.execution_source(source.execution_id)
        current_source = owner._runtime_store.execution_source(new.execution_id)
        assert previous_source.product_ref == "refs/heads/main"
        assert current_source.candidate_execution == new.execution_id
        assert not any("recovery/" in arg for args in commands for arg in args)
        assert not any("worktree" in args and "remove" in args for args in commands)
        assert not any("worktree" in args and "add" in args for args in commands)


@pytest.mark.parametrize("missing_nonzero", [False, True])
def test_absent_reviewed_source_cannot_adopt_foreign_or_missing_implementation(
    tmp_path, monkeypatch, missing_nonzero,
):
    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def first(workspace, _prompt, **_kwargs):
        if missing_nonzero:
            (workspace.path / "implementation.txt").write_text("nonzero\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", first)
    assert run_test_iteration(owner) == 0
    report = owner._published_report(owner._state["execution_id"])[1]
    path = Path(report.execution_path)
    git(repo, "worktree", "remove", str(path))
    git(repo, "branch", "-D", report.execution_branch)
    if not missing_nonzero:
        path.mkdir()
        (path / "later-occupant").write_text("foreign\n")
    publish_rework(owner, report)
    original_execution = owner._state["execution_id"]
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    with pytest.raises((DevlegateError, ExecutionWorkspaceError)):
        run_test_iteration(owner)
    assert owner._state["execution_id"] == original_execution
    if missing_nonzero:
        assert not path.exists()
    else:
        assert (path / "later-occupant").read_text() == "foreign\n"


@pytest.mark.parametrize("settled", [False, True])
@pytest.mark.parametrize("advance", [False, True])
def test_ordinary_logical_handoff_restart(
    multi_commit_rework, monkeypatch, settled, advance,
):
    owner, config, report = multi_commit_rework
    original = ResourceBinding.prepare_handoff

    def interrupted(binding, predecessor, **kwargs):
        if settled:
            original(binding, predecessor, **kwargs)
        raise ProcessLoss()

    with monkeypatch.context() as patch:
        patch.setattr(ResourceBinding, "prepare_handoff", interrupted)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    admitted = owner._execution_admission()
    binding = owner._execution_generation_binding()
    assert binding.custody()[0] == "current"
    assert not binding.intent.get("transfer_origin")
    if advance:
        target = advance_product(owner.repo)
    final = Devlegate(config)
    launches = []

    def worker(workspace, prompt, **_kwargs):
        launches.append(final._state["execution_id"])
        assert "Keep both implementation commits." in prompt
        assert (workspace.path / "first.txt").read_text() == "first.txt\n"
        assert (workspace.path / "second.txt").read_text() == "second.txt\n"
        if advance:
            assert workspace.base_head == target
        else:
            assert workspace.head == report.workspace_head
        return completed()

    monkeypatch.setattr(final._workers, "run", worker)
    if advance:
        assert run_test_iteration(final) == 0
        assert not launches
        successor = final._execution_admission()
        assert successor.execution_id != admitted.execution_id
        assert successor.cycle_id == admitted.cycle_id
    assert run_test_iteration(final) == 0
    assert launches == [final._state["execution_id"]]
    if not advance:
        assert launches == [admitted.execution_id]


@pytest.mark.parametrize("change", [
    "checkpoint", "foreign", "dirty", "unknown", "control", "candidate",
])
def test_same_base_pending_refuses_changed_source(
    multi_commit_rework, monkeypatch, change,
):
    from devlegate import runtime

    owner, config, report = multi_commit_rework
    source = owner._execution_generation_binding()
    with monkeypatch.context() as patch:
        patch.setattr(owner, "_stop_before_admission",
                      lambda: owner._state["phase"] == "agent_pending")
        assert run_test_iteration(owner) == 0
    admission = owner._execution_admission()
    path = source.manager.path
    if change == "checkpoint":
        (path / "second.txt").write_text("unauthorized checkpoint\n")
        git(path, "add", "second.txt")
        git(path, "commit", "-m", "unauthorized source checkpoint")
    elif change == "foreign":
        path.rename(path.with_name("preserved-source"))
        path.mkdir()
        (path / "later-occupant").write_text("preserve\n")
    elif change == "dirty":
        (path / "second.txt").write_text("unreviewed WIP\n")
        git(path, "add", "second.txt")
    elif change == "control":
        ticket = owner.control_worktree / "kanban/todo/T-1.md"
        ticket.write_text(ticket.read_text() + "\nnew unadmitted requirement\n")
        git(owner.control_worktree, "add", ".")
        git(owner.control_worktree, "commit", "-m", "change pending specification")
        git(owner.control_worktree, "push", "origin", "devlegate/control")
    elif change == "candidate":
        git(owner.repo, "push", "origin", f":{report.publication_ref}")
    final = Devlegate(config)
    if change == "unknown":
        monkeypatch.setattr(final, "_observe_product_generation", lambda *_args: {
            "stable": False, "target_eligible": False, "reason": "UNKNOWN",
        })
    commands = []
    original_git = runtime._git

    def observed_git(repo, *args, **kwargs):
        commands.append(args)
        return original_git(repo, *args, **kwargs)

    monkeypatch.setattr(runtime, "_git", observed_git)
    monkeypatch.setattr(final._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    with pytest.raises((DevlegateError, ExecutionWorkspaceError)):
        run_test_iteration(final)
    assert final._execution_admission() == admission
    assert not any("worktree" in args and any(op in args for op in ("add", "remove"))
                   for args in commands)
    assert not any("update-ref" in args or "checkout" in args or "reset" in args
                   for args in commands)
    if change == "foreign":
        assert (path / "later-occupant").read_text() == "preserve\n"
    if change == "dirty":
        assert (path / "second.txt").read_text() == "unreviewed WIP\n"


@pytest.mark.parametrize("settled", [False, True])
@pytest.mark.parametrize("drift", [False, True])
def test_reset_releases_ordinary_handoff_owner(
    multi_commit_rework, monkeypatch, settled, drift,
):
    from devlegate.ticket_reset import admit, advance

    owner, config, _report = multi_commit_rework
    original = ResourceBinding.prepare_handoff

    def interrupted(binding, predecessor, **kwargs):
        if settled:
            original(binding, predecessor, **kwargs)
        raise ProcessLoss()

    with monkeypatch.context() as patch:
        patch.setattr(ResourceBinding, "prepare_handoff", interrupted)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    pending = owner._execution_generation_binding()
    old_cycle = owner._execution_admission().cycle_id
    if drift:
        (owner.repo / "first.txt").write_text("conflicting product\n")
        git(owner.repo, "add", "first.txt")
        git(owner.repo, "commit", "-m", "advance to conflicting product")
        git(owner.repo, "push", "origin", "HEAD:main")
        assert run_test_iteration(owner) == 0
        with pytest.raises(WorkspacePreparationBlockedError, match="source resolution"):
            run_test_iteration(owner)
    with owner._lock():
        admit(owner, "T-1")
        advance(owner)
    assert owner._state["ticket_reset"]["status"] == "queued"
    assert pending.custody()[0] == "released"
    assert owner._runtime_store.open_cycle("T-1") is None
    final = Devlegate(config)

    def fresh(workspace, prompt, **_kwargs):
        assert not (workspace.path / "second.txt").exists()
        if drift:
            assert (workspace.path / "first.txt").read_text() == "conflicting product\n"
        else:
            assert not (workspace.path / "first.txt").exists()
        assert "Keep both implementation commits." not in prompt
        assert final._execution_admission().cycle_id != old_cycle
        return completed()

    monkeypatch.setattr(final._workers, "run", fresh)
    assert run_test_iteration(final) == 0


@pytest.mark.parametrize("change", [
    "product", "control", "remote", "foreign", "edited",
])
def test_waiting_rework_refuses_stale_or_unowned_handoff(
    multi_commit_rework, monkeypatch, change,
):
    owner, config, source = multi_commit_rework
    repo = owner.repo
    (repo / "first.txt").write_text("product version\n")
    git(repo, "add", "first.txt")
    git(repo, "commit", "-m", "conflict with first implementation commit")
    git(repo, "push", "origin", "HEAD:main")

    def no_launch(*_args, **_kwargs):
        pytest.fail("a waiting or stale candidate must never launch a worker")

    monkeypatch.setattr(owner._workers, "run", no_launch)
    with pytest.raises(WorkspacePreparationBlockedError, match="waiting for source"):
        run_test_iteration(owner)
    pending = owner._state["transfer_progress"]
    reports = ExecutionReportStore(owner.control_worktree).list("T-1")
    path = Path(pending["conflict"]["path"])
    original = Path(source.execution_path)
    (path / "first.txt").write_text("resolved\n")
    digest = source_resolution_digest(path)
    ref = source.publication_ref
    if change == "product":
        expected = "stale REWORK target"
    elif change == "control":
        control = owner.control_worktree
        ticket = control / "kanban/todo/T-1.md"
        ticket.write_text(ticket.read_text() + "New assignment.\n")
        git(control, "commit", "-am", "change assignment")
        git(control, "push", "origin", "devlegate/control")
        expected = "stale REWORK (control|admission)"
    elif change == "remote":
        git(repo, "push", f"--force-with-lease={ref}:{source.workspace_head}",
            "origin", f"HEAD:{ref}")
        expected = "confirmed candidate disappeared or was replaced"
    elif change == "foreign":
        git(original, "switch", "--detach")
        expected = "candidate refused"
    else:
        (path / "added.txt").write_text("changed after observation\n")
        expected = "candidate changed since confirmation"

    restarted = Devlegate(config)
    with restarted._lock():
        command = OperatorCommand(
            request_id="test-confirmation", method="reconcile-resolve",
            fingerprint="test-fingerprint", ticket_id="T-1", onto=str(path),
            plan_digest=digest,
        )
        restarted._admit_operator_command(command)
        if change == "product":
            advance_product(repo)
        transaction = ReworkTransfer(
            restarted, restarted._execution_generation_binding(),
            restarted._state["rework_provenance"],
        )
        with pytest.raises((ExecutionWorkspaceError, DevlegateError), match=expected):
            transaction.prepare()
    assert (path / "first.txt").read_text() == "resolved\n"
    assert git(original, "rev-parse", "HEAD").stdout.strip() == source.workspace_head
    assert restarted._state["execution_id"] == owner._state["execution_id"]
    assert ExecutionReportStore(owner.control_worktree).list("T-1") == reports


def test_waiting_rework_refusal_survives_preliminary_plans_and_restart(
    multi_commit_rework, monkeypatch,
):
    owner, config, source = multi_commit_rework
    (owner.repo / "first.txt").write_text("canonical product\n")
    git(owner.repo, "add", "first.txt")
    git(owner.repo, "commit", "-m", "produce a conflict")
    git(owner.repo, "push", "origin", "HEAD:main")
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    with pytest.raises(
        WorkspacePreparationBlockedError, match="waiting for source",
    ) as error:
        run_test_iteration(owner)
    # The polling owner records this refusal after the first failed preparation.
    owner._publish_workflow_blocker(str(error.value))
    conflict = owner._state["transfer_progress"]["conflict"]
    attempt = owner._state["execution_id"]
    candidate = conflict["path"]

    for engine in (owner, Devlegate(config)):
        refresh = engine._refresh_published_status
        publications = []

        def observe_preliminary_publication():
            # Called inside the real iteration after planning and before the
            # transfer guard refuses again. An end-of-pass assertion misses
            # the transient run-worker publication that caused the CI failure.
            plan = engine.published_status_payload()["plan"]
            assert plan["action"] == "blocked"
            assert candidate in plan["reason"]
            publications.append(plan)
            refresh()

        monkeypatch.setattr(
            engine, "_refresh_published_status", observe_preliminary_publication,
        )
        monkeypatch.setattr(
            engine._workers, "run", lambda *_a, **_k: pytest.fail("launch"),
        )
        for _ in range(2):
            with pytest.raises(
                WorkspacePreparationBlockedError, match="waiting for source",
            ):
                run_test_iteration(engine)
            assert engine._state["transfer_progress"]["conflict"] == conflict
            assert engine._state["execution_id"] == attempt
        assert len(publications) >= 2
    assert git(source.execution_path, "rev-parse", "HEAD").stdout.strip() == (
        source.workspace_head
    )


def test_aggregate_sql_lost_outcome_and_resolution_ack(
    multi_commit_rework, monkeypatch,
):
    import sqlite3

    from devlegate import runtime
    from devlegate.runtime_store import SQLiteRuntimeStore

    owner, config, source = multi_commit_rework
    (owner.repo / "first.txt").write_text("conflicting product\n")
    git(owner.repo, "add", "first.txt")
    target = advance_product(owner.repo)
    commands = []
    original_git = runtime._git
    original_record = SQLiteRuntimeStore.record_transfer_fact

    def observed(repo, *args, **kwargs):
        commands.append(args)
        return original_git(repo, *args, **kwargs)

    def lose(kind):
        def record(store, attempt, actual, fact, **kwargs):
            original_record(store, attempt, actual, fact, **kwargs)
            if actual == kind:
                raise ProcessLoss()
        return record

    monkeypatch.setattr(runtime, "_git", observed)
    with monkeypatch.context() as fault:
        fault.setattr(SQLiteRuntimeStore, "record_transfer_fact", lose("outcome"))
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    owner = Devlegate(config)
    with pytest.raises(WorkspacePreparationBlockedError, match="source resolution"):
        run_test_iteration(owner)
    conflict = owner._state["transfer_progress"]["conflict"]
    attempt = conflict["identity"]["attempt"]
    path = Path(conflict["path"])
    (path / "first.txt").write_text("exact external resolution\n")
    digest = source_resolution_digest(path)
    with owner._lock():
        owner._admit_operator_command(OperatorCommand(
            request_id="sql-resolution", method="reconcile-resolve",
            fingerprint="sql-resolution", ticket_id="T-1", onto=str(path),
            plan_digest=digest,
        ))
    with monkeypatch.context() as fault:
        fault.setattr(SQLiteRuntimeStore, "record_transfer_fact", lose("resolution"))
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    with sqlite3.connect(owner._runtime_store.path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        row = db.execute(
            "SELECT e.admitted_base, a.checkout, a.tree FROM transfer_aggregate a "
            "JOIN workspace_installation i USING (attempt) "
            "JOIN execution e ON e.execution_id = i.source_execution WHERE attempt = ?",
            (attempt,),
        ).fetchone()
        assert row == (source.code_base_head, path.name, None)
        assert db.execute(
            "SELECT path, stage FROM transfer_unmerged WHERE attempt = ? "
            "ORDER BY path, stage", (attempt,),
        ).fetchall() == [("first.txt", 2), ("first.txt", 3)]
        assert db.execute(
            "SELECT source_digest FROM transfer_resolution WHERE attempt = ?",
            (attempt,),
        ).fetchone() == (digest,)
        scratch = owner._runtime_store.transfer_scratch(attempt)
        assert db.execute(
            "SELECT storage, disposition FROM transfer_scratch WHERE attempt = ?",
            (attempt,),
        ).fetchone() == (path.parent.name, "open")
        assert scratch.storage == path.parent.name
        for sql, parameters in (
            ("UPDATE transfer_scratch SET disposition = 'remove' WHERE attempt = ?",
             (attempt,)),
            ("UPDATE transfer_scratch SET storage = NULL WHERE attempt = ?",
             (attempt,)),
            ("DELETE FROM transfer_scratch WHERE attempt = ?", (attempt,)),
            ("INSERT OR REPLACE INTO transfer_scratch (attempt, storage) "
             "VALUES (?, NULL)", (attempt,)),
            ("INSERT INTO transfer_scratch (attempt, storage) VALUES (?, NULL)",
             ("f" * 64,)),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(sql, parameters)
        for table in ("transfer_aggregate", "transfer_unmerged", "transfer_resolution"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute(f"DELETE FROM {table} WHERE attempt = ?", (attempt,))
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    owner = Devlegate(config)
    launches = []

    def validate(workspace, _prompt, **_kwargs):
        launches.append(workspace.head)
        assert workspace.base_head == target
        assert (workspace.path / "first.txt").read_text() == (
            "exact external resolution\n"
        )
        return completed()

    monkeypatch.setattr(owner._workers, "run", validate)
    assert run_test_iteration(owner) == 0
    assert len(launches) == 1 and not path.exists()
    assert sum("cherry-pick" in args for args in commands) == 1
    assert sum("checkout" in args for args in commands) == 1
    assert sum("add" in args and any(arg.startswith("--git-dir=") for arg in args)
               for args in commands) == 1


def test_waiting_rework_missing_binding_refuses_before_effects(
    multi_commit_rework, monkeypatch,
):
    from devlegate import runtime as runtime_module

    owner, config, _source = multi_commit_rework
    repo = owner.repo
    (repo / "first.txt").write_text("product version\n")
    git(repo, "add", "first.txt")
    git(repo, "commit", "-m", "conflict with first implementation commit")
    git(repo, "push", "origin", "HEAD:main")

    def no_launch(*_args, **_kwargs):
        pytest.fail("a pending rework must never launch a worker")

    monkeypatch.setattr(owner._workers, "run", no_launch)
    with pytest.raises(WorkspacePreparationBlockedError, match="waiting for source"):
        run_test_iteration(owner)
    assert owner._state["rework_provenance"]["review"]["content"]
    assert owner._state["transfer_progress"]["conflict"]
    assert owner._resource_intent()["execution_id"] == owner._state["execution_id"]
    persisted = owner._runtime_store.observe()
    with owner._lock(), pytest.raises(DevlegateError, match="differs from immutable"):
        owner._save_state("agent_pending", execution_resource_generation=None)
    assert owner._runtime_store.observe() == persisted

    def forbidden_fetch(*_args, **_kwargs):
        pytest.fail("missing binding fetched a generation")

    def forbidden_save(*_args, **_kwargs):
        pytest.fail("missing binding wrote state")

    monkeypatch.setattr(runtime_module, "fetch_ref", forbidden_fetch)
    monkeypatch.setattr(runtime_module.ServiceEngine, "_save_state", forbidden_save)
    watched_refs = (
        "refs/heads/main",
        "devlegate/control",
        f"refs/heads/{owner._state['execution_branch']}",
    )
    remote_heads = {
        ref: git(repo, "ls-remote", "origin", ref).stdout for ref in watched_refs
    }
    execution_path = owner._state["execution_path"]
    local_head = git(execution_path, "rev-parse", "HEAD").stdout

    owner._runtime_store.replace({
        **owner._state, "execution_resource_generation": None,
    })
    corrupted = owner._runtime_store.observe()
    with pytest.raises(DevlegateError, match="differs from immutable"):
        Devlegate(config)
    assert owner._runtime_store.observe() == corrupted
    assert {
        ref: git(repo, "ls-remote", "origin", ref).stdout for ref in watched_refs
    } == remote_heads
    assert git(execution_path, "rev-parse", "HEAD").stdout == local_head


@pytest.mark.parametrize("confirmation_recorded", [False, True])
def test_reset_discards_waiting_rework_without_using_candidate(
    multi_commit_rework, monkeypatch, confirmation_recorded,
):
    from devlegate.ticket_reset import admit

    owner, config, source = multi_commit_rework
    (owner.repo / "first.txt").write_text("canonical product\n")
    git(owner.repo, "add", "first.txt")
    git(owner.repo, "commit", "-m", "produce a conflict")
    git(owner.repo, "push", "origin", "HEAD:main")
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    with pytest.raises(WorkspacePreparationBlockedError, match="waiting for source"):
        run_test_iteration(owner)
    candidate = Path(owner._state["transfer_progress"]["conflict"]["path"])
    transfer_attempt = owner._state["transfer_progress"]["conflict"]["identity"][
        "attempt"
    ]
    (candidate / "first.txt").write_text("unapproved edit\n")
    retained = owner._runtime_store.cycle_candidates(source.execution_id)
    assert retained and owner._discard_has_operation_consumer("T-1")
    assert "ticket_id" not in owner._state["rework_provenance"]
    assert all(not owner._runtime_store.candidate(item).absent for item in retained)
    with owner._lock():
        if confirmation_recorded:
            command = OperatorCommand(
                request_id="reset-confirmation", method="reconcile-resolve",
                fingerprint="test-fingerprint", ticket_id="T-1", onto=str(candidate),
                plan_digest=source_resolution_digest(candidate),
            )
            owner._admit_operator_command(command)
            assert command.admission_result["accepted"]
        assert admit(owner, "T-1")["accepted"] is True

    restarted = Devlegate(config)
    launches = []

    def fresh(workspace, prompt, **_kwargs):
        launches.append(restarted._state["execution_id"])
        assert "## Work Directive\nFRESH:" in prompt
        assert "Keep both implementation commits" not in prompt
        assert not (workspace.path / "second.txt").exists()
        assert (workspace.path / "first.txt").read_text() == "canonical product\n"
        return completed()

    monkeypatch.setattr(restarted._workers, "run", fresh)
    for _ in range(3):
        assert run_test_iteration(restarted) == 0
        if launches:
            break
    assert len(launches) == 1
    assert owner._runtime_store.transfer_fact(transfer_attempt, "resolution") is None
    assert (candidate / "first.txt").read_text() == "unapproved edit\n"
    assert source in ExecutionReportStore(owner.control_worktree).list("T-1")
    assert all(owner._runtime_store.candidate(item).absent for item in retained)
    assert all(not git(owner.repo, "ls-remote", "origin",
                       owner._runtime_store.candidate(item).ref).stdout
               for item in retained)
    current = restarted._state["execution_id"]
    assert restarted._execution_admission(current).cycle_id != (
        restarted._execution_admission(source.execution_id).cycle_id
    )
    control = restarted.control_worktree
    git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
    git(control, "commit", "-m", "accept fresh execution after reset")
    git(control, "push", "origin", restarted.control_branch)
    assert run_test_iteration(restarted) == 0
    assert (control / "kanban/done/T-1.md").is_file()
    assert restarted._runtime_store.open_cycle("T-1") is None
    assert (candidate / "first.txt").read_text() == "unapproved edit\n"
    assert not git(owner.repo, "ls-remote", "origin",
                   "refs/heads/devlegate/candidate/*",
                   "refs/heads/devlegate/work/*",
                   "refs/devlegate/publication/*").stdout


@pytest.mark.parametrize(("point", "timing", "stopped_copy"), [
    (point, timing, False) for point, timing in [
    ("pin", "before"), ("pin", "after"),
    ("evidence", "before"), ("evidence", "after"), ("evidence", "lost-ack"),
    ("apply", "before"), ("apply", "after"),
    ("cas", "before"), ("cas", "after"),
    ("intent", "before"), ("intent", "after"),
    ("installation", "before"), ("installation", "after"),
    ]
] + [("apply", "before", True), ("apply", "after", True)])
def test_rework_effect_replay(
    multi_commit_rework, monkeypatch, point, timing, stopped_copy,
):
    import devlegate.runtime as runtime
    from devlegate.runtime_store import SQLiteRuntimeStore

    owner, config, source = multi_commit_rework
    target = advance_product(owner.repo)
    pin = f"refs/devlegate/recovery/workspace/T-1/{source.execution_id}"
    ref = f"refs/heads/{source.execution_branch}"
    calls = []
    original_git = runtime._git
    original_settle = SQLiteRuntimeStore.record_installation
    fired = False
    state_at_fault = None

    def boundary(name, effect):
        nonlocal fired, state_at_fault
        calls.append(name)
        if point != name or fired:
            return effect()
        fired = True
        state_at_fault = copy.deepcopy(owner._state)
        if timing == "before":
            raise ProcessLoss()
        result = effect()
        if timing == "after":
            raise ProcessLoss()
        assert result.returncode == 0
        return subprocess.CompletedProcess(result.args, 1, "", "lost acknowledgement")

    def interrupt_git(repo, *args, **kwargs):
        name = None
        if args[0] == "update-ref":
            if pin in args:
                name = "pin"
            elif ref in args and repo == owner.repo:
                name = "cas"
        elif "read-tree" in args:
            name = "apply"
        elif args[:2] in {("worktree", "remove"), ("worktree", "add")}:
            pytest.fail("live installation must preserve its registered worktree")
        elif args[0] == "push":
            if any(arg.endswith(f":{pin}") for arg in args):
                name = "evidence"
        def effect():
            return original_git(repo, *args, **kwargs)

        return boundary(name, effect) if name else effect()

    def interrupt_settle(store, *args, **kwargs):
        def effect():
            return original_settle(store, *args, **kwargs)

        if kwargs.get("settled"):
            return boundary("installation", effect)
        if kwargs.get("application") is not None:
            return boundary("intent", effect)
        return effect()

    launches = []

    def worker(workspace, prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert "Keep both implementation commits" in prompt
        assert "## Work Directive\nREWORK:" in prompt
        assert workspace.base_head == target
        assert git(workspace.path, "rev-list", "--count", f"{target}..HEAD").stdout == (
            "1\n"
        )
        for name in ("first.txt", "second.txt", "advanced.txt"):
            assert (workspace.path / name).is_file()
        return completed()

    monkeypatch.setattr(runtime, "_git", interrupt_git)
    monkeypatch.setattr(SQLiteRuntimeStore, "record_installation", interrupt_settle)
    monkeypatch.setattr(owner._workers, "run", worker)
    if timing == "lost-ack":
        assert run_test_iteration(owner) == 0
    else:
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
        assert not launches
        if stopped_copy:
            import shutil

            # A quiescent coherent copy at the same logical paths: neither SQL
            # admission nor registration grants permanent inode continuity.
            binding = ResourceBinding.for_execution(
                owner.recovery_workspace_manager("T-1"),
                source.execution_id,
            )
            path = binding.manager.path
            admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
            for number, directory in enumerate((path, admin)):
                replacement = directory.with_name(directory.name + ".copy")
                shutil.copytree(directory, replacement, symlinks=True)
                old_inode = directory.stat().st_ino
                # Old administrative data must be outside Git's worktrees
                # inventory, just as on a stopped-copy restore.
                directory.rename(owner.repo.parent / f"stopped-copy-{number}.old")
                replacement.rename(directory)
                assert directory.stat().st_ino != old_inode
            git(owner.repo, "worktree", "repair", str(path))
            git(path, "config", "color.ui", "false")
        restarted = Devlegate(config)
        monkeypatch.setattr(restarted._workers, "run", worker)
        assert run_test_iteration(restarted) == 0
    assert state_at_fault is not None and launches == [state_at_fault["execution_id"]]
    assert calls.count(point) == (2 if timing == "before" else 1)
    for effect in ("apply", "cas"):
        expected = 2 if timing == "before" and effect == point else 1
        assert calls.count(effect) == expected
    reports = ExecutionReportStore(owner.control_worktree).list("T-1")
    assert len(reports) == 3 and source in reports
    new = next(item for item in reports if item.execution_id == launches[0])
    assert new.resource_generation == (
        state_at_fault["execution_resource_generation"]
    )
    assert new.resource_generation == source.resource_generation
    assert new.execution_id != source.execution_id
    assert git(owner.repo, "ls-remote", "origin", ref).stdout == ""
    for reference, head in ((new.publication_ref, new.workspace_head),
                            (source.publication_ref, source.workspace_head),
                            (pin, source.workspace_head)):
        remote = git(owner.repo, "ls-remote", "origin", reference).stdout.split()[0]
        assert remote == head


@pytest.mark.parametrize("cut", [
    "before", "index", "partial", "ref", "foreign", "stale-ref",
    "reset-worktree-ack", "reset-local-ack",
])
def test_reset_explicitly_disposes_admitted_application(
    multi_commit_rework, monkeypatch, cut,
):
    import devlegate.runtime as runtime
    from devlegate.ticket_reset import admit, advance

    owner, config, source = multi_commit_rework
    advance_product(owner.repo)
    binding = ResourceBinding.for_execution(
        owner.recovery_workspace_manager("T-1"), source.execution_id,
    )
    path = binding.manager.path
    ref = str(binding.intent["ref"])
    original = runtime._git

    def interrupt(repo, *args, **kwargs):
        selected = ("read-tree" in args if cut != "ref" else (
            args[0] == "update-ref" and ref in args and repo == owner.repo
        ))
        if selected:
            if cut != "before":
                original(repo, *args, **kwargs)
            raise ProcessLoss()
        return original(repo, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(runtime, "_git", interrupt)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    pending = owner._runtime_store.pending_application(source.resource_generation)
    assert pending is not None
    if cut == "partial":
        (path / "advanced.txt").write_bytes(
            b"operator material after partial effect\x00"
        )
    elif cut == "foreign":
        (path / "unknown-repository").mkdir()
        git(path / "unknown-repository", "init")
        (path / "unknown-repository/precious").write_text("preserve\n")
    restarted = Devlegate(config)
    with restarted._lock():
        ack = admit(restarted, "T-1")
        assert ack["accepted"]
        assert (restarted._state["ticket_reset"]["installation_attempt"]
                == pending.attempt)
        if cut == "foreign":
            with pytest.raises(ValueError, match="unproved repository"):
                advance(restarted)
            assert (path / "unknown-repository/precious").read_text() == "preserve\n"
            assert restarted._runtime_store.installation(pending.attempt)[2] is False
            return
        if cut == "stale-ref":
            git(owner.repo, "update-ref", ref, pending.candidate)
            # A third commit, not either admitted H/C identity.
            foreign = git(owner.repo, "rev-parse", "HEAD").stdout.strip()
            assert foreign not in {pending.checkpoint, pending.candidate}
            git(owner.repo, "update-ref", ref, foreign)
            with pytest.raises(ExecutionWorkspaceError,
                               match="slot/source/ref changed"):
                advance(restarted)
            assert path.exists()
            return
        if cut.startswith("reset-"):
            import devlegate.clean_reset as retirement

            original_effect = retirement._apply_retirement_effect
            selected = "worktree" if cut == "reset-worktree-ack" else "local"

            def lost_ack(*args, **kwargs):
                result = original_effect(*args, **kwargs)
                if args[2] == selected:
                    raise ProcessLoss()
                return result

            with monkeypatch.context() as fault:
                fault.setattr(retirement, "_apply_retirement_effect", lost_ack)
                with pytest.raises(ProcessLoss):
                    advance(restarted)
        else:
            advance(restarted)
    if cut.startswith("reset-"):
        restarted = Devlegate(config)
        with restarted._lock():
            advance(restarted)
    assert restarted._state["ticket_reset"]["status"] == "queued"
    assert not path.exists()
    assert original(owner.repo, "show-ref", "--verify", "--quiet", ref,
                    check=False).returncode == 1
    assert restarted._runtime_store.installation(pending.attempt)[2] is False
    assert not restarted._runtime_store.pending_installation(source.resource_generation)
    for execution, head in ((source.execution_id, pending.checkpoint),
                            (pending.execution_id, pending.candidate)):
        assert git(owner.repo, "rev-parse",
                   f"refs/devlegate/executions/T-1/{execution}").stdout.strip() == head
    assert len(ExecutionReportStore(owner.control_worktree).list("T-1")) == 2


@pytest.mark.parametrize("after_installation_intent", [False, True])
def test_rework_reobserves_advancing_target_without_losing_review(
    multi_commit_rework, monkeypatch, after_installation_intent,
):
    from devlegate.runtime_store import SQLiteRuntimeStore

    owner, config, reviewed = multi_commit_rework
    repo = owner.repo
    first_base = advance_product(repo)
    original_outcome = SQLiteRuntimeStore.record_transfer_fact
    original_record = SQLiteRuntimeStore.record_installation

    def outcome(store, attempt, kind, value, **kwargs):
        original_outcome(store, attempt, kind, value, **kwargs)
        if kind == "outcome":
            raise ProcessLoss()

    def record(store, *args, **kwargs):
        original_record(store, *args, **kwargs)
        raise ProcessLoss()

    with monkeypatch.context() as fault:
        if after_installation_intent:
            fault.setattr(SQLiteRuntimeStore, "record_installation", record)
        else:
            fault.setattr(SQLiteRuntimeStore, "record_transfer_fact", outcome)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    first_id = owner._state["execution_id"]
    git(repo, "commit", "--allow-empty", "-m", "advance with rework transfer in flight")
    git(repo, "push", "origin", "HEAD:main")
    final_base = git(repo, "rev-parse", "HEAD").stdout.strip()
    owner = Devlegate(config)
    launches = []

    def verify(workspace, prompt, *, execution_id, **_kwargs):
        launches.append(execution_id)
        assert workspace.base_head == final_base
        assert "Keep both implementation commits" in prompt
        return completed()

    monkeypatch.setattr(owner._workers, "run", verify)
    assert run_test_iteration(owner) == 0
    assert not launches
    if after_installation_intent:
        assert owner._state["execution_id"] == first_id
        assert owner._state["transfer_progress"]["candidate"]["head"]
        assert run_test_iteration(owner) == 0
        installed = owner._state["rework_provenance"]["installed_source"]
        assert installed["execution"] == first_id and installed["base"] == first_base
    final_id = owner._state["execution_id"]
    assert final_id != first_id and not launches
    assert run_test_iteration(owner) == 0
    assert launches == [final_id]
    reports = ExecutionReportStore(owner.control_worktree).list("T-1")
    assert len(reports) == 3 and reviewed in reports
    final = next(r for r in reports if r.execution_id == final_id)
    assert final.code_base_head == final_base


@pytest.mark.parametrize("cut", ["ref", "reset-worktree-ack", "reset-local-ack"])
def test_reset_renewed_target_keeps_installed_source_identity(
    multi_commit_rework, monkeypatch, cut,
):
    import devlegate.clean_reset as retirement
    import devlegate.runtime as runtime
    from devlegate.runtime_store import SQLiteRuntimeStore
    from devlegate.ticket_reset import admit, advance

    owner, config, reviewed = multi_commit_rework
    advance_product(owner.repo)
    original_record = SQLiteRuntimeStore.record_installation

    def settled_ack(store, *args, **kwargs):
        original_record(store, *args, **kwargs)
        if kwargs.get("settled"):
            raise ProcessLoss()

    with monkeypatch.context() as fault:
        fault.setattr(SQLiteRuntimeStore, "record_installation", settled_ack)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    first_execution = owner._state["execution_id"]
    assert (owner._state["transfer_progress"] or {}).get("candidate") is None
    assert owner._runtime_store.pending_application(
        reviewed.resource_generation,
    ) is None
    owner = Devlegate(config)
    with owner._lock():
        with pytest.raises(ValueError, match="installation is settled; continue"):
            admit(owner, "T-1")
    assert owner._state.get("ticket_reset") is None
    # Continue the exact settled cut, release its scratch/custody evidence, and
    # renew the target without ever launching this first installed execution.
    git(owner.repo, "commit", "--allow-empty", "-m", "renew installed target")
    git(owner.repo, "push", "origin", "HEAD:main")
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    assert run_test_iteration(owner) == 0
    assert run_test_iteration(owner) == 0
    assert owner._state["execution_id"] != first_execution
    source = ResourceBinding.for_execution(
        owner.recovery_workspace_manager("T-1"), first_execution,
    )
    checkpoint = source._expected_head()
    source.require_unlaunched_install(checkpoint)
    ref = str(source.intent["ref"])
    original_git = runtime._git

    def ref_ack(repo, *args, **kwargs):
        result = original_git(repo, *args, **kwargs)
        if args[0] == "update-ref" and ref in args and repo == owner.repo:
            raise ProcessLoss()
        return result

    with monkeypatch.context() as fault:
        fault.setattr(runtime, "_git", ref_ack)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    pending = owner._runtime_store.pending_application(reviewed.resource_generation)
    assert pending.source_execution == first_execution
    assert pending.checkpoint == checkpoint != pending.candidate
    assert git(owner.repo, "rev-parse", ref).stdout.strip() == pending.candidate
    owner = Devlegate(config)
    with owner._lock():
        assert admit(owner, "T-1")["accepted"]
        if cut == "ref":
            advance(owner)
        else:
            original_effect = retirement._apply_retirement_effect
            selected = "worktree" if cut == "reset-worktree-ack" else "local"

            def retirement_ack(*args, **kwargs):
                result = original_effect(*args, **kwargs)
                if args[2] == selected:
                    raise ProcessLoss()
                return result

            with monkeypatch.context() as fault:
                fault.setattr(retirement, "_apply_retirement_effect", retirement_ack)
                with pytest.raises(ProcessLoss):
                    advance(owner)
            assert (owner._state["ticket_reset"]["retirement"]["head"]
                    == pending.candidate)
    if cut != "ref":
        owner = Devlegate(config)
        with owner._lock():
            advance(owner)
    assert owner._state["ticket_reset"]["status"] == "queued"
    assert not source.manager.path.exists()
    assert owner._runtime_store.installation(pending.attempt)[2] is False
    for execution, head in ((first_execution, checkpoint),
                            (pending.execution_id, pending.candidate)):
        assert git(owner.repo, "rev-parse",
                   f"refs/devlegate/executions/T-1/{execution}").stdout.strip() == head


@pytest.mark.parametrize("change", ["edit", "unrelated", "delete", "move"])
def test_bound_ticket_continuity_across_control_history(tmp_path, monkeypatch, change):
    repo, config, state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    control = next((state / "worktrees").glob("*/control"))
    admitted = git(control, "rev-parse", "HEAD").stdout.strip()
    ticket = control / "kanban/todo/T-1.md"
    original = ticket.read_text()
    body = original.split("---", 2)[2].lstrip("\r\n")
    if change in {"delete", "move"}:
        if change == "delete":
            ticket.unlink()
        else:
            ticket.rename(control / "kanban/backlog/T-1.md")
        git(control, "add", "-A")
        git(control, "commit", "-m", "withdraw active ticket")
        if change == "move":
            (control / "kanban/backlog/T-1.md").unlink()
        ticket.write_text(original + "replacement\n")
    elif change == "edit":
        ticket.write_text(original + "amendment\n")
    else:
        (control / "unrelated.txt").write_text("unrelated\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "update control")
    candidate = git(control, "rev-parse", "HEAD").stdout.strip()

    def prove():
        owner._prove_bound_ticket_descendant(
            candidate, admitted, "T-1", body, allow_amendment=True,
        )

    if change in {"delete", "move"}:
        with pytest.raises(WorkflowBlockedError, match="withdrawn or moved"):
            prove()
    else:
        prove()


@pytest.mark.parametrize("initial_state", ["backlog", "todo"])
def test_unbound_amendment_rechecks_dependencies_before_fresh_admission(
    tmp_path, monkeypatch, initial_state,
):
    repo, config, state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    control = next((state / "worktrees").glob("*/control"))
    if initial_state == "backlog":
        git(control, "mv", "kanban/todo/T-1.md", "kanban/backlog/T-1.md")
        git(control, "commit", "-m", "defer unbound ticket")
    (control / "kanban/backlog/D-1.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Dependency"\n---\nwork\n'
    )
    ticket = control / f"kanban/{initial_state}/T-1.md"
    ticket.write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Amended"\n'
        '"depends_on":\n  - "D-1"\n---\nCurrent requirements.\n'
    )
    git(control, "add", "-A")
    git(control, "commit", "-m", "amend dependency and requirements")
    if initial_state == "backlog":
        git(control, "mv", "kanban/backlog/T-1.md", "kanban/todo/T-1.md")
        git(control, "commit", "-m", "schedule amended ticket")
    git(control, "push", "origin", "devlegate/control")
    owner = Devlegate(config)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: pytest.fail("launch"))
    assert run_test_iteration(owner) == 0
    assert not ExecutionReportStore(control).list("T-1")

    ticket = control / "kanban/todo/T-1.md"
    ticket.write_text(ticket.read_text().replace('"depends_on":\n  - "D-1"\n', ""))
    git(control, "add", "kanban/todo/T-1.md")
    git(control, "commit", "-m", "remove dependency")
    git(control, "push", "origin", "devlegate/control")
    admitted_head = git(control, "rev-parse", "HEAD").stdout.strip()

    def worker(_workspace, prompt, **_kwargs):
        assert "Current requirements." in prompt
        assert "## Historical Review Feedback" not in prompt
        assert owner._execution_admission().admitted_control == admitted_head
        return completed()

    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0


@pytest.mark.parametrize("decision", [
    "accept", "rework", "stale", "stale-rework", "bad-accept", "changed-accept",
])
def test_running_amendment_publishes_and_reviews_current_spec(
    tmp_path, monkeypatch, decision,
):
    repo, config, state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    architect = tmp_path / "architect"
    git(tmp_path, "clone", tmp_path / "remote.git", architect)
    git(architect, "config", "user.email", "test@example.com")
    git(architect, "config", "user.name", "Test User")
    git(architect, "switch", "-c", "curator", "origin/devlegate/control")
    admitted = {}

    def first(workspace, prompt, **_kwargs):
        admitted["control"] = owner._execution_admission().admitted_control
        admitted["execution"] = owner._state["execution_id"]
        assert "Amended requirements" not in prompt
        ticket = architect / "kanban/todo/T-1.md"
        ticket.write_text(ticket.read_text() + "\nAmended requirements.\n")
        git(architect, "add", "-A")
        git(architect, "commit", "-m", "amend running ticket")
        git(architect, "push", "origin", "HEAD:refs/heads/devlegate/control")
        (workspace.path / "implementation.txt").write_text("checkpoint\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", first)
    assert run_test_iteration(owner) == 0
    control = next((state / "worktrees").glob("*/control"))
    report = ExecutionReportStore(control).list("T-1")[0]
    assert report.control_head == admitted["control"]
    assert report.execution_id == admitted["execution"]
    assert "Amended requirements." in (control / "kanban/review/T-1.md").read_text()

    artifact = control / "reviews" / "T-1" / f"{report.execution_id}.md"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(
        f"# {'REWORK' if decision in {'rework', 'stale-rework'} else 'ACCEPT'}\n"
        "Address amended requirements.\n"
    )
    if decision == "bad-accept":
        artifact.write_text("# REWORK\nThis does not accept the current spec.\n")
    if decision in {"stale", "stale-rework"}:
        ticket = control / "kanban/review/T-1.md"
        ticket.write_text(ticket.read_text() + "\nUnreviewed B2.\n")
        git(control, "add", "kanban/review/T-1.md")
        git(control, "commit", "-m", "change review specification")
    destination = "todo" if decision in {"rework", "stale-rework"} else "accepted"
    git(control, "mv", "kanban/review/T-1.md", f"kanban/{destination}/T-1.md")
    if decision == "changed-accept":
        accepted = control / "kanban/accepted/T-1.md"
        accepted.write_text(accepted.read_text() + "\nUnreviewed requirements.\n")
        git(control, "add", "kanban/accepted/T-1.md")
    git(control, "add", str(artifact.relative_to(control)))
    git(control, "commit", "-m", "review amended ticket")
    git(control, "push", "origin", "devlegate/control")

    if decision in {"accept", "bad-accept", "changed-accept"}:
        from devlegate.execution_provenance import (
            ExecutionProvenanceError,
            resolve_accepted_execution_report,
        )

        def historical_acceptance():
            return resolve_accepted_execution_report(
                control, git(control, "rev-parse", "HEAD").stdout.strip(),
                git(control, "rev-parse", "HEAD^").stdout.strip(), [report],
                todo_path=owner.todo_path, review_path=owner.review_path,
                accepted_path=owner.accepted_path,
                runner=owner._git_runtime,
            )

        if decision == "accept":
            assert historical_acceptance() == report
        else:
            with pytest.raises(ExecutionProvenanceError):
                historical_acceptance()

    if decision in {"accept", "stale", "stale-rework", "bad-accept", "changed-accept"}:
        monkeypatch.setattr(
            owner._workers, "run", lambda *_a, **_k: pytest.fail("duplicate worker")
        )
        if decision in {"stale", "stale-rework", "bad-accept", "changed-accept"}:
            with pytest.raises(
                DevlegateError,
                match=(
                    "review content changed|review disposition history|"
                    "review specification changed|"
                    "no applicable retained review relation|no live ACCEPT relation"
                ),
            ):
                run_test_iteration(owner)
            assert not (control / "kanban/done/T-1.md").exists()
            return
        assert run_test_iteration(owner) == 0
        assert (control / "kanban/done/T-1.md").is_file()
        assert len(ExecutionReportStore(control).list("T-1")) == 1
        return

    def rework(workspace, prompt, **_kwargs):
        assert owner._state["execution_id"] != report.execution_id
        assert "Amended requirements." in prompt
        assert "Address amended requirements." in prompt
        assert (workspace.path / "implementation.txt").read_text() == "checkpoint\n"
        return completed()

    monkeypatch.setattr(owner._workers, "run", rework)
    assert run_test_iteration(owner) == 0
    assert len(ExecutionReportStore(control).list("T-1")) == 2


@pytest.mark.parametrize(
    "scenario", ["valid", "missing", "invalid", "race", "dependency"],
)
def test_owner_admits_amended_continuation_with_historical_review(
    tmp_path, monkeypatch, scenario,
):
    repo, config, state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def first(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("checkpoint\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", first)
    assert run_test_iteration(owner) == 0
    control = next((state / "worktrees").glob("*/control"))
    report = ExecutionReportStore(control).list("T-1")[0]
    original_admission = owner._execution_admission()
    artifact = control / "reviews" / "T-1" / f"{report.execution_id}.md"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(
        "<!-- devlegate-review-v1\n"
        "ticket: T-1\n"
        f"execution: {report.execution_id}\n"
        f"checkpoint: {report.workspace_head}\n"
        f"control: {report.control_head}\n"
        "disposition: rework\n-->\nReview of original specification.\n"
    )
    if scenario == "invalid":
        artifact.write_text(artifact.read_text().replace(report.execution_id, "f" * 32))
    git(control, "mv", "kanban/review/T-1.md", "kanban/backlog/T-1.md")
    if scenario == "missing":
        artifact.unlink()
    else:
        git(control, "add", str(artifact.relative_to(control)))
    git(control, "commit", "-m", "defer reviewed ticket")
    if scenario == "valid":
        git(control, "push", "origin", "devlegate/control")
        with owner._lock():
            deferred_head, _remote = owner.recovery_sync_control()
        deferred = owner._runtime_store.disposition(report.execution_id)
        assert deferred is not None
        assert deferred.applicability == "deferred"
        assert deferred.verified_through == deferred_head
        assert owner._execution_admission() == original_admission
    ticket = control / "kanban/backlog/T-1.md"
    ticket.write_text(ticket.read_text() + "\nAmended requirements.\n")
    if scenario == "dependency":
        ticket.write_text(ticket.read_text().replace(
            "\n---\n", '\n"depends_on":\n  - "D-1"\n---\n', 1,
        ))
        (control / "kanban/backlog/D-1.md").write_text(
            '---\n"type": "devlegate.ticket"\n"title": "Dependency"\n---\nwork\n'
        )
    git(control, "add", "kanban/backlog")
    git(control, "commit", "-m", "amend ticket")
    for ticket_id in ("T-2", "T-3", "T-4"):
        (control / f"kanban/backlog/{ticket_id}.md").write_text(
            '---\n"type": "devlegate.ticket"\n"title": "Other work"\n'
            '"depends_on":\n  - "T-1"\n---\nwork\n'
        )
    git(control, "add", "kanban/backlog")
    git(control, "commit", "-m", "add independently scheduled tickets")
    for source, target, other in (
        ("backlog", "todo", "T-2"), ("todo", "backlog", "T-3"),
        ("backlog", "todo", "T-4"),
    ):
        git(control, "mv", f"kanban/{source}/T-1.md", f"kanban/{target}/T-1.md")
        git(control, "mv", f"kanban/backlog/{other}.md", "kanban/todo/")
        git(control, "commit", "-m", f"move amended ticket to {target}")
    git(control, "push", "origin", "devlegate/control")

    if scenario == "dependency":
        monkeypatch.setattr(
            owner._workers, "run", lambda *_a, **_k: pytest.fail("unmet dependency"),
        )
        assert run_test_iteration(owner) == 0
        assert len(ExecutionReportStore(control).list("T-1")) == 1
        return

    if scenario in {"missing", "invalid"}:
        monkeypatch.setattr(
            owner._workers, "run", lambda *_a, **_k: pytest.fail("launch")
        )
        with pytest.raises(DevlegateError, match="curator review"):
            run_test_iteration(owner)
        assert len(ExecutionReportStore(control).list("T-1")) == 1
        return

    if scenario == "race":
        with monkeypatch.context() as patch:
            patch.setattr(
                owner, "_stop_before_admission",
                lambda: owner._state.get("phase") == "agent_pending",
            )
            assert run_test_iteration(owner) == 0
        ticket = control / "kanban/todo/T-1.md"
        ticket.write_text(ticket.read_text() + "\nUnadmitted B2.\n")
        git(control, "add", "kanban/todo/T-1.md")
        git(control, "commit", "-m", "race pending admission")
        git(control, "push", "origin", "devlegate/control")
        pending = Devlegate(config)
        monkeypatch.setattr(
            pending._workers, "run", lambda *_a, **_k: pytest.fail("launch")
        )
        with pytest.raises(DevlegateError):
            run_test_iteration(pending)
        assert len(ExecutionReportStore(control).list("T-1")) == 1
        return

    def amended_worker(workspace, prompt, **_kwargs):
        successor = owner._execution_admission()
        assert successor.cycle_id == original_admission.cycle_id
        assert successor.predecessor_id == original_admission.execution_id
        assert successor.admitted_spec_blob != original_admission.admitted_spec_blob
        assert owner._state["execution_id"] != report.execution_id
        assert owner._state["rework_provenance"]["amended_continuation"] is True
        assert "Amended requirements." in prompt
        assert "## Historical Review Feedback" in prompt
        assert "not a review of the current assigned work" in prompt
        assert "Review of original specification." in prompt
        assert (workspace.path / "implementation.txt").read_text() == "checkpoint\n"
        assert owner._state["rework_provenance"]["previous_report_checkpoint"] == (
            report.workspace_head
        )
        return completed()

    monkeypatch.setattr(owner._workers, "run", amended_worker)
    assert run_test_iteration(owner) == 0
    reports = ExecutionReportStore(control).list("T-1")
    assert len(reports) == 2
    new_report = next(
        item for item in reports if item.execution_id != report.execution_id
    )
    assert new_report.control_head != report.control_head
    assert owner._runtime_store.execution(report.execution_id) == original_admission
    assert (control / "kanban/review/T-1.md").read_text().endswith(
        "Amended requirements.\n"
    )
    assert artifact.read_text().endswith("Review of original specification.\n")

    import json

    from devlegate.inspection import inspect_object
    from devlegate.worker_prompt import worker_prompt_artifact_path

    journal = worker_prompt_artifact_path(owner.state_dir, new_report.execution_id)
    payload = json.loads(journal.read_text())
    view = inspect_object(
        owner, "execution", new_report.execution_id, include_prompt=True,
    )
    prompt = view["observation"]["worker_prompt"]
    assert prompt["status"] == "present", prompt
    assert prompt["review_binding"] == "historical"
    assert prompt["text"] == payload["prompt"]

    payload["review_publication"] = new_report.control_head
    journal.write_text(json.dumps(payload))
    rejected = inspect_object(
        owner, "execution", new_report.execution_id, include_prompt=True,
    )
    assert rejected["observation"]["report"] == view["observation"]["report"]
    prompt = rejected["observation"]["worker_prompt"]
    assert prompt["status"] == "unavailable" and "review binding" in prompt["reason"]
    assert "text" not in prompt


@pytest.fixture
def interrupted_rework(tmp_path, monkeypatch):
    repo, config, state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def first(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("reviewed\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", first)
    assert run_test_iteration(owner) == 0
    control = next((state / "worktrees").glob("*/control"))
    report = ExecutionReportStore(control).list("T-1")[0]
    artifact = control / "reviews" / "T-1" / f"{report.execution_id}.md"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(
        "<!-- devlegate-review-v1\n"
        "ticket: T-1\n"
        f"execution: {report.execution_id}\n"
        f"checkpoint: {report.workspace_head}\n"
        f"control: {report.control_head}\n"
        "disposition: rework\n-->\nKeep all interrupted progress.\n"
    )
    git(control, "mv", "kanban/review/T-1.md", "kanban/todo/T-1.md")
    git(control, "add", str(artifact.relative_to(control)))
    git(control, "commit", "-m", "request rework")
    git(control, "push", "origin", "devlegate/control")

    def lost_worker(workspace, prompt, *, execution_id, identity_handler, **kwargs):
        assert "Keep all interrupted progress." in prompt
        boundary = owner._workers.containment_provider.create(kwargs["launch_id"])
        helper = boundary.spawn(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            start_new_session=True,
        )
        try:
            identity_handler(_capture_worker_identity(
                helper, execution_id, boundary.identity,
            ))
            boundary.acknowledge_identity()
            (workspace.path / "implementation.txt").write_text("dirty tracked WIP\n")
            (workspace.path / "untracked.txt").write_text("dirty untracked WIP\n")
            (workspace.path / "staged.txt").write_text("staged WIP\n")
            git(workspace.path, "add", "staged.txt")
            (workspace.path / "staged.txt").write_text("unstaged WIP\n")
            with (owner.repo / ".git/info/exclude").open("a") as exclude:
                exclude.write("\nignored-cache\n")
            (workspace.path / "ignored-cache").write_text("ignored WIP\n")
        finally:
            os.killpg(helper.pid, signal.SIGKILL)
            helper.wait(timeout=10)
            assert boundary.wait_empty(5)
            boundary.destroy()
        raise ProcessLoss()

    monkeypatch.setattr(owner._workers, "run", lost_worker)
    with pytest.raises(ProcessLoss):
        run_test_iteration(owner)
    prior = owner._execution_generation_binding()
    assert owner._state["phase"] == "agent_running"
    assert prior.require_local(clean=False).head == owner._state["execution_start_head"]
    assert owner._state["transfer_progress"] is None
    assert not prior.worker_attempt().settled
    return owner, config, prior, copy.deepcopy(owner._state["rework_provenance"])


@pytest.mark.parametrize("boundary", ["before-effect", "receipt"])
def test_rework_process_loss_replays_same_admitted_handoff(
    interrupted_rework, monkeypatch, boundary,
):
    owner, config, prior, review = interrupted_rework
    owner._require_handoff_worker_retirement(prior)
    old_head = git(prior.manager.path, "rev-parse", "HEAD").stdout.strip()
    original_handoff = ResourceBinding.prepare_handoff

    def handoff(binding, predecessor, **kwargs):
        if boundary == "receipt":
            original_handoff(binding, predecessor, **kwargs)
        raise ProcessLoss()

    monkeypatch.setattr(ResourceBinding, "prepare_handoff", handoff)
    resumed = Devlegate(config)
    with pytest.raises(ProcessLoss):
        run_test_iteration(resumed)
    admitted = resumed._resource_intent()
    assert admitted["execution_id"] != prior.intent["execution_id"]
    assert admitted["generation"] == prior.intent["generation"]
    assert admitted["predecessor_execution"] == prior.intent["execution_id"]
    assert "predecessor_generation" not in admitted
    assert resumed._state["phase"] == "agent_pending"
    assert resumed._state["rework_provenance"] == review
    assert git(prior.manager.path, "rev-parse", "HEAD").stdout.strip() == old_head
    assert prior.worker_attempt().settled
    monkeypatch.setattr(ResourceBinding, "prepare_handoff", original_handoff)

    # Safe unrelated control drift must not mask replay of authorized worker WIP.
    control = owner.control_worktree
    (control / "unrelated.txt").write_text("unrelated control descendant\n")
    git(control, "add", "unrelated.txt")
    git(control, "commit", "-m", "unrelated control descendant")
    git(control, "push", "origin", "devlegate/control")

    # Repeated pre-launch restart must neither admit nor publish another generation.
    for _ in range(2):
        pending = Devlegate(config)
        with monkeypatch.context() as patch:
            patch.setattr(pending, "_stop_before_admission", lambda: True)
            assert run_test_iteration(pending) == 0
        assert pending._resource_intent() == admitted

    final = Devlegate(config)
    launches = []

    def worker(workspace, prompt, **_kwargs):
        launches.append(final._state["execution_id"])
        assert "Keep all interrupted progress." in prompt
        assert workspace.path == prior.manager.path
        assert (workspace.path / "implementation.txt").read_text() == (
            "dirty tracked WIP\n"
        )
        assert (workspace.path / "untracked.txt").read_text() == "dirty untracked WIP\n"
        assert git(workspace.path, "show", ":staged.txt").stdout == "staged WIP\n"
        assert (workspace.path / "staged.txt").read_text() == "unstaged WIP\n"
        assert (workspace.path / "ignored-cache").read_text() == "ignored WIP\n"
        assert git(workspace.path, "rev-parse", "HEAD").stdout.strip() == old_head
        return completed()

    monkeypatch.setattr(final._workers, "run", worker)
    monkeypatch.setattr(
        ReworkTransfer, "prepare",
        lambda *_a: pytest.fail("duplicate review evidence publication"),
    )
    assert run_test_iteration(final) == 0
    assert launches == [admitted["execution_id"]]
    assert final._resource_intent() == admitted
    assert final._state["rework_provenance"] == review
    head = git(prior.manager.path, "rev-parse", "HEAD").stdout.strip()
    assert head != old_head
    parents = git(prior.manager.path, "show", "-s", "--format=%P", head).stdout.strip()
    assert parents == admitted["base"]
    report = ExecutionReportStore(final.control_worktree).read(
        "T-1", admitted["execution_id"],
    )
    remote = git(owner.repo, "ls-remote", "origin", report.publication_ref)
    assert remote.stdout.split()[0] == head
    assert not git(
        owner.repo, "ls-remote", "origin", f"refs/heads/{prior.manager.branch}",
        "refs/devlegate/publication/*",
    ).stdout
    # Completed lifecycle replay cannot launch a duplicate worker.
    again = Devlegate(config)
    monkeypatch.setattr(
        again._workers, "run", lambda *_a, **_k: pytest.fail("duplicate")
    )
    assert run_test_iteration(again) == 0
    assert Path(admitted["path"]).joinpath("untracked.txt").read_text() == (
        "dirty untracked WIP\n"
    )


@pytest.mark.parametrize("observation", ["matching-live", "indeterminate"])
def test_pending_rework_retry_reobserves_predecessor_worker(
    interrupted_rework, monkeypatch, observation,
):
    _owner, config, prior, _review = interrupted_rework
    resumed = Devlegate(config)
    with monkeypatch.context() as patch:
        patch.setattr(resumed, "_prepare_execution_workspace",
                      lambda _plan: (_ for _ in ()).throw(ProcessLoss()))
        with pytest.raises(ProcessLoss):
            run_test_iteration(resumed)
    admitted = resumed._resource_intent()
    pending = Devlegate(config)
    assert pending._state["worker_identity"] is None
    monkeypatch.setattr(pending._workers, "observe", lambda _identity: observation)
    monkeypatch.setattr(
        pending._workers, "run", lambda *_a, **_k: pytest.fail("launch")
    )
    with pytest.raises(
        (DevlegateError, ExecutionWorkspaceError), match="absence is unproven"
    ):
        run_test_iteration(pending)
    assert pending._resource_intent() == admitted
    assert (prior.manager.path / "untracked.txt").read_text() == "dirty untracked WIP\n"
    assert prior.worker_attempt().settled


def test_repeated_rework_process_loss_keeps_workspace_and_exact_execution(
    interrupted_rework, monkeypatch,
):
    owner, config, prior, review = interrupted_rework
    generation = prior.intent
    for _ in range(2):
        resumed = Devlegate(config)
        monkeypatch.setattr(resumed._workers, "run", owner._workers.run)
        with pytest.raises(ProcessLoss):
            run_test_iteration(resumed)
        current = resumed._resource_intent()
        assert current["predecessor_execution"] == generation["execution_id"]
        assert current["generation"] == generation["generation"]
        assert current["path"] == generation["path"]
        assert current["execution_id"] != generation["execution_id"]
        assert resumed._state["rework_provenance"] == review
        assert current["predecessor_execution"] != review["previous_execution_id"]
        generation = current


def test_pending_rework_handoff_rejects_altered_control_lineage(
    interrupted_rework, monkeypatch,
):
    owner, config, prior, _review = interrupted_rework
    resumed = Devlegate(config)
    with monkeypatch.context() as patch:
        patch.setattr(
            resumed, "_stop_before_admission",
            lambda: resumed._state.get("phase") == "agent_pending",
        )
        assert run_test_iteration(resumed) == 0
    admitted = resumed._resource_intent()
    control = owner.control_worktree
    ticket = control / "kanban/todo/T-1.md"
    ticket.write_text(ticket.read_text() + "\nChanged assignment.\n")
    git(control, "add", "kanban/todo/T-1.md")
    git(control, "commit", "-m", "alter pending ticket")
    git(control, "push", "origin", "devlegate/control")
    pending = Devlegate(config)
    monkeypatch.setattr(
        pending._workers, "run", lambda *_a, **_k: pytest.fail("launch")
    )
    with pytest.raises(DevlegateError):
        run_test_iteration(pending)
    assert pending._resource_intent() == admitted
    assert (prior.manager.path / "untracked.txt").read_text() == "dirty untracked WIP\n"


def test_owner_sync_acquires_rework_relation_and_reuses_it(
    multi_commit_rework, monkeypatch,
):
    _owner, config, report = multi_commit_rework
    restarted = Devlegate(config)
    with restarted._lock():
        first_head, _remote = restarted.recovery_sync_control()
    stored = restarted._runtime_store.disposition(report.execution_id)
    assert stored is not None
    assert (stored.disposition, stored.applicability) == ("rework", "applicable")
    assert stored.verified_through == first_head
    publication = restarted._runtime_store.publication(report.execution_id)
    assert publication is not None
    control = restarted.control_worktree
    (control / "unrelated-control.txt").write_text("forward\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "unrelated control change")
    git(control, "push", "origin", "devlegate/control")
    calls = []
    real = restarted._git_runtime

    def counting(repo, *args, **kwargs):
        calls.append(args)
        return real(repo, *args, **kwargs)

    monkeypatch.setattr(restarted, "_git_runtime", counting)
    with restarted._lock():
        second_head, _remote = restarted.recovery_sync_control()
    advanced = restarted._runtime_store.disposition(report.execution_id)
    assert advanced.verified_through == second_head
    assert advanced.applicability == "applicable"
    ranges = [
        argument for call in calls for argument in call
        if isinstance(argument, str) and ".." in argument
    ]
    # Only the unobserved interval is inspected; the publication origin is not
    # walked again and an unchanged head does no history work at all.
    assert any(item.startswith(f"{first_head}..") for item in ranges)
    assert not any(
        item.startswith(f"{publication.publication_commit}..") for item in ranges
    )
    sync_calls = len(calls)
    from devlegate.review_provenance import resolve_rework_review

    with restarted._lock():
        calls.clear()
        old_binding = resolve_rework_review(
            control, second_head, publication.publication_commit, report,
            workflow_paths=restarted._workflow_paths(), runner=counting,
        )
        old_calls = len(calls)
        calls.clear()
        restarted._observe_review_dispositions(second_head)
        assert not calls
        for _ in range(2):
            _decision, binding = restarted._reuse_rework_disposition(
                report, reviewed_blob=stored.reviewed_spec_blob,
                current_blob=stored.current_spec_blob, amended=False,
                control_head=second_head,
            )
            assert binding == old_binding
        new_calls = len(calls)
        assert not any("log" in call or "rev-list" in call for call in calls)
        assert new_calls <= 6
    print(
        f"rework same-head: historical single resolution={old_calls} Git; "
        f"two relation resolutions={new_calls} Git; "
        f"forward owner sync={sync_calls} Git "
        "(includes independent synchronization proofs)"
    )
    prompts = []

    def worker(_workspace, prompt, **_kwargs):
        prompts.append(prompt)
        return completed()

    monkeypatch.setattr(restarted._workers, "run", worker)
    assert run_test_iteration(restarted) == 0
    assert prompts and "Keep both implementation commits." in prompts[0]
    retained = restarted._runtime_store.disposition(report.execution_id)
    assert retained.decision_commit == stored.decision_commit


@pytest.mark.parametrize("evidence", ["review", "report", "report-artifact"])
def test_live_rework_refuses_damaged_and_restored_review_artifact(
    multi_commit_rework, monkeypatch, evidence,
):
    _owner, config, report = multi_commit_rework
    restarted = Devlegate(config)
    with restarted._lock():
        baseline, _remote = restarted.recovery_sync_control()
    control = restarted.control_worktree
    artifact = control / (
        f"reviews/T-1/{report.execution_id}.md" if evidence == "review"
        else f"executions/T-1/{report.execution_id}."
        + ("json" if evidence == "report" else "md")
    )
    original = artifact.read_text()

    def publish(message):
        git(control, "add", "-A")
        git(control, "commit", "-m", message)
        git(control, "push", "origin", "devlegate/control")

    if evidence == "review":
        artifact.unlink()
    else:
        artifact.write_text(original + "tampered\n")
    publish("damage review artifact")
    with restarted._lock():
        restarted.recovery_sync_control()
    retained = restarted._runtime_store.disposition(report.execution_id)
    assert retained.verified_through == baseline
    # Same-byte restoration cannot repair the observed removal of authority.
    artifact.write_text(original)
    publish("restore review artifact")
    with restarted._lock():
        restarted.recovery_sync_control()
    assert (
        restarted._runtime_store.disposition(report.execution_id).verified_through
        == baseline
    )
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("unsafe worker")
    )
    with pytest.raises(WorkflowBlockedError):
        run_test_iteration(restarted)


@pytest.mark.parametrize("subject", ["exact", "equal-checkpoint-rework", "missing"])
def test_pending_acceptance_replays_exact_real_generation(
    tmp_path, monkeypatch, subject,
):
    repo, config, _state = control_fixture(tmp_path)
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)

    def first_worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("implementation\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", first_worker)
    assert run_test_iteration(owner) == 0
    first = owner._published_report(owner._state["execution_id"])[1]
    publish_rework(owner, first)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: completed())
    assert run_test_iteration(owner) == 0
    second = owner._published_report(owner._state["execution_id"])[1]
    assert first.execution_id != second.execution_id
    assert first.workspace_head == second.workspace_head
    control = owner.control_worktree
    git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
    git(control, "commit", "-m", "accept second same-checkpoint generation")
    git(control, "push", "origin", "devlegate/control")
    with monkeypatch.context() as patch:
        def lose_process(*_args, **_kwargs):
            raise ProcessLoss

        patch.setattr(owner, "_integrate_accepted", lose_process)
        with pytest.raises(ProcessLoss):
            run_test_iteration(owner)
    pending = owner._state["delivery"]
    assert pending["execution_id"] == second.execution_id
    assert owner._runtime_store.disposition(second.execution_id).disposition == "accept"
    if subject == "equal-checkpoint-rework":
        import sqlite3

        with sqlite3.connect(owner._runtime_store.path) as connection:
            with pytest.raises(sqlite3.IntegrityError, match="monotonic"):
                connection.execute("UPDATE delivery SET execution_id = ?",
                                   (first.execution_id,))
        assert owner._runtime_store.load()["delivery"] == pending
    restarted = Devlegate(config)
    if subject == "missing":
        original = restarted._runtime_store.disposition
        monkeypatch.setattr(
            restarted._runtime_store, "disposition",
            lambda execution: None if execution == second.execution_id
            else original(execution),
        )
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("duplicate worker"),
    )
    before_product = git(repo, "ls-remote", "origin", "refs/heads/main").stdout
    if subject != "missing":
        assert run_test_iteration(restarted) == 0
        assert (control / "kanban/done/T-1.md").is_file()
        assert restarted._state.get("delivery") is None
    else:
        with pytest.raises(WorkflowBlockedError, match="exact ACCEPT relation"):
            run_test_iteration(restarted)
        assert git(repo, "ls-remote", "origin", "refs/heads/main").stdout == (
            before_product
        )
        assert not (control / "kanban/done/T-1.md").exists()


@pytest.mark.parametrize("missing", ["publication", "disposition"])
def test_pending_rework_requires_retained_subject_before_workspace_effect(
    multi_commit_rework, monkeypatch, missing,
):
    owner, config, source = multi_commit_rework
    with monkeypatch.context() as patch:
        patch.setattr(
            owner, "_stop_before_admission",
            lambda: owner._state.get("phase") == "agent_pending",
        )
        assert run_test_iteration(owner) == 0
    restarted = Devlegate(config)
    read = getattr(restarted._runtime_store, missing)
    monkeypatch.setattr(
        restarted._runtime_store, missing,
        lambda execution: None if execution == source.execution_id else read(execution),
    )
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("unsafe worker"),
    )
    before = git(owner.repo, "show-ref").stdout
    with pytest.raises(WorkflowBlockedError, match="publication|REWORK relation"):
        run_test_iteration(restarted)
    assert git(owner.repo, "show-ref").stdout == before
