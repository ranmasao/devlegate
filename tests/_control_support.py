# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: F401, I001

"""Shared control-plane fixture and implementation-seam source.

Semantic ``test_control_*`` modules own the scheduler, workspace, recovery,
and cross-layer selections. This module owns their expensive Git/control
helpers only and is not itself a pytest collection target.
"""

import copy

import dataclasses

import hashlib

import json

import os

import shutil

import signal

import sqlite3

import subprocess

import sys

import threading

import time

from pathlib import Path

import pytest

from git_support import clone_world, control_publisher

from runtime_helpers import run_test_iteration

from service_harness import LiveService

import devlegate.execution_workspace as execution_workspace

import devlegate.runtime as runtime

from devlegate.cli import Devlegate, DevlegateError

from devlegate.execution_result import (
    ExecutionReport,
    ExecutionReportStore,
    build_execution_report,
)

from devlegate.execution_workspace import (
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
    parse_worktree_porcelain,
)

from devlegate.host_installation import HostInstallation

from devlegate.host_installation import write as write_installation

from devlegate.project_registry import ProjectRegistry

from devlegate.runtime import BlockedReason, WorkflowBlockedError, _todo_fingerprint

from devlegate.worker_egress import WorkerClaim, WorkerRunResult

from devlegate.worker_supervisor import (
    WorkerAdmissionClosed,
    WorkerProcessIdentity,
    _capture_worker_identity,
    observe_worker_identity,
)

def git(cwd, *args):
    return subprocess.run(
        ["git", *map(str, args)],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=True,
    )

def state_payload(state_dir):
    database = next(state_dir.glob("*.sqlite3"))
    connection = sqlite3.connect(database)
    payload = connection.execute(
        "SELECT payload FROM runtime_state WHERE id = 1"
    ).fetchone()[0]
    connection.close()
    return json.loads(payload)

def state_admission(state_dir, execution_id=None):
    from devlegate.runtime_store import SQLiteRuntimeStore

    database = next(state_dir.glob("*.sqlite3"))
    store = SQLiteRuntimeStore(state_dir, database.stem)
    return (store.execution(execution_id) if execution_id is not None
            else store.observe_operation().admission)

def admit_binding(engine, binding, *, preceding_execution=None):
    """Fixture admission uses the same owner transaction as ordinary work."""
    intent, manager = binding.intent, binding.manager
    engine._save_state(
        "agent_pending", clear_execution=True, clear_pre_worker_generation=True,
        admission=engine._admission_request(
            binding, preceding_execution=preceding_execution,
        ),
        resource=binding,
        execution_id=intent["execution_id"], execution_base_head=intent["base"],
        execution_branch=manager.branch, execution_path=str(manager.path),
        execution_resource_generation=intent["generation"],
        execution_remote_head=intent["prior_remote"],
        local_head=intent["base"], remote_head=intent["base"], changed_paths="",
        control_head=intent["control"], worker_identity=None,
    )

def persist_pending_admission(engine):
    """Stop the real ordinary owner after SQL admission and before preparation."""
    from unittest.mock import patch

    class AdmissionPause(BaseException):
        pass

    with patch.object(
        engine, "_prepare_execution_workspace", side_effect=AdmissionPause,
    ):
        with pytest.raises(AdmissionPause):
            run_test_iteration(engine)
    return engine._execution_admission()

def admit_unprepared_execution(engine, ticket_id, execution_id, base):
    """Set up an exact admitted context for lower-boundary ownership tests.

    The authorization freezes any foreign preconditions; it is not an effect receipt.
    """
    from devlegate.resource_binding import ResourceBinding

    control = engine.control_worktree
    path = control / engine.todo_path / f"{ticket_id}.md"
    if not path.exists():
        path.write_text(
            '---\n"type": "devlegate.ticket"\n"title": "Other work"\n---\nwork\n',
        )
        git(control, "add", str(path))
        git(control, "commit", "-m", "admitted unrelated execution fixture")
    head = git(control, "rev-parse", "HEAD").stdout.strip()
    blob = git(
        control, "rev-parse", f"{head}:{engine.todo_path}/{ticket_id}.md",
    ).stdout.strip()
    binding = ResourceBinding.plan(
        ExecutionWorkspaceManager(
            engine.repo, engine.execution_worktree_root, ticket_id,
        ),
        execution_id=execution_id, base=base, control=head, ticket_blob=blob,
        remote=engine.remote_name, remote_head=None,
    )
    admit_binding(engine, binding)

