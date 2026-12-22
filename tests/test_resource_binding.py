# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Logical custody with real Git topology, operation and interruption effects."""

import dataclasses
import subprocess
from pathlib import Path

import pytest
from native_worker_support import run_native_worker
from resource_helpers import commit_resource_plan

from devlegate.execution_workspace import (
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
)
from devlegate.git import run_git
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore


def read_only(repo, *args, **kwargs):
    return run_git(repo, "--no-optional-locks", *args, **kwargs)


@pytest.fixture
def resources(tmp_path):
    repo = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    repo.mkdir()
    run_git(repo, "init", "-b", "main")
    run_git(repo, "config", "user.name", "Test")
    run_git(repo, "config", "user.email", "test@example.com")
    (repo / "source").write_text("base\n")
    run_git(repo, "add", "source")
    run_git(repo, "commit", "-m", "base")
    run_git(repo, "init", "--bare", str(remote))
    run_git(repo, "remote", "add", "origin", str(remote))
    base = run_git(repo, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(
        repo, tmp_path / "state" / "worktrees" / "project", "TASK-001",
    )
    binding = ResourceBinding.plan(
        manager, execution_id="execution-one", base=base, control=base,
        ticket_blob=run_git(repo, "rev-parse", "HEAD:source").stdout.strip(),
        remote="origin",
    )
    commit_resource_plan(binding)
    return binding


def proof(binding):
    manager = ExecutionWorkspaceManager(
        binding.manager.repo, binding.manager.root, binding.manager.ticket_id,
        runner=read_only,
    )
    return ResourceBinding(manager, binding.intent).prove()


def snapshot(root):
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*") if path.is_file() and not path.is_symlink()
    }


def retire_worker(binding, head):
    run_native_worker(binding, head)


def test_missing_launch_boundary_cannot_admit_worker(resources):
    binding = resources
    workspace = binding.prepare()
    before = binding.store(binding.manager).observe()
    with pytest.raises(
        ExecutionWorkspaceError, match="containment evidence is unavailable",
    ):
        binding.admit_worker(workspace.head, "a" * 32, None)
    assert binding.store(binding.manager).observe() == before
    assert binding.find_worker_attempt() is None
    assert not binding.directory.exists()


def retry_binding(previous):
    binding = ResourceBinding.plan(
        previous.manager, execution_id="retry-two", base=str(previous.intent["base"]),
        control=str(previous.intent["control"]),
        ticket_blob=str(previous.intent["ticket_blob"]), remote="origin",
    )
    binding.intent.update(
        predecessor_execution=previous.intent["execution_id"],
    )
    return binding


def test_fresh_restart_and_read_only_proof(resources):
    binding = resources
    workspace = binding.prepare()
    assert binding.custody() == ("current", workspace.head)
    assert not (binding._admin() / "devlegate-generation.json").exists()
    assert not (binding.directory / "receipt.json").exists()
    before = snapshot(binding.manager.root.parent)
    first, second = proof(binding), proof(binding)
    assert dataclasses.asdict(first) == dataclasses.asdict(second)
    assert first.state == "proved" and first.local_state == "proved"
    assert snapshot(binding.manager.root.parent) == before
    restarted = ResourceBinding.for_execution(binding.manager, "execution-one")
    assert restarted.prepare() == workspace
    assert snapshot(binding.manager.root.parent) == before


def test_local_observation_validates_superproject_once(resources, monkeypatch):
    binding = resources
    workspace = binding.prepare()
    calls = []

    def observe(repo, *args, **kwargs):
        calls.append((repo, args))
        return run_git(repo, *args, **kwargs)

    monkeypatch.setattr(binding.manager, "_runner", observe)
    assert binding.require_local(clean=True) == workspace
    assert sum("worktree" in args for _, args in calls) == 1
    assert sum("--show-toplevel" in args for _, args in calls) == 1
    assert sum("symbolic-ref" in args for _, args in calls) == 1
    assert sum("ls-tree" in args for _, args in calls) == 1
    assert not any(arg in {"fetch", "push", "update-ref"}
                   for _, args in calls for arg in args)


