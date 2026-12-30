# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Disposable real-Git resource prune policy and owner admission."""

import dataclasses
import json
import os
import shutil
import threading
from types import SimpleNamespace

import pytest
from _control_support import Devlegate, git
from runtime_helpers import run_test_iteration
from test_clean_preview import owner as owner
from test_clean_preview import snapshot

from devlegate import cli
from devlegate.ipc_client import IPCClientError
from devlegate.ipc_client import request as ipc_request
from devlegate.ipc_protocol import IPCRequest
from devlegate.ipc_server import UnixIPCServer, dispatch_request
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime import DevlegateError, WorkflowBlockedError


@pytest.fixture
def done(owner, monkeypatch):
    control = owner.control_worktree
    (control / "kanban/review/T-1.md").rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept T-1")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    # Retain a normal integrated generation for the explicit prune operation.
    monkeypatch.setattr(owner, "_finish_integrated_workspace_cleanup", lambda: None)
    monkeypatch.setattr(owner, "_reconcile_workspace_backlog", lambda: None)
    assert run_test_iteration(owner) == 0
    return owner


def done_manager(owner):
    manager = owner.recovery_workspace_manager("T-1")
    ResourceBinding.for_execution(
        manager, owner._accepted_execution_report("T-1", historical=True).execution_id,
    )
    return manager


def admit(owner, method, payload=None, request_id="prune-one"):
    if method == "workspace-ls" or not (payload or {}).get("apply", False):
        return dispatch_request(owner, IPCRequest(1, request_id, method, payload or {}))
    owner.begin_hosted_owner()
    owner._service_wake.clear()
    results = []
    errors = []

    def client():
        try:
            results.append(dispatch_request(owner, IPCRequest(
                1, request_id, method, payload or {},
            )))
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=client)
    thread.start()
    assert owner._service_wake.wait(2)
    command, _scheduler = owner._claim_owner_work(True)
    assert command is not None
    try:
        owner._admit_operator_command(command)
    finally:
        owner._release_operator_command()
        thread.join(5)
        owner.end_hosted_owner()
    assert not thread.is_alive()
    if errors:
        raise errors[0]
    return results[0]


def test_done_preview_and_inventory_are_observation_only(done):
    # Independent inventory must not populate the scheduler graph cache.
    done._workflow_cache = None
    store = done._runtime_store.observe()
    before = snapshot(done.repo.parent)
    for method, payload in (
        ("workspace-ls", {}), ("cleanup-workspaces", {"limit": 20}),
    ):
        result = admit(done, method, payload)
        assert result["dry_run"] is True
        assert result["decisions"][0]["status"] == "unproven", result
        assert result["upstream"].startswith("unknown; not checked")
        assert done._workflow_cache is None
    assert snapshot(done.repo.parent) == before
    assert done._runtime_store.observe() == store


def test_apply_retains_audit_and_replays_durable_result_after_restart(done):
    audit = snapshot(done.control_worktree / "executions")
    result = admit(done, "cleanup-workspaces", {"apply": True, "limit": 20})
    decision = result["decisions"][0]
    assert decision["status"] == "retired", decision["reason"]
    assert result["decisions"][0]["resources"] == {
        "worktree": "absent", "local_ref": "absent",
    }
    assert snapshot(done.control_worktree / "executions") == audit
    restarted = Devlegate(done.env_file)
    assert restarted.submit_cleanup_workspaces(
        apply=True, limit=20, request_id="prune-one",
    ) == result
    with pytest.raises(DevlegateError, match="collision"):
        restarted.submit_cleanup_workspaces(
            apply=True, limit=1, request_id="prune-one",
        )


