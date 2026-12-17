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
    "boundary", ["ref", "commit-before", "commit", "acknowledgement"],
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
    hook(owner, "pre-commit", "printf x >> hook-count\n")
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
            or (boundary == "commit" and args[0] == "commit")
        ):
            fired = True
            raise OwnerLoss()
        return result

    def interrupt_record(formation):
        nonlocal fired
        original_record(formation)
        if (boundary == "acknowledgement" and formation.stage == "completed"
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