def persist_agent_running(
    devlegate,
    state,
    execution_id="interrupted-old",
    *,
    checkpointed=False,
    record_start=False,
    publish=False,
    record_handoff=True,
    ticket_id="T-1",
):
    control = next((state / "worktrees").glob("*/control"))
    code_head = git(devlegate.repo, "rev-parse", "HEAD").stdout.strip()
    control_head = git(control, "rev-parse", "HEAD").stdout.strip()
    todo_fingerprint, _count = _todo_fingerprint(control, devlegate.todo_path)
    manager = ExecutionWorkspaceManager(
        devlegate.repo, devlegate.execution_worktree_root, ticket_id
    )
    from devlegate.resource_binding import ResourceBinding

    binding = ResourceBinding.plan(
        manager, execution_id=execution_id, base=code_head, control=control_head,
        ticket_blob=git(
            control, "rev-parse", f"HEAD:kanban/todo/{ticket_id}.md"
        ).stdout.strip(),
        remote="origin", remote_head=None,
    )
    admit_binding(devlegate, binding)
    workspace = binding.prepare(remote_head=None)
    if checkpointed:
        binding.begin_operation("checkpoint", {"before": workspace.head})
        (workspace.path / "prior-checkpoint.txt").write_text("prior checkpoint\n")
        git(workspace.path, "add", "prior-checkpoint.txt")
        git(workspace.path, "commit", "-m", "prior checkpoint")
        head = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
        binding.finish_operation("checkpoint", {"after": head})
        if publish:
            binding.begin_operation("publication", {"before": None, "after": head})
            git(
                workspace.path,
                "push",
                "origin",
                f"HEAD:refs/heads/{workspace.branch}",
            )
            binding.finish_operation("publication", {})
        workspace = binding.require_local(clean=True)
    execution_start_head = workspace.head if record_start else None
    devlegate._save_state(
        "agent_running",
        local_head=code_head,
        remote_head=code_head,
        changed_paths="",
        handled_remote_head=code_head,
        handled_control_head=control_head,
        handled_todo_fingerprint=todo_fingerprint,
        control_head=control_head,
        execution_base_head=code_head,
        execution_branch=workspace.branch,
        execution_path=str(workspace.path),
        execution_id=execution_id,
        execution_resource_generation=binding.intent["generation"],
        execution_remote_head=workspace.head if publish else None,
        worker_identity={
            "execution_id": execution_id,
            "pid": 1,
            "pgid": 1,
            "sid": 1,
            "boot_id": "test-prior-boot",
            "start_time": 0,
        },
        **({"execution_start_head": execution_start_head} if record_start else {}),
    )
    binding.begin_operation("worker", {"start": workspace.head})
    if record_handoff:
        binding.finish_operation("worker", {
            "identity": devlegate._state["worker_identity"],
        })
    return workspace, control

def persist_stranded_worker(
    devlegate,
    state,
    *,
    stage="worker-running",
    **kwargs,
):
    kwargs.setdefault("record_start", True)
    workspace, control = persist_agent_running(devlegate, state, **kwargs)
    devlegate._save_state("agent_running", execution_stage=stage)
    return workspace, control

def prepare_bound_publication(
    engine, *, execution_id="publication-proof", remote_head=None
):
    """Create a live, retired-worker generation ready for one checkpoint publication."""
    from devlegate.resource_binding import ResourceBinding

    manager = ExecutionWorkspaceManager(
        engine.repo, engine.execution_worktree_root, "T-1"
    )
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    control_head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    ticket_blob = git(
        engine.control_worktree, "rev-parse", "HEAD:kanban/todo/T-1.md"
    ).stdout.strip()
    binding = ResourceBinding.plan(
        manager, execution_id=execution_id, base=base, control=control_head,
        ticket_blob=ticket_blob, remote="origin", remote_head=remote_head,
    )
    admit_binding(engine, binding)
    workspace = binding.prepare(remote_head=remote_head)
    binding.begin_operation("worker", {"start": workspace.head})
    identity = {
        "execution_id": execution_id, "pid": 1, "pgid": 1, "sid": 1,
        "boot_id": "test-publication-boot", "start_time": 0,
    }
    binding.finish_operation("worker", {"identity": identity})
    binding.record_worker_retirement()
    report = dataclasses.replace(
        build_execution_report(
            execution_id=execution_id, ticket_id="T-1", code_base_head=base,
            control_head=control_head, execution_branch=workspace.branch,
            execution_path=str(workspace.path), workspace_head=workspace.head,
            run=WorkerRunResult(
                0, None, WorkerClaim("completed", "done", (), ()), None
            ),
        ),
        resource_generation=binding.intent["generation"],
    )
    engine._save_state(
        "agent_running",
        execution_id=execution_id,
        execution_base_head=base,
        execution_branch=workspace.branch,
        execution_path=str(workspace.path),
        execution_resource_generation=binding.intent["generation"],
        execution_remote_head=remote_head,
        execution_start_head=workspace.head,
        local_head=workspace.head,
        remote_head=base,
        changed_paths="implementation.txt",
        control_head=control_head,
        execution_stage="post-worker",
        pending_execution_report=report.as_dict(),
    )
    return binding, workspace