@pytest.mark.parametrize("boundary", ["cohort", "target"])
def test_force_closes_fresh_cleanup_at_observation_boundaries(
    done, monkeypatch, boundary,
):
    manager = done_manager(done)
    head = git(done.repo, "rev-parse", manager.branch).stdout.strip()
    entered, release = threading.Event(), threading.Event()
    stage = done._stage_workspace_cleanup_cohort
    observe = done._observe_cleanup_candidate
    calls = []

    def stage_cohort(*args):
        result = stage(*args)
        if boundary == "cohort":
            entered.set()
            assert release.wait(5)
        return result

    def observe_target(*args, **kwargs):
        result = observe(*args, **kwargs)
        calls.append(result)
        if boundary == "target" and len(calls) == 2:
            entered.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(done, "_stage_workspace_cleanup_cohort", stage_cohort)
    monkeypatch.setattr(done, "_observe_cleanup_candidate", observe_target)
    results, owner_errors = [], []
    authority = done._lock()
    server = UnixIPCServer(done, done.ipc_socket_path, lifecycle=(
        lambda intent, rid, force: done.request_lifecycle(intent, rid, force=force)
    ))
    server.start()
    done._service_wake.clear()

    def client():
        try:
            results.append(ipc_request(
                done.ipc_socket_path, "cleanup-workspaces",
                {"apply": True, "limit": 20},
                mutable=True, request_id="held-cleanup",
            ))
        except IPCClientError as error:
            results.append(error)

    def owner():
        done.begin_hosted_owner()
        try:
            done._admit_operator_command(command)
        except DevlegateError as error:
            owner_errors.append(error)
        finally:
            done._release_operator_command()
            done.end_hosted_owner()

    requester = threading.Thread(target=client)
    executor = threading.Thread(target=owner)
    requester.start()
    try:
        assert done._service_wake.wait(2)
        command, scheduler = done._claim_owner_work(True)
        assert command is not None and not scheduler
        executor.start()
        assert entered.wait(3)
        observed = ipc_request(done.ipc_socket_path, "inspect", {
            "object_type": "service", "request_id": "held-cleanup",
        })
        assert observed["live_progress"]["state"] == "claimed"
        assert observed["receipt"]["certainty"] == (
            "unknown" if boundary == "cohort" else "committed_admission"
        )
        forced = ipc_request(done.ipc_socket_path, "stop", {"force": True},
                             mutable=True, request_id="force-cleanup")
        assert forced["force"] is True
        assert not release.is_set()  # Force did not wait for held Git observation.
    finally:
        release.set()
        if executor.ident is not None:
            executor.join(8)
        done._reject_pending_operator_command_on_shutdown()
        requester.join(16)
        server.stop()
        authority.close()
    assert not executor.is_alive() and not requester.is_alive()
    assert manager.path.exists()
    assert git(done.repo, "rev-parse", manager.branch).stdout.strip() == head
    if boundary == "cohort":
        assert owner_errors[0].code == "draining"
        assert results[0].code == "draining"
        assert done._mutable_receipt("held-cleanup") is None
    else:
        assert not owner_errors
        assert results[0]["decisions"][0]["status"] == "blocked"
        assert "draining" in results[0]["decisions"][0]["reason"]


@pytest.mark.parametrize("change", ["dirty", "locked", "remote"])
def test_prune_preserves_unsafe_or_unproven_resources(done, change, tmp_path):
    manager = done_manager(done)
    before = snapshot(done.repo.parent)
    preview = admit(done, "cleanup-workspaces", {"limit": 20})
    assert all(d["status"] == "unproven" for d in preview["decisions"])
    assert snapshot(done.repo.parent) == before
    # Preview is no authorization: apply must observe these later changes.
    if change == "dirty":
        (manager.path / "untracked").write_text("keep me\n")
    elif change == "locked":
        git(done.repo, "worktree", "lock", str(manager.path))
    else:
        git(done.repo, "remote", "set-url", "origin", str(tmp_path / "missing-remote"))
    result = admit(done, "cleanup-workspaces", {"apply": True, "limit": 20})
    assert all(d["status"] == "blocked" for d in result["decisions"])
    assert manager.path.exists()


@pytest.mark.parametrize("state", [
    "review", "todo", "backlog", "accepted", "abandoned",
])
def test_non_done_is_never_a_prune_candidate(owner, state):
    if state != "review":
        control = owner.control_worktree
        (control / f"kanban/{state}").mkdir(exist_ok=True)
        (control / "kanban/review/T-1.md").rename(control / f"kanban/{state}/T-1.md")
        git(control, "add", "-A")
        git(control, "commit", "-m", f"move fixture to {state}")
    result = admit(owner, "cleanup-workspaces", {"apply": True})
    assert result["decisions"][0]["status"] == "blocked"
    assert "not durably done" in result["decisions"][0]["reason"]
    assert owner.recovery_workspace_manager("T-1").path.exists()