@pytest.mark.parametrize("foreign", ["ref", "directory", "registration", "upstream"])
def test_preclaim_foreign_resource_is_never_adopted(resources, foreign, monkeypatch):
    previous = resources
    manager = ExecutionWorkspaceManager(
        previous.manager.repo, previous.manager.root, "TASK-002",
    )
    token = "f" * 64
    monkeypatch.setattr(
        "devlegate.resource_binding.secrets.token_hex", lambda _size: token,
    )
    manager.branch = f"devlegate/work/TASK-002/{token}"
    manager.path = manager.root / "work" / "TASK-002" / token
    ref = f"refs/heads/{manager.branch}"
    base = str(previous.intent["base"])
    if foreign == "ref":
        run_git(manager.repo, "update-ref", ref, base)
    elif foreign == "directory":
        manager.path.mkdir(parents=True)
        (manager.path / "WIP").write_bytes(b"surviving\x00content")
    elif foreign == "registration":
        elsewhere = manager.root / "elsewhere"
        elsewhere.parent.mkdir(parents=True, exist_ok=True)
        run_git(manager.repo, "worktree", "add", "-b", manager.branch, str(elsewhere))
    else:
        run_git(manager.repo, "push", "origin", f"{base}:{ref}")
    before = snapshot(manager.root.parent)
    if foreign == "upstream":
        with pytest.raises(ExecutionWorkspaceError, match="foreign remote work branch"):
            ResourceBinding.plan(
                manager, execution_id="foreign", base=base, control=base,
                ticket_blob=str(previous.intent["ticket_blob"]), remote="origin",
            )
        assert snapshot(manager.root.parent) == before
        assert run_git(
            manager.repo, "ls-remote", "origin", ref,
        ).stdout.split()[0] == base
        return
    binding = ResourceBinding.plan(
        manager, execution_id="foreign", base=base, control=base,
        ticket_blob=str(previous.intent["ticket_blob"]), remote="origin",
    )
    commit_resource_plan(binding)
    before = snapshot(manager.root.parent)
    with pytest.raises(ExecutionWorkspaceError, match="foreign"):
        binding.prepare()
    assert snapshot(manager.root.parent) == before


def test_new_execution_does_not_create_another_workspace_claim(resources):
    binding = resources
    binding.prepare()
    duplicate = ResourceBinding.plan(
        binding.manager, execution_id="duplicate", base=str(binding.intent["base"]),
        control=str(binding.intent["control"]),
        ticket_blob=str(binding.intent["ticket_blob"]),
        remote="origin",
    )
    store = ResourceBinding.store(binding.manager)
    commit_resource_plan(duplicate)
    assert store.find_execution("duplicate") is not None
    assert duplicate.intent["generation"] == binding.intent["generation"]
    assert binding.custody()[0] == "current"
    with store._connect(read_only=True) as connection:
        for table in ("resource_intent", "resource_custody"):
            count = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
            assert count == (1,)
    with pytest.raises(ExecutionWorkspaceError,
                       match="worker launch admission is missing"):
        duplicate.prepare_handoff(binding)


def test_archived_worktree_reports_and_evidence_refs_are_untouched(resources):
    binding = resources
    repo = binding.manager.repo
    archived = binding.manager.root / "work" / "TASK-134"
    archived.parent.mkdir(parents=True)
    run_git(repo, "worktree", "add", "-b", "devlegate/work/TASK-134", str(archived))
    evidence = "refs/devlegate/evidence/archived/TASK-134"
    run_git(repo, "update-ref", evidence, str(binding.intent["base"]))
    reports = binding.manager.root / "immutable-reports"
    reports.mkdir()
    (reports / "TASK-134-report.json").write_text('{"archived": true}\n')
    before = snapshot(archived), snapshot(reports)
    refs = run_git(repo, "show-ref").stdout
    binding.prepare()
    assert proof(binding).local_state == "proved"
    assert (snapshot(archived), snapshot(reports)) == before
    for line in refs.splitlines():
        assert line in run_git(repo, "show-ref").stdout.splitlines()


