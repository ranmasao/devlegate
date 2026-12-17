# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Native aggregate formation, hooks and ambiguous-effect replay boundaries."""

from pathlib import Path

import pytest
import test_rework_handoff as handoff
from _control_support import Devlegate, git
from runtime_helpers import run_test_iteration
from test_candidate_owner import owner_fixture, read_report
from test_rework_handoff import completed

from devlegate.runtime import DevlegateError

multi_commit_rework = handoff.multi_commit_rework


class OwnerLoss(BaseException):
    pass


def hook(owner, name, body):
    directory = Path(git(owner.repo, "rev-parse", "--absolute-git-dir").stdout.strip())
    path = directory / "hooks" / name
    path.write_text(
        '#!/bin/sh\ncase "$(git symbolic-ref --short HEAD)" in\n'
        'devlegate/work/*) ;;\n*) exit 0 ;;\nesac\n' + body
    )
    path.chmod(0o755)


def test_aggregate_return_to_base(multi_commit_rework, monkeypatch):
    owner, _config, prior = multi_commit_rework
    path = Path(prior.execution_path)
    inode = path.stat().st_ino
    git(path, "config", "core.excludesFile", str(path / "excludes"))
    (path / "excludes").write_text("cache\nexcludes\n")
    (path / "cache").write_text("ignored environment\n")
    commits = []
    from devlegate import runtime
    original = runtime._git

    def observe(cwd, *args, **kwargs):
        if cwd == path and args[0] == "commit":
            commits.append(args)
        return original(cwd, *args, **kwargs)

    monkeypatch.setattr(runtime, "_git", observe)

    def worker(workspace, *_args, **_kwargs):
        (path / "first.txt").unlink()
        git(path, "add", "-u", "first.txt")
        (path / "second.txt").unlink()
        return completed()

    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0
    current = read_report(owner)
    assert current.workspace_head == current.code_base_head
    assert current.execution_id != prior.execution_id
    assert path.stat().st_ino == inode
    assert (path / "cache").read_text() == "ignored environment\n"
    assert not git(path, "status", "--porcelain").stdout
    assert not commits
    formation = owner._runtime_store.formation(current.execution_id)
    assert formation.start == prior.workspace_head
    assert formation.after == current.code_base_head
    assert formation.returncode is None
    assert owner._runtime_store.execution_source(current.execution_id).product_ref
    handoff.publish_rework(owner, current)

    def unchanged(workspace, _prompt, *, revisions, **_kwargs):
        assert revisions.namespace.resolve("HEAD").identity == workspace.base_head
        assert revisions.namespace.resolve("HEAD-1").identity == prior.workspace_head
        assert revisions.explorer.changes("HEAD", "WORKTREE")["records"] == []
        return completed()

    monkeypatch.setattr(owner._workers, "run", unchanged)
    assert run_test_iteration(owner) == 0
    assert read_report(owner).workspace_head == current.workspace_head
    assert read_report(owner).execution_id != current.execution_id
    assert not commits


@pytest.mark.parametrize("changed", [False, True])
def test_installation_forms_exact_aggregate(multi_commit_rework, monkeypatch, changed):
    from devlegate import runtime

    owner, config, _prior = multi_commit_rework
    handoff.advance_product(owner.repo)
    observations = []
    roots = []
    original = runtime._git

    def observe(cwd, *args, **kwargs):
        result = original(cwd, *args, **kwargs)
        if (observations and cwd == Path(_prior.execution_path)
                and args[0] == "update-ref"):
            start = observations[0][0]
            # --all does not walk reflogs or unreachable loose objects. Transfer
            # scratch has already been released before worker launch.
            assert start in git(owner.repo, "rev-list", "--all").stdout.splitlines()
            roots.extend(git(owner.repo, "for-each-ref", "--format=%(refname)",
                             "--points-at", start).stdout.splitlines())
        return result

    monkeypatch.setattr(runtime, "_git", observe)

    def worker(workspace, *_args, **_kwargs):
        observations.append((workspace.head, git(workspace.path, "write-tree").stdout))
        if changed:
            (workspace.path / "third.txt").write_text("uncommitted worker WIP\n")
        return completed()

    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0
    binding = owner._execution_generation_binding()
    start, _index = observations[0]
    report = read_report(owner)
    # Technical installation is never review reuse.
    assert report.workspace_head != start
    assert git(binding.manager.path, "show", "-s", "--format=%P",
               report.workspace_head).stdout.strip() == report.code_base_head
    assert owner._runtime_store.formation(report.execution_id).start == start
    assert roots == [f"refs/devlegate/recovery/installation/{report.ticket_id}/"
                     f"{report.execution_id}"]
    assert not git(owner.repo, "for-each-ref", "--format=%(refname)",
                   "refs/devlegate/recovery/installation/").stdout
    restarted = Devlegate(config)
    source = restarted._runtime_store.execution_source(report.execution_id)
    assert source.checkpoint == report.workspace_head