def prepare_bound_publication_with_predecessor(engine):
    from devlegate.abandonment_refs import publish_checkpoint
    from devlegate.resource_binding import ResourceBinding

    prior, workspace = prepare_bound_publication(
        engine, execution_id="publication-predecessor"
    )
    (workspace.path / "prior-change.txt").write_text("prior generation\n")
    git(workspace.path, "add", "prior-change.txt")
    predecessor = bind_checkpoint(engine, prior, workspace).after_head
    publish_checkpoint(prior, predecessor, None)

    manager = prior.manager
    base = git(engine.repo, "rev-parse", "HEAD").stdout.strip()
    control_head = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    ticket_blob = git(
        engine.control_worktree, "rev-parse", "HEAD:kanban/todo/T-1.md"
    ).stdout.strip()
    binding = ResourceBinding.plan(
        manager, execution_id="publication-successor", base=base,
        control=control_head, ticket_blob=ticket_blob, remote="origin",
        remote_head=predecessor,
    )
    binding.intent.update({
        "predecessor_execution": prior.intent["execution_id"],
        "predecessor_generation": prior.intent["generation"],
    })
    admit_binding(engine, binding, preceding_execution=prior.intent["execution_id"])
    workspace = binding.prepare_handoff(prior, remote_head=predecessor)
    binding.begin_operation("worker", {"start": workspace.head})
    identity = {
        "execution_id": binding.intent["execution_id"], "pid": 1, "pgid": 1,
        "sid": 1, "boot_id": "test-publication-boot", "start_time": 0,
    }
    binding.finish_operation("worker", {"identity": identity})
    binding.record_worker_retirement()
    report = dataclasses.replace(
        build_execution_report(
            execution_id=binding.intent["execution_id"], ticket_id="T-1",
            code_base_head=base, control_head=control_head,
            execution_branch=workspace.branch, execution_path=str(workspace.path),
            workspace_head=workspace.head,
            run=WorkerRunResult(
                0, None, WorkerClaim("completed", "done", (), ()), None
            ),
        ),
        resource_generation=binding.intent["generation"],
    )
    engine._save_state(
        "agent_running",
        execution_id=binding.intent["execution_id"],
        execution_base_head=base,
        execution_branch=workspace.branch,
        execution_path=str(workspace.path),
        execution_resource_generation=binding.intent["generation"],
        execution_remote_head=predecessor,
        execution_start_head=workspace.head,
        local_head=workspace.head,
        remote_head=base,
        changed_paths="implementation.txt",
        control_head=control_head,
        execution_stage="post-worker",
        pending_execution_report=report.as_dict(),
    )
    return binding, workspace, predecessor


def bind_checkpoint(engine, binding, workspace):
    """Record the one checkpoint operation and advance to publishing."""
    binding.begin_operation("checkpoint", {"before": workspace.head})
    manager = ExecutionWorkspaceManager(
        engine.repo, engine.execution_worktree_root, "T-1"
    )
    observed = dataclasses.replace(
        workspace,
        head=git(workspace.path, "rev-parse", "HEAD").stdout.strip(),
    )
    checkpoint = manager.checkpoint(
        observed, binding.intent["execution_id"], title="Control ticket",
        summary="bound publication proof",
    )
    binding.finish_operation("checkpoint", {
        "before": checkpoint.before_head, "after": checkpoint.after_head,
    })
    report = dataclasses.replace(
        ExecutionReport.from_dict(engine._state["pending_execution_report"]),
        workspace_head=checkpoint.after_head,
    )
    engine._save_state(
        "agent_running", execution_stage="publishing",
        pending_execution_report=report.as_dict(),
    )
    return checkpoint