@pytest.mark.parametrize("after_refs", [False, True])
def test_interrupted_apply_resumes_only_its_durable_cohort(
    done, monkeypatch, after_refs,
):
    retire_refs = done._retire_execution_refs

    def crash(*_args, **_kwargs):
        if after_refs:
            retire_refs(*_args, **_kwargs)
        raise RuntimeError("simulated owner loss after worktree retirement")

    monkeypatch.setattr(done, "_retire_execution_refs", crash)
    with pytest.raises(RuntimeError, match="owner loss"):
        admit(done, "cleanup-workspaces", {"apply": True, "limit": 1})
    assert not done_manager(done).path.exists()
    receipt = done._state["mutable_receipts"]["prune-one"]
    assert "result" not in receipt
    git(done.repo, "branch", "devlegate/work/T-99")
    restarted = Devlegate(done.env_file)
    result = admit(restarted, "cleanup-workspaces", {"apply": True, "limit": 1})
    assert [item["ticket_id"] for item in result["decisions"]] == ["T-1"]
    decision = result["decisions"][0]
    assert decision["status"] == "retired", decision["reason"]
    assert git(done.repo, "rev-parse", "refs/heads/devlegate/work/T-99").stdout


def test_released_cohort_replay_refuses_reappearing_same_head_resource(
    done, monkeypatch,
):
    retire_refs = done._retire_execution_refs
    manager = done_manager(done)
    head = git(manager.path, "rev-parse", "HEAD").stdout.strip()

    def crash(*args, **kwargs):
        retire_refs(*args, **kwargs)
        raise RuntimeError("lost cleanup acknowledgement")

    monkeypatch.setattr(done, "_retire_execution_refs", crash)
    with pytest.raises(RuntimeError, match="lost cleanup acknowledgement"):
        admit(done, "cleanup-workspaces", {"apply": True, "limit": 1})
    # Even exact SHA/path agreement cannot turn the historical cohort back into
    # destructive authority. The released subject can only observe settlement.
    git(done.repo, "worktree", "add", "-b", manager.branch, str(manager.path), head)
    wip = manager.path / "unfinished"
    wip.write_text("preserve later occupant\n")
    refs = git(done.repo, "show-ref").stdout
    restarted = Devlegate(done.env_file)
    result = admit(restarted, "cleanup-workspaces", {"apply": True, "limit": 1})
    decision = result["decisions"][0]
    assert decision["status"] == "blocked"
    assert "released cleanup subject" in decision["reason"]
    assert wip.read_text() == "preserve later occupant\n"
    assert git(done.repo, "show-ref").stdout == refs


def test_concurrent_prune_cannot_bypass_owner_admission(done):
    done.begin_hosted_owner()
    done._service_wake.clear()
    results = {}
    errors = []

    def submit(request_id):
        try:
            results[request_id] = done.submit_cleanup_workspaces(
                apply=True, limit=1, request_id=request_id,
            )
        except Exception as error:
            errors.append(error)

    threads = []
    try:
        for request_id in ("first", "second"):
            done._service_wake.clear()
            thread = threading.Thread(target=submit, args=(request_id,))
            threads.append(thread)
            thread.start()
            assert done._service_wake.wait(2)
        assert [c.request_id for c in done._operator_waiting] == ["first", "second"]
        assert not done._state.get("mutable_receipts")
        for request_id in ("first", "second"):
            command, _ = done._claim_owner_work(True)
            assert command.request_id == request_id
            try:
                done._admit_operator_command(command)
            finally:
                done._release_operator_command()
    finally:
        done._reject_pending_operator_command_on_shutdown()
        for thread in threads:
            thread.join(5)
            assert not thread.is_alive()
        done.end_hosted_owner()
    assert not errors
    assert results["first"]["decisions"][0]["status"] == "retired"
    assert results["second"]["dry_run"] is False
    assert done._state["mutable_receipts"]["second"]["accepted"] is True