def test_installed_worker_wip_force_retry_survives_restart(
    multi_commit_rework, monkeypatch, tmp_path,
):
    from git_support import control_publisher
    from test_force_retry import _force_command

    owner, config, prior = multi_commit_rework
    base = handoff.advance_product(owner.repo)
    starts = []

    def lost(workspace, *_args, execution_id, **_kwargs):
        starts.append(workspace.head)
        (workspace.path / "stranded.txt").write_text("actual installed WIP\n")
        binding = owner._execution_generation_binding()
        identity = {"execution_id": execution_id, "pid": 1, "pgid": 1, "sid": 1,
                    "boot_id": "absent-test-worker", "start_time": 0}
        binding.finish_operation("worker", {"identity": identity})
        owner._save_state("agent_running", execution_stage="worker-running",
                          worker_identity=identity)
        raise OwnerLoss()

    monkeypatch.setattr(owner._workers, "run", lost)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    assert starts[0] != base
    publisher = control_publisher(tmp_path)
    git(publisher, "pull", "--ff-only", "origin", "devlegate/control")
    ticket = publisher / "kanban/todo/T-1.md"
    ticket.write_text(ticket.read_text() + "\nChanged after installed worker loss.\n")
    git(publisher, "add", ".")
    git(publisher, "commit", "-m", "amend stranded ticket")
    git(publisher, "push", "origin", "HEAD:devlegate/control")
    restarted = Devlegate(config)
    monkeypatch.setattr(restarted._workers, "observe", lambda _identity: "absent")
    with restarted._lock():
        command = _force_command()
        restarted._validate_operator_admission(command)
        restarted._record_operator_admission(command)
    formation = restarted._runtime_store.formation(execution)
    assert formation.purpose == "force" and formation.start == starts[0]
    assert git(owner.repo, "show", "-s", "--format=%P",
               formation.after).stdout.strip() == base
    pin = f"refs/devlegate/recovery/force-retry/T-1/{execution}"
    assert git(owner.repo, "show", f"{pin}:stranded.txt").stdout == (
        "actual installed WIP\n"
    )
    assert not git(owner.repo, "for-each-ref",
                   "refs/devlegate/recovery/installation/").stdout
    final = Devlegate(config)

    def resumed(workspace, _prompt, *, revisions, **_kwargs):
        assert revisions.namespace.resolve("HEAD").identity == formation.after
        assert revisions.explorer.changes("HEAD", "WORKTREE")["records"] == []
        return completed()

    monkeypatch.setattr(final._workers, "run", resumed)
    assert run_test_iteration(final) == 0
    report = read_report(final)
    assert report.execution_id != execution
    assert report.execution_path == prior.execution_path
    assert git(owner.repo, "show", f"{pin}:stranded.txt").stdout == (
        "actual installed WIP\n"
    )


def test_settled_formation_replay_requires_exact_intent(tmp_path, monkeypatch):
    from dataclasses import replace

    from devlegate.checkpoint_formation import form
    from devlegate.execution_workspace import ExecutionWorkspaceError

    owner, _config = owner_fixture(tmp_path, monkeypatch)
    assert run_test_iteration(owner) == 0
    binding = owner._execution_generation_binding()
    formation = owner._runtime_store.formation(binding.intent["execution_id"])
    workspace = replace(binding.require_local(clean=True), head=formation.start)
    for purpose, message in (("force", formation.message),
                             ("review", formation.message + "changed")):
        with pytest.raises(ExecutionWorkspaceError, match="formation differs"):
            form(binding, workspace, message, retain=True, purpose=purpose,
                 record=lambda _row: pytest.fail("replay wrote formation"))


def test_installation_pin_lost_receipt_can_be_explicitly_disposed(
    multi_commit_rework, monkeypatch,
):
    from devlegate import runtime
    from devlegate.ticket_reset import admit, advance

    owner, config, prior = multi_commit_rework
    handoff.advance_product(owner.repo)
    original = runtime._git
    fired = False

    def interrupt(cwd, *args, **kwargs):
        nonlocal fired
        result = original(cwd, *args, **kwargs)
        if (not fired and args[0] == "update-ref"
                and any(arg.startswith("refs/devlegate/recovery/installation/")
                        for arg in args)):
            fired = True
            raise OwnerLoss()
        return result

    monkeypatch.setattr(runtime, "_git", interrupt)
    monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: completed())
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    assert owner._runtime_store.formation(execution).stage == "admitted"
    restarted = Devlegate(config)
    admit(restarted, prior.ticket_id)
    advance(restarted)
    assert restarted._state["ticket_reset"]["status"] == "queued"
    assert restarted._runtime_store.formation(execution).stage == "admitted"
    assert not Path(prior.execution_path).exists()
    assert not git(owner.repo, "for-each-ref",
                   "refs/devlegate/recovery/installation/").stdout