def prepare_pending_publication(engine, binding, workspace, checkpoint):
    """Model the WAL and pin durable before an atomic publication effect."""
    from devlegate.abandonment_refs import create_pin
    from devlegate.resource_binding import _publish_once

    marker = f"refs/devlegate/publication/T-1/{binding.intent['execution_id']}"
    pin = binding.directory / "pins" / hashlib.sha256(marker.encode()).hexdigest()
    create_pin(binding, marker, checkpoint, replay=True)
    _publish_once(pin / "remote-intent.json", {
        "generation": binding.intent["generation"], "ref": marker,
        "before": None, "after": checkpoint,
    })
    binding.begin_operation("publication", {
        "before": None, "after": checkpoint, "acknowledgement": marker,
    })
    return marker, pin


def control_fixture(tmp_path):
    state = tmp_path / "state"
    world = clone_world(
        tmp_path,
        baseline="ticket-control",
        state=state,
    )
    config = world["working"] / ".env"
    config.write_text(
        "REMOTE_BRANCH=main\nCONTROL_BRANCH=devlegate/control\n"
        "OPENCODE_BIN=true\nOPENCODE_MODEL=fake\n"
        f"STATE_DIR={state}\n"
    )
    (world["working"] / ".git" / "info" / "exclude").open("a").write(
        "\n.env\n.registry-config/\n"
    )
    os.environ["XDG_CONFIG_HOME"] = str(world["working"] / ".registry-config")
    write_installation(
        Path(os.environ["XDG_CONFIG_HOME"]) / "devlegate" / "installation.json",
        HostInstallation("internal"),
    )
    ProjectRegistry().register("test", config)
    return world["working"], config, state

def divergent_control_heads(working, config, tmp_path):
    assert invoke(working, "control", "init", config=config).returncode == 0
    state = Path(
        next(
            line.split("=", 1)[1]
            for line in config.read_text().splitlines()
            if line.startswith("STATE_DIR=")
        )
    )
    control = next((state / "worktrees").glob("*/control"))
    base = git(control, "rev-parse", "HEAD").stdout.strip()
    (control / "local-only.txt").write_text("local\n")
    git(control, "add", "local-only.txt")
    git(control, "commit", "-m", "local control rewrite")
    from_head = git(control, "rev-parse", "HEAD").stdout.strip()
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    architect = tmp_path / "architect"
    git(working, "worktree", "add", "--detach", architect, base)
    git(architect, "config", "user.email", "test@example.com")
    git(architect, "config", "user.name", "Test User")
    (architect / "remote-only.txt").write_text("remote\n")
    git(architect, "add", "remote-only.txt")
    git(architect, "commit", "-m", "external control rewrite")
    to_head = git(architect, "rev-parse", "HEAD").stdout.strip()
    git(
        architect,
        "push",
        "--force",
        "origin",
        "HEAD:refs/heads/devlegate/control",
    )
    git(working, "worktree", "remove", "--force", architect)
    return control, from_head, to_head

def fresh_control_fixture(tmp_path):
    state = tmp_path / "state"
    world = clone_world(tmp_path, baseline="product", state=state)
    config = world["working"] / ".env"
    config.write_text(
        "REMOTE_BRANCH=main\nCONTROL_BRANCH=devlegate/control\n"
        "BACKLOG_PATH=workflow/backlog\nTODO_PATH=workflow/todo\n"
        "REVIEW_PATH=workflow/review\nDONE_PATH=workflow/done\n"
        "ACCEPTED_PATH=workflow/accepted\n"
        "ABANDONED_PATH=workflow/abandoned\n"
        "OPENCODE_BIN=true\nOPENCODE_MODEL=fake\n"
        f"STATE_DIR={state}\n"
    )
    (world["working"] / ".git" / "info" / "exclude").open("a").write(
        "\n.env\n.registry-config/\n"
    )
    return world["working"], config, state