@pytest.mark.parametrize("changed", ["dirty", "head"])
def test_submodule_changes_are_not_a_valid_generation(resources, monkeypatch, changed):
    repo = resources.manager.repo
    dependency = repo.parent / "dependency"
    dependency.mkdir()
    run_git(dependency, "init", "-b", "main")
    run_git(dependency, "config", "user.name", "Test")
    run_git(dependency, "config", "user.email", "test@example.com")
    (dependency / "library").write_text("library\n")
    run_git(dependency, "add", ".")
    run_git(dependency, "commit", "-m", "dependency")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    run_git(repo, "submodule", "add", str(dependency), "dependency")
    run_git(repo, "commit", "-am", "add dependency")
    base = run_git(repo, "rev-parse", "HEAD").stdout.strip()
    manager = ExecutionWorkspaceManager(repo, resources.manager.root, "TASK-002")
    binding = ResourceBinding.plan(
        manager, execution_id="with-submodule", base=base, control=base,
        ticket_blob=str(resources.intent["ticket_blob"]),
        remote="origin",
    )
    commit_resource_plan(binding)
    workspace = binding.prepare()
    checkout = workspace.path / "dependency"
    (checkout / "library").write_text("changed\n")
    if changed == "head":
        run_git(checkout, "config", "user.name", "Test")
        run_git(checkout, "config", "user.email", "test@example.com")
        run_git(checkout, "commit", "-am", "foreign dependency commit")
    before = snapshot(workspace.path)
    assert proof(binding).state == "conflict"
    assert "submodule" in proof(binding).reason
    assert snapshot(workspace.path) == before


@pytest.mark.parametrize("change", ["dirty", "locked", "symlink"])
def test_dirty_lock_and_symlink_fail_closed(resources, change):
    binding = resources
    binding.prepare()
    manager = binding.manager
    if change == "dirty":
        (manager.path / "source").write_text("dirty\n")
    elif change == "locked":
        run_git(manager.repo, "worktree", "lock", str(manager.path))
    else:
        moved = manager.path.with_name("moved")
        manager.path.rename(moved)
        manager.path.symlink_to(moved, target_is_directory=True)
    before = snapshot(manager.root.parent)
    assert proof(binding).local_state != "proved"
    with pytest.raises((ExecutionWorkspaceError, OSError)):
        binding.prepare()
    assert snapshot(manager.root.parent) == before


def test_local_custody_is_not_remote_work_branch_publication_authority(resources):
    binding = resources
    workspace = binding.prepare()
    manager = binding.manager
    run_git(manager.repo, "push", "origin", f"{workspace.head}:{binding.intent['ref']}")
    assert proof(binding).state == "proved"
    remote = Path(run_git(manager.repo, "remote", "get-url", "origin").stdout.strip())
    remote.rename(remote.with_name("offline.git"))
    assert proof(binding).state == "proved"
    assert run_git(
        manager.repo, "--git-dir", str(remote.with_name("offline.git")),
        "rev-parse", binding.intent["ref"],
    ).stdout.strip() == workspace.head


def test_retry_continuation_has_no_custody_transaction(resources, monkeypatch):
    previous = resources
    workspace = previous.prepare()
    retire_worker(previous, workspace.head)
    (workspace.path / "source").write_text("staged WIP\n")
    run_git(workspace.path, "add", "source")
    (workspace.path / "source").write_text("unstaged WIP\n")
    (workspace.path / "untracked").write_bytes(b"untracked\x00")
    (workspace.path / ".gitignore").write_text("ignored\n")
    (workspace.path / "ignored").write_bytes(b"ignored\x00")
    binding = retry_binding(previous)
    commit_resource_plan(binding)
    def unexpected_commit(_store, _connection):
        pytest.fail("ordinary continuation must not write or settle custody")

    before = snapshot(workspace.path)
    with monkeypatch.context() as patch:
        patch.setattr(SQLiteRuntimeStore, "_commit", unexpected_commit)
        assert binding.prepare_handoff(previous).head == workspace.head
        reopened = ResourceBinding.for_execution(previous.manager, "retry-two")
        assert reopened.prepare_handoff(previous).head == workspace.head
    assert previous.custody() == binding.custody() == ("current", workspace.head)
    assert previous.intent["generation"] == binding.intent["generation"]
    assert previous.directory != binding.directory
    assert snapshot(workspace.path) == before
    assert run_git(workspace.path, "show", ":source").stdout == "staged WIP\n"
    with pytest.raises(ExecutionWorkspaceError,
                       match="invalid worker attempt admission"):
        run_native_worker(previous)
    assert snapshot(workspace.path) == before