@pytest.mark.parametrize("behavior", ["modify", "refuse", "inconsistent", "signing"])
def test_native_commit_policy_and_hold(tmp_path, monkeypatch, behavior):
    owner, config = owner_fixture(tmp_path, monkeypatch)
    if behavior == "signing":
        git(owner.repo, "config", "commit.gpgSign", "true")
        git(owner.repo, "config", "gpg.program", "/nonexistent/devlegate-test-gpg")
    else:
        body = "printf x >> hook-count\n"
        if behavior == "modify":
            body += ("printf 'hook normalized\\n' >> implementation.txt\n"
                     "git add implementation.txt\n")
        elif behavior == "refuse":
            body += "printf 'hook refused\\n' >&2\nexit 1\n"
        else:
            body += "printf 'post commit WIP\\n' >> implementation.txt\n"
        # Keep instrumentation ignored, as an ordinary project hook would.
        exclude = Path(git(
            owner.repo, "rev-parse", "--absolute-git-dir",
        ).stdout.strip())
        excluded = exclude / "info" / "exclude"
        excluded.write_text(excluded.read_text() + "\nhook-count\n")
        hook(owner, "post-commit" if behavior == "inconsistent" else "pre-commit", body)
    if behavior == "modify":
        assert run_test_iteration(owner) == 0
        report = read_report(owner)
        formation = owner._runtime_store.formation(report.execution_id)
        assert formation.source_tree != formation.result_tree
        assert git(owner.repo, "show", "-s", "--format=%P",
                   report.workspace_head).stdout.strip() == report.code_base_head
        assert git(owner.repo, "show",
                   f"{report.workspace_head}:implementation.txt").stdout == (
                       "exact H\nhook normalized\n"
                   )
        return
    with pytest.raises(DevlegateError, match="aggregate commit"):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    formation = owner._runtime_store.formation(execution)
    assert formation.stage == "held"
    assert formation.stderr is not None
    assert owner._runtime_store.execution_source(execution) is None
    path = Path(owner._state["execution_path"])
    before = (path / "implementation.txt").read_bytes()
    if behavior == "refuse":
        assert "hook refused" in formation.stderr
    if behavior == "inconsistent":
        assert formation.returncode == 0 and formation.after != formation.base
    restarted = Devlegate(config)
    with pytest.raises(DevlegateError, match="formation held"):
        run_test_iteration(restarted)
    assert (path / "implementation.txt").read_bytes() == before
    if behavior != "signing":
        assert (path / "hook-count").read_text() == "x"
    else:
        # Explicit project-policy repair, not a production signing bypass.
        git(owner.repo, "config", "--unset", "commit.gpgSign")
    from devlegate.ticket_reset import admit, advance

    admit(restarted, "T-1")
    advance(restarted)
    assert restarted._state["ticket_reset"]["status"] == "queued"
    assert restarted._runtime_store.formation(execution) == formation
    assert not path.exists()