@pytest.mark.parametrize("ref_only", [False, True])
def test_same_head_later_cycle_cannot_be_substituted_for_cleanup(done, ref_only):
    from resource_helpers import commit_resource_plan

    report = done._accepted_execution_report("T-1", historical=True)
    old = done_manager(done)
    target = {"ticket_id": "T-1", "branch": old.branch, "path": str(old.path),
              "head": report.workspace_head, "generation": report.resource_generation}
    if ref_only:
        # Interrupted disposal can leave only the old exact local ref.
        git(done.repo, "worktree", "remove", str(old.path))
    control = done.control_worktree
    (control / "kanban/done/T-1.md").rename(control / "kanban/todo/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "reopen T-1")
    later = ResourceBinding.plan(
        done.recovery_workspace_manager("T-1"), execution_id="later-cycle",
        base=report.workspace_head,
        control=git(control, "rev-parse", "HEAD").stdout.strip(),
        ticket_blob=git(control, "rev-parse", "HEAD:kanban/todo/T-1.md").stdout.strip(),
        remote="origin",
    )
    commit_resource_plan(later)
    later.prepare()
    assert later.intent["generation"] != report.resource_generation
    assert git(later.manager.path, "rev-parse", "HEAD").stdout.strip() == (
        report.workspace_head
    )
    before = done._runtime_store.observe()
    refs = git(done.repo, "show-ref").stdout
    with done._lock():
        with pytest.raises(WorkflowBlockedError, match="target differs"):
            done._retire_execution_refs(
                later.manager.branch, report.workspace_head, report=report,
            )
        with pytest.raises(WorkflowBlockedError, match="attached|not durably done"):
            done._retire_execution_refs(
                old.branch, report.workspace_head, report=report,
            )
        result = done.cleanup_workspaces(apply=True, targets=[target], limit=1)
    assert result["decisions"][0]["status"] == "blocked"
    assert done._runtime_store.observe() == before
    assert later.custody()[0] == "current"
    assert old.path.exists() is not ref_only
    assert later.manager.path.exists()
    assert git(done.repo, "show-ref").stdout == refs


def test_done_cleanup_empty_container_allows_reopened_fresh_reset(done):
    from test_ticket_reset import admit as reset

    manager = done_manager(done)
    result = admit(done, "cleanup-workspaces", {"apply": True, "limit": 1})
    assert result["decisions"][0]["status"] == "retired"
    assert not manager.path.exists()
    assert manager.path.parent.is_dir()
    assert not any(manager.path.parent.iterdir())
    control = done.control_worktree
    (control / "kanban/done/T-1.md").rename(control / "kanban/todo/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "reopen T-1")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    assert reset(done, "T-1")["status"] == "already-fresh"


@pytest.mark.parametrize("foreign", [False, True])
def test_ref_only_unknown_cleanup_does_not_transition_known_custody(done, foreign):
    manager = done_manager(done)
    report = done._accepted_execution_report("T-1", historical=True)
    token = report.resource_generation if foreign else "f" * 64
    ticket = "T-99" if foreign else "T-1"
    branch = f"devlegate/work/{ticket}/{token}"
    git(done.repo, "branch", branch, report.workspace_head)
    before = done._runtime_store.observe()
    refs = git(done.repo, "show-ref").stdout
    with done._lock():
        with pytest.raises(WorkflowBlockedError, match="custody is unproven"):
            done._retire_execution_refs(branch, report.workspace_head)
        status = done._cleanup_resource_status(ticket, branch)
        result = done.cleanup_workspaces(apply=True, targets=[{
            "ticket_id": ticket, "branch": branch, "head": report.workspace_head,
            "path": str(manager.root / "work" / ticket / token),
        }], limit=1)
    assert status == {"worktree": "unknown", "local_ref": "present"}
    assert result["decisions"][0]["status"] == "blocked"
    assert result["decisions"][0]["resources"]["worktree"] == "absent"
    assert done._runtime_store.observe() == before
    assert git(done.repo, "show-ref").stdout == refs


def test_cleanup_cohort_keeps_multiple_slots_for_one_ticket(done):
    manager = done_manager(done)
    head = git(done.repo, "rev-parse", manager.branch).stdout.strip()
    for token in ("a" * 64, "b" * 64):
        git(done.repo, "branch", f"devlegate/work/T-1/{token}", head)
    (manager.path / "keep").write_text("blocked known slot\n")
    before = git(done.repo, "show-ref").stdout
    observed = []
    for _ in range(3):
        done._cleanup_last_pass = 0
        with done._lock():
            type(done)._reconcile_workspace_backlog(done)
        observed.append(done._state["workspace_cleanup_cursor"])
    assert len(set(observed)) == 3
    assert git(done.repo, "show-ref").stdout == before


def test_failed_cleanup_status_preserves_unknown_registration_observation(
    done, monkeypatch,
):
    from devlegate.execution_workspace import (
        ExecutionWorkspaceError,
        ExecutionWorkspaceManager,
    )

    branch = "devlegate/work/T-1/" + "f" * 64
    git(done.repo, "branch", branch)
    observe = ExecutionWorkspaceManager._registrations
    calls = 0

    def unavailable_after_sample(manager):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ExecutionWorkspaceError("registration observation unavailable")
        return observe(manager)

    monkeypatch.setattr(ExecutionWorkspaceManager, "_registrations",
                        unavailable_after_sample)
    before = done._runtime_store.observe()
    with done._lock():
        result = done.cleanup_workspaces(apply=True, targets=[{
            "ticket_id": "T-1", "branch": branch,
            "head": git(done.repo, "rev-parse", branch).stdout.strip(),
            "path": str(done.execution_worktree_root / "work" / "T-1" / ("f" * 64)),
        }], limit=1)
    decision = result["decisions"][0]
    assert decision["status"] == "blocked"
    assert decision["resources"] == {"worktree": "unknown", "local_ref": "present"}
    assert done._runtime_store.observe() == before


@pytest.mark.parametrize("historical", [False, True])
def test_same_head_foreign_ref_does_not_validate_report_address(
    done, monkeypatch, historical,
):
    report = done._accepted_execution_report("T-1", historical=True)
    foreign = "devlegate/work/T-1/" + "f" * 64
    git(done.repo, "branch", foreign, report.workspace_head)
    forged = dataclasses.replace(report, execution_branch=foreign)
    if historical:
        monkeypatch.setattr(done._runtime_store, "find_execution",
                            lambda _execution: None)
    before = done._runtime_store.observe()
    with pytest.raises(WorkflowBlockedError, match="workspace.*(identity|admission)"):
        done._require_accepted_report_ref(forged, cleanup_head=report.workspace_head)
    assert done._runtime_store.observe() == before


@pytest.mark.parametrize("owner", ["nested"], indirect=True)
def test_dirty_nested_submodule_blocks_apply(done):
    path = done_manager(done).path / "dependency/nested/data"
    path.write_text("retain dirty nested work\n")
    result = admit(done, "cleanup-workspaces", {"apply": True})
    assert result["decisions"][0]["status"] == "blocked"
    assert path.read_text() == "retain dirty nested work\n"


def test_cli_table_reports_partial_effects(done, monkeypatch, capsys):
    def blocked(*_args, **_kwargs):
        raise WorkflowBlockedError("local ref retirement unavailable after removal")

    monkeypatch.setattr(done, "_retire_execution_refs", blocked)

    def request(_path, method, payload, **kwargs):
        assert kwargs["mutable"] is True
        return admit(done, method, payload, kwargs["request_id"])

    monkeypatch.setattr(cli, "request", request)
    args = cli.build_parser().parse_args([
        "workspace", "prune", "--apply", "--request-id", "cli-apply",
    ])
    assert cli._workspace_daemon(done.env_file, args) == 0
    output = capsys.readouterr().out
    assert "Workspace prune (apply)" in output
    assert "blocked" in output and "absent" in output and "present" in output
    assert "Upstream ref" not in output
    assert "{" not in output


def test_immediate_automatic_cleanup_also_preserves_unbound_history(done):
    report = done._accepted_execution_report("T-1", historical=True)
    integration = done._find_accepted_integration_commit("T-1", report)
    before = snapshot(done.repo.parent)
    with pytest.raises(WorkflowBlockedError, match="generation is unproven"):
        done._retire_integrated_workspace(
            "T-1", dataclasses.replace(report, resource_generation=None), integration,
        )
    assert snapshot(done.repo.parent) == before


def test_local_union_keeps_orphans_and_exact_ticket_evidence(done, monkeypatch):
    from devlegate import inspection

    root = done.execution_worktree_root / "work"
    manager = done_manager(done)
    control = done.control_worktree
    git(done.repo, "branch", "devlegate/work/T-2")
    git(done.repo, "worktree", "add", "-b", "devlegate/work/T-3", str(root / "T-3"))
    shutil.rmtree(root / "T-3")  # retained registration, absent directory
    (root / "T-4").mkdir()  # unregistered orphan
    (root / "T-5").symlink_to(done.repo, target_is_directory=True)
    foreign = root.parent / "foreign-worktree"
    git(done.repo, "worktree", "add", "-b", "devlegate/work/T-6", str(foreign))
    git(done.repo, "worktree", "lock", "--reason", "retained local work",
        str(manager.path))
    git(done.repo, "push", "origin", "HEAD:refs/heads/devlegate/work/T-99")
    text = (control / "kanban/done/T-1.md").read_text()
    for state in ("done", "review"):
        (control / f"kanban/{state}/T-2.md").write_text(text)
    (control / "kanban/done/T-3.md").write_text("malformed ticket\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "ambiguous and malformed local ticket evidence")
    head = git(control, "rev-parse", "HEAD").stdout.strip()
    # Working evidence and unrelated invalid bodies cannot redefine this sample.
    (control / "kanban/done/T-1.md").write_text("working-only malformed\n")
    before = snapshot(done.repo.parent)
    commands = []
    observe = inspection._workspace_git
    tree = inspection._tree

    def associated_tree(repo, revision, *paths, **kwargs):
        assert paths and all(path.endswith(tuple(
            f"/{ticket}.md" for ticket in ("T-1", "T-2", "T-3", "T-4", "T-5", "T-6")
        )) for path in paths), "unrelated ticket or evidence discovery"
        return tree(repo, revision, *paths, **kwargs)

    def bounded_local(repo, *args, **kwargs):
        commands.append(args)
        assert repo == done.repo, "inventory must not enter candidate paths"
        assert args[0] in {"worktree", "for-each-ref"}
        return observe(repo, *args, **kwargs)

    def no_proof(*_args, **_kwargs):
        pytest.fail("inventory entered cleanup/workflow proof")

    monkeypatch.setattr(inspection, "_workspace_git", bounded_local)
    monkeypatch.setattr(inspection, "_tree", associated_tree)
    monkeypatch.setattr(done, "_ticket_store", no_proof)
    monkeypatch.setattr(done, "cleanup_workspaces", no_proof)
    result = done.workspace_inventory()
    assert result["control_head"] == head and result["scan_complete"]
    assert result["upstream"].startswith("unknown; not checked")
    by_path = {row["path"]: row for row in result["decisions"]}
    assert by_path[str(manager.path)]["ticket"]["state"] == "done"
    assert result["workspace_root"] == str(root)
    assert by_path[str(manager.path)]["locked"] is True
    assert by_path[str(manager.path)]["locked_reason"] == "retained local work"
    assert by_path[str(manager.path)]["branch"] == f"refs/heads/{manager.branch}"
    assert by_path[str(manager.path)]["local_ref"] == f"refs/heads/{manager.branch}"
    first = by_path[str(manager.path)]
    assert first["head"] == first["local_head"]
    assert by_path[str(root / "T-2")]["ticket"]["resolution"] == "ambiguous"
    assert by_path[str(root / "T-3")]["ticket"]["resolution"] == (
        "malformed or unavailable"
    )
    assert by_path[str(root / "T-3")]["registration_state"] == "observed"
    assert "prunable" in by_path[str(root / "T-3")]
    assert by_path[str(root / "T-3")]["resources"]["worktree"].startswith("absent")
    assert by_path[str(root / "T-4")]["ticket"]["resolution"] == "missing"
    assert by_path[str(root / "T-5")]["resources"]["worktree"] == (
        "symlink; not followed"
    )
    assert by_path[str(foreign)]["ticket_id"] == "T-6"
    assert not any(row["ticket_id"] == "T-99" for row in by_path.values())
    assert all(row["status"] == "unproven" for row in by_path.values())
    assert [args[0] for args in commands] == ["worktree", "for-each-ref"]
    limited = done.workspace_inventory(limit=2)
    assert limited["truncated"] and not limited["scan_complete"]
    assert limited["decisions"] == result["decisions"][:2]
    assert snapshot(done.repo.parent) == before
    from devlegate.change_explorer import ObservationError

    def unavailable(repo, *args, **kwargs):
        if args[0] == "for-each-ref":
            raise ObservationError("local ref discovery failed")
        return bounded_local(repo, *args, **kwargs)

    monkeypatch.setattr(inspection, "_workspace_git", unavailable)
    with pytest.raises(DevlegateError, match="local ref discovery failed"):
        done.workspace_inventory()


def test_inventory_disappearance_and_changed_ref_remain_sampled(done, monkeypatch):
    from devlegate import inspection

    manager = done_manager(done)
    observed = inspection._workspace_git
    original = git(done.repo, "rev-parse", manager.branch).stdout.strip()

    def racing(repo, *args, **kwargs):
        result = observed(repo, *args, **kwargs)
        if args[0] == "for-each-ref":
            git(done.repo, "update-ref", f"refs/heads/{manager.branch}", "HEAD")
            shutil.rmtree(manager.path)
        return result

    monkeypatch.setattr(inspection, "_workspace_git", racing)
    result = done.workspace_inventory()
    row = result["decisions"][0]
    assert row["local_head"] == row["head"] == original
    assert row["registration_state"] == "observed"
    assert row["resources"]["worktree"].startswith("absent at path sample")
    assert row["status"] == "unproven"
    assert not result["scan_complete"]
    assert any("disappeared" in error for error in result["diagnostics"])
    assert result["consistency"].startswith("non-atomic local samples")


@pytest.mark.parametrize("command", ["ls", "prune"])
@pytest.mark.parametrize("output", ["--json", "--yaml", None])
def test_inventory_output(
    tmp_path, monkeypatch, capsys, command, output,
):
    from devlegate._vendor import nanoyaml

    root = "/home/operator/.local/state/devlegate/worktrees/project/work"
    head = "a123456789" * 4
    result = {
        "schema": "devlegate.workspace-inventory.v2", "control_head": head,
        "workspace_root": root,
        "scope": "direct children, registrations and local refs",
        "scan_complete": True, "diagnostics": [],
        "upstream": "unknown; not checked", "consistency": "non-atomic local samples",
        "decisions": [{
            "ticket_id": "TASK-235", "ticket": {"state": "done"},
            "path": root + "/TASK-235", "head": head, "local_head": head,
            "branch": "refs/heads/devlegate/work/TASK-235",
            "local_ref": "refs/heads/devlegate/work/TASK-235",
            "resources": {"worktree": "present directory", "local_ref": "observed"},
            "registration_state": "observed", "locked": True,
            "coordinate_conflict": True, "status": "unproven",
            "reason": "advisory local candidate; actual apply checks required",
        }],
    }
    monkeypatch.setattr(cli.RuntimeLocator, "from_env", lambda _: SimpleNamespace(
        socket_path=tmp_path / "unused.sock",
    ))

    def request(_path, method, payload, **kwargs):
        assert method == ("workspace-ls" if command == "ls" else "cleanup-workspaces")
        assert not kwargs.get("mutable", False)
        return result

    monkeypatch.setattr(cli, "request", request)
    if output:
        monkeypatch.setattr(cli, "render_grid",
                            lambda *_a, **_kw: pytest.fail("human grid"))
    else:
        monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
        monkeypatch.setattr(shutil, "get_terminal_size",
                            lambda **_: os.terminal_size((80, 24)))
    args = cli.build_parser().parse_args([
        "workspace", command, *([output] if output else []),
    ])
    assert cli._workspace_daemon(tmp_path / "unused.env", args) == 0
    rendered = capsys.readouterr().out
    if output:
        parse = json.loads if output == "--json" else nanoyaml.loads
        assert parse(rendered) == result
    else:
        table = [line for line in rendered.splitlines()
                 if line.startswith(("│", "┌", "├", "└"))]
        assert table and max(map(len, table)) <= 80
        assert root not in rendered and "refs/heads" not in rendered
        assert all(text in rendered for text in (
            "TASK-235", "done", "locked", "coordinate conflict", "unproven",
            "apply checks required", "Upstream: unknown; not checked", "Local scope:",
        ))