def test_retry_requires_retirement_and_stale_cas_preserves_claims(resources):
    previous = resources
    workspace = previous.prepare()
    run_native_worker(previous, workspace.head, retire=False)
    binding = retry_binding(previous)
    commit_resource_plan(binding)
    with pytest.raises(ExecutionWorkspaceError, match="retirement is unproven"):
        binding.prepare_handoff(previous)
    store = ResourceBinding.store(previous.manager)
    stale = store.observe()[1]
    store.replace(store.load())
    with pytest.raises(RuntimeStoreError, match="generation changed"):
        store.retire_custody(str(binding.intent["generation"]), settled=False,
                            expected_revision=stale, execution_id="retry-two")
    assert previous.custody()[0] == "current"
    assert binding.custody() == ("current", workspace.head)


@pytest.mark.parametrize("change", ["branch", "moved", "git-lock", "endpoint"])
def test_real_topology_substitution_is_not_a_valid_binding(resources, change):
    binding = resources
    workspace = binding.prepare()
    manager = binding.manager
    if change == "branch":
        run_git(workspace.path, "switch", "-c", "foreign")
    elif change == "moved":
        run_git(manager.repo, "worktree", "move", str(manager.path),
                str(manager.path.with_name("moved")))
    elif change == "git-lock":
        (binding._admin() / "index.lock").touch()
    else:
        run_git(manager.repo, "remote", "set-url", "origin", "/foreign")
    before = snapshot(manager.root.parent)
    assert proof(binding).local_state != "proved"
    with pytest.raises((ExecutionWorkspaceError, OSError)):
        binding.prepare()
    assert snapshot(manager.root.parent) == before


def test_changed_local_ref_requires_a_new_owner_receipt(resources):
    binding = resources
    workspace = binding.prepare()
    (workspace.path / "source").write_text("foreign commit\n")
    run_git(workspace.path, "commit", "-am", "foreign ref change")
    result = proof(binding)
    assert result.state == "conflict"
    assert "local execution ref differs" in result.reason


def test_wrong_generation_and_common_directory(resources):
    binding = resources
    binding.prepare()
    for field, value in (
        ("generation", "a" * 64), ("path", "/wrong"), ("common", "/wrong"),
        ("ref", "refs/heads/wrong"), ("execution_id", "wrong"),
    ):
        if field in {"generation", "path", "ref"}:
            with pytest.raises(ExecutionWorkspaceError, match="cycle-unique"):
                ResourceBinding(binding.manager, {**binding.intent, field: value})
            continue
        assert proof(ResourceBinding(binding.manager, {
            **binding.intent, field: value,
        })).local_state != "proved"


def test_read_only_proof_does_not_run_configured_clean_filters(resources):
    binding = resources
    workspace = binding.prepare()
    output = workspace.path / "filter-side-effect"
    run_git(workspace.path, "config", "filter.effect.clean", f"touch {output}; cat")
    (workspace.path / ".gitattributes").write_text("source filter=effect\n")
    before = snapshot(binding.manager.root.parent)
    result = proof(binding)
    assert result.state == "unproven"
    assert "active Git clean/process filter" in result.reason
    assert not output.exists()
    assert snapshot(binding.manager.root.parent) == before


@pytest.mark.parametrize("target", ["registration", "common"])
def test_symlinked_administrative_path_is_not_hidden_by_resolving_paths(
    resources, target,
):
    binding = resources
    workspace = binding.prepare()
    admin = binding._admin()
    alias = binding.manager.repo.parent / "alias"
    if target == "registration":
        alias.symlink_to(workspace.path, target_is_directory=True)
        (admin / "gitdir").write_text(f"{alias / '.git'}\n")
    else:
        alias.symlink_to(binding.intent["common"], target_is_directory=True)
        (admin / "commondir").write_text(f"{alias}\n")
    before = snapshot(binding.manager.root.parent)
    assert proof(binding).local_state != "proved"
    assert snapshot(binding.manager.root.parent) == before