@pytest.mark.parametrize(
    "boundary", [
        "ref", "commit-before", "commit", "commit-refusal", "returned",
        "acknowledgement",
    ],
)
@pytest.mark.parametrize("advanced", [False, True])
def test_interrupted_aggregate_never_reinvokes_hooks(
    multi_commit_rework, monkeypatch, boundary, advanced,
):
    from devlegate import runtime

    owner, config, prior = multi_commit_rework
    if advanced:
        handoff.advance_product(owner.repo)
    path = Path(prior.execution_path)
    marker = path / "hook-count"
    common = Path(git(path, "rev-parse", "--git-common-dir").stdout.strip())
    excluded = common / "info" / "exclude"
    excluded.write_text(excluded.read_text() + "\nhook-count\n")
    hook(owner, "pre-commit", "printf x >> hook-count\n" + (
        "printf 'refused before lost return\n' >&2\nexit 1\n"
        if boundary == "commit-refusal" else ""
    ))
    original = runtime._git
    original_record = owner._record_formation
    fired = False

    def interrupt(cwd, *args, **kwargs):
        nonlocal fired
        if (not fired and cwd == path and boundary == "commit-before"
                and args[0] == "commit"):
            fired = True
            raise OwnerLoss()
        result = original(cwd, *args, **kwargs)
        if not fired and cwd == path and (
            (boundary == "ref" and args[0] == "update-ref")
            or (boundary in {"commit", "commit-refusal"} and args[0] == "commit")
        ):
            fired = True
            raise OwnerLoss()
        return result

    def interrupt_record(formation):
        nonlocal fired
        original_record(formation)
        if (((boundary == "acknowledgement" and formation.stage == "completed")
             or (boundary == "returned" and formation.stage == "returned"))
                and not fired):
            fired = True
            raise OwnerLoss()

    def worker(workspace, *_args, **_kwargs):
        (path / "third.txt").write_text("aggregate\n")
        return completed()

    monkeypatch.setattr(runtime, "_git", interrupt)
    monkeypatch.setattr(owner, "_record_formation", interrupt_record)
    monkeypatch.setattr(owner._workers, "run", worker)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    assert fired
    if boundary == "returned":
        formation = owner._runtime_store.formation(owner._state["execution_id"])
        assert formation.stage == "returned" and formation.returncode == 0
        assert formation.after is None and formation.result_tree is None
        assert git(path, "rev-parse", "HEAD").stdout.strip() != formation.base
    if boundary == "commit-refusal":
        formation = owner._runtime_store.formation(owner._state["execution_id"])
        assert formation.stage == "commit-admitted"
        assert git(path, "rev-parse", "HEAD").stdout.strip() == formation.base
    index = git(path, "write-tree").stdout
    restarted = Devlegate(config)
    if boundary == "acknowledgement":
        assert run_test_iteration(restarted) == 0
        assert read_report(restarted).workspace_head != prior.workspace_head
    else:
        with pytest.raises(DevlegateError, match="formation"):
            run_test_iteration(restarted)
        assert restarted._runtime_store.execution_source(
            owner._state["execution_id"],
        ) is None
    assert git(path, "write-tree").stdout == index
    if boundary in {"ref", "commit-before"}:
        assert not marker.exists()
    else:
        assert marker.read_text() == "x"
    if boundary != "acknowledgement":
        from devlegate.ticket_reset import admit, advance

        admit(restarted, prior.ticket_id)
        advance(restarted)
        reset = restarted._state["ticket_reset"]
        assert reset["status"] == "queued", reset["blocker"]
        assert not path.exists()
        assert restarted._runtime_store.formation(
            owner._state["execution_id"],
        ).stage != "completed"
        assert not git(restarted.repo, "for-each-ref", "--format=%(refname)",
                       "refs/devlegate/recovery/installation/").stdout


@pytest.mark.parametrize("unattributable", ["hook-source", "foreign-head"])
def test_returned_cut_disposition_preserves_unattributable_source(
    multi_commit_rework, monkeypatch, unattributable,
):
    from devlegate.resource_binding import UnprovenResource
    from devlegate.ticket_reset import admit, advance

    owner, config, prior = multi_commit_rework
    path = Path(prior.execution_path)
    marker = path / "hook-count"
    common = Path(git(path, "rev-parse", "--git-common-dir").stdout.strip())
    excluded = common / "info" / "exclude"
    excluded.write_text(excluded.read_text() + "\nhook-count\n")
    hook(owner, "pre-commit", "printf x >> hook-count\n" + (
        "printf 'hook source\n' > third.txt\ngit add third.txt\n"
        if unattributable == "hook-source" else ""
    ))
    record = owner._record_formation

    def interrupt(formation):
        record(formation)
        if formation.stage == "returned":
            raise OwnerLoss()

    def worker(_workspace, *_args, **_kwargs):
        (path / "third.txt").write_text("worker source\n")
        return completed()

    monkeypatch.setattr(owner, "_record_formation", interrupt)
    monkeypatch.setattr(owner._workers, "run", worker)
    with pytest.raises(OwnerLoss):
        run_test_iteration(owner)
    execution = owner._state["execution_id"]
    formation = owner._runtime_store.formation(execution)
    assert formation.stage == "returned" and formation.returncode == 0
    if unattributable == "foreign-head":
        # A foreign child with the same base/tree still has no admitted message.
        foreign = git(path, "commit-tree", "HEAD^{tree}", "-p", formation.base,
                      "-m", "operator commit").stdout.strip()
        git(path, "update-ref", "HEAD", foreign)
    head = git(path, "rev-parse", "HEAD").stdout
    index = git(path, "write-tree").stdout
    content = (path / "third.txt").read_bytes()
    restarted = Devlegate(config)
    monkeypatch.setattr(restarted._workers, "run",
                        lambda *_a, **_k: pytest.fail("relaunch"))
    with pytest.raises(DevlegateError, match="formation"):
        run_test_iteration(restarted)
    admit(restarted, prior.ticket_id)
    with pytest.raises(UnprovenResource, match="foreign or unattributable HEAD"):
        advance(restarted)
    reset = restarted._state["ticket_reset"]
    assert reset["status"] != "queued"
    assert reset["blocker"] == (
        "uncertain formation has foreign or unattributable HEAD; preserve source"
    )
    assert git(path, "rev-parse", "HEAD").stdout == head
    assert git(path, "write-tree").stdout == index
    assert (path / "third.txt").read_bytes() == content
    assert marker.read_text() == "x"
    assert restarted._runtime_store.execution_source(execution) is None