def invoke(working, *args, config):
    args = list(args)
    if "--foreground" in args:
        args[args.index("--foreground")] = "foreground"
    elif "--once" in args:
        args[args.index("--once")] = "once"
    config_home = working / ".registry-config"
    write_installation(
        config_home / "devlegate" / "installation.json",
        HostInstallation("internal"),
    )
    ProjectRegistry(config_home / "devlegate" / "projects.json").register(
        "test", config
    )
    return subprocess.run(
        [sys.executable, "-m", "devlegate", "--env", config, *args],
        cwd=working,
        env={
            **os.environ,
            "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
            "XDG_CONFIG_HOME": str(config_home),
        },
        text=True,
        capture_output=True,
    )

def _pending_resume_fixture(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        (working / "dirty-product.txt").write_text("operator\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    (working / "dirty-product.txt").unlink()
    return devlegate, working, state


def fixture_publication(engine, path, head):
    """Model an acknowledged owner publication, rather than SHA-only adoption."""
    with engine._lock():
        binding = engine._execution_generation_binding()
        binding.require_local(clean=True)
        before = engine._execution_remote_head(binding.manager.branch)
        binding.begin_operation("publication", {"before": before, "after": head})
        git(path, "push", "origin", f"{head}:{binding.intent['remote_ref']}")
        binding.finish_operation("publication", {})


def fixture_workspace(engine, base, execution_id):
    """Admit fresh fixture resources before their first filesystem/Git effect."""
    from devlegate.resource_binding import ResourceBinding

    manager = ExecutionWorkspaceManager(
        engine.repo, engine.execution_worktree_root, "T-1"
    )
    control = engine.control_worktree
    binding = ResourceBinding.plan(
        manager, execution_id=execution_id, base=base,
        control=git(control, "rev-parse", "HEAD").stdout.strip(),
        ticket_blob=git(control, "rev-parse", "HEAD:kanban/todo/T-1.md").stdout.strip(),
        remote="origin", remote_head=None,
    )
    admit_binding(engine, binding)
    return binding.prepare(remote_head=None)


def _persist_pending_execution(
    devlegate, state, workspace, base_head, execution_id, *, start_head=None
):
    control = next((state / "worktrees").glob("*/control"))
    control_head = git(control, "rev-parse", "HEAD").stdout.strip()
    from devlegate.resource_binding import ResourceBinding
    from devlegate.runtime_store import AdmissionRequest, RuntimeStoreError

    manager = ExecutionWorkspaceManager(
        devlegate.repo, devlegate.execution_worktree_root, "T-1"
    )
    try:
        binding = ResourceBinding.for_execution(manager, execution_id)
    except ExecutionWorkspaceError:
        binding = ResourceBinding.plan(
            manager, execution_id=execution_id, base=base_head, control=control_head,
            ticket_blob=git(
                control, "rev-parse", "HEAD:kanban/todo/T-1.md",
            ).stdout.strip(),
            remote=devlegate.remote_name, remote_head=None,
        )
    try:
        devlegate._runtime_store.execution(execution_id)
    except RuntimeStoreError:
        open_cycle = devlegate._runtime_store.open_cycle("T-1")
        blob = git(
            control, "rev-parse", f"{control_head}:kanban/todo/T-1.md",
        ).stdout.strip()
        admission = AdmissionRequest(
            execution_id, "T-1", control_head, blob, base_head,
            cycle_id=open_cycle.cycle_id if open_cycle is not None else None,
        )
    else:
        admission = None
    devlegate._save_state(
        "agent_pending",
        **({"admission": admission} if admission is not None else {}),
        resource=binding if admission is not None else None,
        local_head=base_head,
        remote_head=base_head,
        changed_paths="",
        control_head=control_head,
        execution_base_head=base_head,
        execution_branch=workspace.branch,
        execution_path=str(workspace.path),
        execution_id=execution_id,
        execution_resource_generation=binding.intent["generation"],
        execution_start_head=start_head or getattr(workspace, "head", base_head),
        execution_remote_head=None,
        worker_identity=None,
    )

def _write_prior_execution_receipt(control, *, execution_id, base, path, head):
    report = build_execution_report(
        execution_id=execution_id,
        ticket_id="T-1",
        code_base_head=base,
        control_head=git(control, "rev-parse", "HEAD").stdout.strip(),
        execution_branch="devlegate/work/T-1",
        execution_path=str(path),
        workspace_head=head,
        run=WorkerRunResult(1, None, None, None),
    )
    ExecutionReportStore(control).write(report)

# Export all support names, including private helper functions used by domain tests.
__all__ = [name for name in globals() if not name.startswith("__")]