def test_unavailable_local_observation_is_unproven(resources):
    binding = resources
    binding.prepare()

    def unavailable(repo, *args, **kwargs):
        if "worktree" in args:
            return subprocess.CompletedProcess(args, 128, "", "observation failed")
        return read_only(repo, *args, **kwargs)

    manager = ExecutionWorkspaceManager(
        binding.manager.repo, binding.manager.root, binding.manager.ticket_id,
        runner=unavailable,
    )
    result = ResourceBinding(manager, binding.intent).prove()
    assert result.state == "unproven" and result.local_state == "unproven"


def test_formation_does_not_reuse_uncertain_permission(resources):
    from devlegate.checkpoint_formation import Formation
    from devlegate.runtime_store import RuntimeStoreError

    binding = resources
    workspace = binding.prepare()
    run_native_worker(binding, workspace.head)
    store = binding.store(binding.manager)
    state, revision = store.observe()
    formation = Formation(binding.intent["execution_id"], workspace.head,
                          workspace.base_head,
                          run_git(workspace.path, "write-tree").stdout.strip(),
                          "one admitted commit", "review")
    store.advance_formation(state, formation, expected_revision=revision)
    before = snapshot(binding.manager.root.parent)
    restarted = ResourceBinding.for_execution(binding.manager, "execution-one")
    with pytest.raises(ExecutionWorkspaceError, match="formation admitted"):
        restarted.require_local(clean=False)
    state, revision = store.observe()
    with pytest.raises(RuntimeStoreError):
        store.advance_formation(state, formation, expected_revision=revision)
    assert "formation admitted" in proof(restarted).reason
    assert snapshot(binding.manager.root.parent) == before


def test_formation_relational_native_evidence_rolls_back_invalid_transitions(resources):
    from devlegate.checkpoint_formation import Formation

    binding = resources
    workspace = binding.prepare()
    run_native_worker(binding, workspace.head)
    store = binding.store(binding.manager)
    tree = run_git(workspace.path, "write-tree").stdout.strip()
    formation = Formation(binding.intent["execution_id"], workspace.head,
                          workspace.base_head, tree, "exact native intent", "review")

    def advance(value):
        state, revision = store.observe()
        store.advance_formation(state, value, expected_revision=revision)

    def refuse(value):
        before = store.observe()
        with pytest.raises(RuntimeStoreError):
            advance(value)
        assert store.observe() == before
        assert store.formation(formation.execution_id) == formation

    advance(formation)
    refuse(dataclasses.replace(formation, stage="returned", returncode=0, stderr=""))
    formation = dataclasses.replace(formation, stage="staged", source_tree=tree,
                                    target=workspace.base_head)
    advance(formation)
    refuse(dataclasses.replace(formation, stage="completed", after="a" * 40,
                               result_tree=tree, returncode=0, stderr=""))
    formation = dataclasses.replace(formation, stage="commit-admitted")
    advance(formation)
    refuse(dataclasses.replace(formation, stage="returned"))
    formation = dataclasses.replace(formation, stage="returned", returncode=1,
                                    stderr="native refusal")
    advance(formation)
    refuse(dataclasses.replace(formation, stage="completed", after="a" * 40,
                               result_tree=tree))
    formation = dataclasses.replace(formation, stage="held", after=workspace.head,
                                    result_tree=tree)
    advance(formation)
    refuse(dataclasses.replace(formation, stage="returned"))
    refuse(dataclasses.replace(formation, purpose="force"))


def test_formation_settlement_requires_still_current_execution(resources):
    from resource_helpers import continue_resource

    from devlegate.checkpoint_formation import Formation

    binding = resources
    workspace = binding.prepare()
    run_native_worker(binding, workspace.head)
    store = binding.store(binding.manager)
    tree = run_git(workspace.path, "write-tree").stdout.strip()
    formation = Formation(binding.intent["execution_id"], workspace.head,
                          workspace.base_head, tree, "exact intent", "review")
    # Admission and successor custody are independent owner transactions. An
    # expired execution may not establish a new formation after the handoff.
    continue_resource(binding)
    state, revision = store.observe()
    with pytest.raises(RuntimeStoreError, match="exclusive current execution"):
        store.advance_formation(state, formation, expected_revision=revision)
    assert store.formation(formation.execution_id) is None
