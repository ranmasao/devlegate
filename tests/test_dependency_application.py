# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real native dependency effect boundaries."""

import os
import shutil
from pathlib import Path

import pytest

from devlegate.git import run_git
from devlegate.workspace_application import (
    ApplicationHold,
    NativeApplication,
    dependency_name,
)


@pytest.fixture
def dependency(tmp_path):
    def git(path, *args, **kwargs):
        return run_git(path, "-c", "protocol.file.allow=always", *args, **kwargs)

    sub = tmp_path / "sub"
    sub.mkdir()
    git(sub, "init", "-b", "main")
    git(sub, "config", "user.name", "Dependency Test")
    git(sub, "config", "user.email", "dependency@example.test")
    (sub / "file").write_text("H\n")
    (sub / "locked").mkdir()
    (sub / "locked/entry").write_text("H\n")
    git(sub, "add", ".")
    git(sub, "commit", "-m", "H")
    old = git(sub, "rev-parse", "HEAD").stdout.strip()
    (sub / "file").write_text("C\n")
    (sub / "locked/entry").write_text("C\n")
    git(sub, "commit", "-am", "C")
    new = git(sub, "rev-parse", "HEAD").stdout.strip()
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Dependency Test")
    git(repo, "config", "user.email", "dependency@example.test")
    git(repo, "submodule", "add", str(sub), "dep")
    git(repo / "dep", "checkout", "--detach", old)
    git(repo, "add", ".")
    git(repo, "commit", "-m", "H")
    before = git(repo, "rev-parse", "HEAD").stdout.strip()
    git(repo / "dep", "checkout", "--detach", new)
    git(repo, "commit", "-am", "C")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    git(repo / "dep", "checkout", "--detach", old)
    git(repo, "read-tree", "--no-recurse-submodules", "-m", "-u", after, before)
    return repo, before, after, old, new, git


def native(dependency, runner=run_git):
    repo, before, after, _old, _new, _git = dependency
    admin = Path(run_git(repo, "rev-parse", "--absolute-git-dir").stdout.strip())
    return NativeApplication(repo, admin, before, after, runner=runner)


@pytest.mark.parametrize("cut", ["outer-index", "nested-index", "nested-ref", None])
def test_changed_dependency_observes_and_resumes_native_cuts(dependency, cut):
    repo, before, after, old, new, git = dependency
    # This fixture has an old index under an unchanged physical outer ref. The
    # application contract does not derive nested eligibility from that ref.
    git(repo, "update-ref", "HEAD", before, after)
    (repo / "dep/environment").mkdir()
    (repo / "dep/environment/config").write_bytes(b"independent ignored bytes\x00")
    git(repo / "dep", "config", "core.excludesFile", str(repo / "ignore"))
    (repo / "ignore").write_text("environment/\n")
    admin = Path(git(repo / "dep", "rev-parse", "--absolute-git-dir").stdout.strip())
    identities = [(repo / "dep").stat().st_ino, admin.stat().st_ino]
    calls = []
    fired = False

    class LostAcknowledgement(Exception):
        pass

    def runner(path, *args, **kwargs):
        nonlocal fired
        calls.append((path, args))
        result = run_git(path, *args, **kwargs)
        hit = ((cut == "outer-index" and path == repo and "read-tree" in args)
               or (cut == "nested-index" and path == repo / "dep"
                   and "read-tree" in args)
               or (cut == "nested-ref" and path == repo / "dep"
                   and "update-ref" in args and "HEAD" in args))
        if hit and not fired:
            fired = True
            raise LostAcknowledgement()
        return result

    application = native(dependency, runner)
    admitted = application.identity()
    if cut:
        with pytest.raises(LostAcknowledgement):
            application.apply(admitted)
    else:
        application.apply(admitted)
    reads = sum("read-tree" in args for _path, args in calls)
    resumed = native(dependency, runner)
    resumed.apply(admitted)
    assert resumed.state() == "after"
    assert git(repo / "dep", "rev-parse", "HEAD").stdout.strip() == new
    assert git(repo, "rev-parse", "HEAD").stdout.strip() == before
    assert git(repo, "write-tree").stdout.strip() == git(
        repo, "rev-parse", f"{after}^{{tree}}",
    ).stdout.strip()
    assert (repo / "dep/environment/config").read_bytes() == (
        b"independent ignored bytes\x00"
    )
    assert identities == [(repo / "dep").stat().st_ino, admin.stat().st_ino]
    assert sum("read-tree" in args for _path, args in calls) == (
        reads + (1 if cut == "outer-index" else 0)
    )
    for pinned in (old, new):
        assert git(repo, "rev-parse",
                   f"refs/devlegate/dependencies/{pinned}").stdout.strip() == pinned
    assert not any("checkout" in args or "reset" in args or "submodule" in args
                   for _path, args in calls)


def test_changed_dependency_unknown_nested_raw_holds(dependency):
    repo, _before, _after, _old, _new, _git = dependency
    application = native(dependency)
    admitted = application.identity()
    (repo / "dep/file").write_bytes(b"operator material\x00")
    with pytest.raises(ApplicationHold, match="raw/index"):
        application.apply(admitted)
    assert (repo / "dep/file").read_bytes() == b"operator material\x00"


def test_native_scope_cannot_hide_gitlinks_with_local_ignore_policy(dependency):
    repo, _before, after, _old, new, git = dependency
    git(repo, "config", "submodule.dep.ignore", "all")
    application = native(dependency)
    assert application.names == ["dep"]
    assert [fact.path for fact in application.identity().dependencies] == ["dep"]
    application.apply(application.identity())
    assert git(repo / "dep", "rev-parse", "HEAD").stdout.strip() == new
    assert git(repo, "write-tree").stdout.strip() == git(
        repo, "rev-parse", f"{after}^{{tree}}",
    ).stdout.strip()


@pytest.mark.parametrize("foreign", ["different", "symbolic"])
def test_dependency_retention_refuses_foreign_roots(dependency, foreign):
    repo, before, _after, old, _new, git = dependency
    ref = f"refs/devlegate/dependencies/{old}"
    if foreign == "different":
        git(repo, "update-ref", ref, before)
    else:
        git(repo, "fetch", "--no-tags", "--no-write-fetch-head", str(repo / "dep"), old)
        git(repo, "update-ref", "refs/heads/held-nested", old)
        git(repo, "symbolic-ref", ref, "refs/heads/held-nested")
    admin = Path(git(repo, "rev-parse", "--absolute-git-dir").stdout.strip())
    index = (admin / "index").read_bytes()
    with pytest.raises(ApplicationHold, match="dependency root.*differs|not direct"):
        native(dependency)
    assert (admin / "index").read_bytes() == index
    assert (repo / "dep/file").read_text() == "H\n"


def test_changed_dependency_fetches_only_exact_missing_object(dependency):
    repo, before, previous, old, _new, git = dependency
    origin = repo.parent / "sub"
    (origin / "file").write_text("new remote C\n")
    git(origin, "commit", "-am", "new remote dependency")
    new = git(origin, "rev-parse", "HEAD").stdout.strip()
    git(repo, "update-index", "--cacheinfo", f"160000,{new},dep")
    git(repo, "commit", "-m", "exact remote dependency result")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    git(repo, "read-tree", "--no-recurse-submodules", "-m", "-u", after, before)
    nested = repo / "dep"
    refs = git(nested, "for-each-ref").stdout
    assert git(nested, "rev-parse", "HEAD").stdout.strip() == old
    admin = Path(git(repo, "rev-parse", "--absolute-git-dir").stdout.strip())
    application = NativeApplication(repo, admin, before, after, runner=run_git)
    # Object acquisition is not materialization or a ref transition.
    assert git(nested, "rev-parse", "HEAD").stdout.strip() == old
    assert git(nested, "for-each-ref").stdout == refs
    assert (nested / "file").read_text() == "H\n"
    assert git(repo, "rev-parse",
               f"refs/devlegate/dependencies/{new}").stdout.strip() == new
    application.apply(application.identity())
    assert git(nested, "rev-parse", "HEAD").stdout.strip() == new
    assert (nested / "file").read_text() == "new remote C\n"
    assert previous != after


def test_real_partial_nested_unpack_holds_without_reapplication(dependency):
    repo, _before, _after, old, new, git = dependency
    application = native(dependency)
    admitted = application.identity()
    nested = repo / "dep"
    admin = Path(git(nested, "rev-parse", "--absolute-git-dir").stdout.strip())
    index = (admin / "index").read_bytes()
    (nested / "locked").chmod(0o555)
    try:
        with pytest.raises(ApplicationHold, match="native H-to-C application refused"):
            application.apply(admitted)
        assert (nested / "file").read_text() == "C\n"
        assert (nested / "locked/entry").read_text() == "H\n"
        assert (admin / "index").read_bytes() == index
        with pytest.raises(ApplicationHold, match="raw/index|partial"):
            native(dependency).apply(admitted)
        assert (nested / "file").read_text() == "C\n"
        assert (admin / "index").read_bytes() == index
        for pinned in (old, new):
            assert git(repo, "rev-parse",
                       f"refs/devlegate/dependencies/{pinned}").stdout.strip() == pinned
    finally:
        (nested / "locked").chmod(0o755)


def test_recursive_changed_dependency_retains_each_nested_object_root(
    dependency, tmp_path,
):
    repo, _before, _after, _old, _new, git = dependency
    inner = tmp_path / "inner"
    inner.mkdir()
    git(inner, "init", "-b", "main")
    git(inner, "config", "user.name", "Nested Test")
    git(inner, "config", "user.email", "nested@example.test")
    (inner / "file").write_text("inner H\n")
    git(inner, "add", ".")
    git(inner, "commit", "-m", "inner H")
    old_inner = git(inner, "rev-parse", "HEAD").stdout.strip()
    nested = repo / "dep"
    git(nested, "config", "user.name", "Nested Test")
    git(nested, "config", "user.email", "nested@example.test")
    git(nested, "submodule", "add", str(inner), "inner")
    (nested / "survivor").write_text("tracked survivor\n")
    git(nested, "add", ".")
    git(nested, "commit", "-m", "nested H")
    old = git(nested, "rev-parse", "HEAD").stdout.strip()
    git(repo, "add", "dep")
    git(repo, "commit", "-m", "outer H")
    before = git(repo, "rev-parse", "HEAD").stdout.strip()
    git(nested / "inner", "checkout", "--detach")
    git(nested / "inner", "config", "user.name", "Nested Test")
    git(nested / "inner", "config", "user.email", "nested@example.test")
    (nested / "inner/file").write_text("inner C\n")
    git(nested / "inner", "commit", "-am", "inner C")
    new_inner = git(nested / "inner", "rev-parse", "HEAD").stdout.strip()
    git(nested, "commit", "-am", "nested C")
    new = git(nested, "rev-parse", "HEAD").stdout.strip()
    git(repo, "add", "dep")
    git(repo, "commit", "-m", "outer C")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    git(nested / "inner", "checkout", "--detach", old_inner)
    git(nested, "checkout", "--detach", old)
    git(repo, "read-tree", "--no-recurse-submodules", "-m", "-u", after, before)
    git(nested, "update-index", "--assume-unchanged", "survivor")
    (nested / "survivor").write_bytes(b"operator survivor\x00\xff")
    admin = Path(git(repo, "rev-parse", "--absolute-git-dir").stdout.strip())
    application = NativeApplication(repo, admin, before, after, runner=run_git)
    admitted = application.identity()
    assert [(d.path, d.before, d.after) for d in admitted.dependencies] == [
        ("dep", old, new), ("dep/inner", old_inner, new_inner),
    ]
    application.apply(admitted)
    assert application.state() == "after"
    assert (nested / "inner/file").read_text() == "inner C\n"
    assert (nested / "survivor").read_bytes() == b"operator survivor\x00\xff"
    assert git(nested, "ls-files", "-v", "survivor").stdout == "h survivor\n"
    for pinned in (old, new, old_inner, new_inner):
        assert git(repo, "rev-parse",
                   f"refs/devlegate/dependencies/{pinned}").stdout.strip() == pinned


def test_dependency_roots_survive_real_worktree_retirement_and_package_history(
    dependency, tmp_path, monkeypatch,
):
    from tools import ticket_source

    repo, before, after, old, new, git = dependency
    path = tmp_path / "cycle"
    git(repo, "worktree", "add", "--detach", str(path), before)
    git(path, "submodule", "update", "--init", "--recursive")
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    nested_admin = Path(git(path / "dep", "rev-parse",
                            "--absolute-git-dir").stdout.strip())
    application = NativeApplication(path, admin, before, after, runner=run_git,
                                    retention=repo)
    application.apply(application.identity())
    git(repo, "worktree", "remove", "--force", str(path))
    assert not admin.exists() and not nested_admin.exists()
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "gc", "--prune=now")
    for pinned in (old, new):
        assert git(repo, "rev-parse",
                   f"refs/devlegate/dependencies/{pinned}").stdout.strip() == pinned
    target = tmp_path / "historical-source"
    ticket_source.clone_at(repo, target, before)
    original = ticket_source.clone_at
    origins = []

    def clone(origin, destination, pinned):
        origins.append((origin, pinned))
        return original(origin, destination, pinned)

    monkeypatch.setattr(ticket_source, "clone_at", clone)
    ticket_source.prepare_submodules(repo, target, before, live=False)
    assert origins == [(repo, old)]
    assert (target / "dep/file").read_text() == "H\n"


@pytest.fixture
def removed_dependency(dependency, tmp_path):
    repo, before, _after, old, _new, git = dependency
    git(repo, "rm", "-f", "dep")
    git(repo, "commit", "-m", "remove dependency")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    path = tmp_path / "cycle"
    git(repo, "worktree", "add", "--detach", str(path), before)
    git(path, "submodule", "update", "--init", "--recursive")
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    return repo, path, admin, before, after, old, git


@pytest.mark.parametrize("cut", ["outer-index", "nested-index", "gitfile", None])
def test_removed_dependency_resumes_exact_native_empty_cut(
    removed_dependency, monkeypatch, cut,
):
    repo, path, admin, before, after, old, git = removed_dependency
    nested = path / "dep"
    nested_admin = Path(git(nested, "rev-parse", "--absolute-git-dir").stdout.strip())
    identity = [p.stat().st_ino for p in (path, admin)]
    fired = False
    calls = []

    class ProcessLoss(Exception):
        pass

    def runner(directory, *args, **kwargs):
        nonlocal fired
        calls.append((directory, args))
        result = run_git(directory, *args, **kwargs)
        if not fired and "read-tree" in args and "-u" in args and (
            (cut == "outer-index" and directory == path)
            or (cut == "nested-index" and directory == nested)
        ):
            fired = True
            raise ProcessLoss()
        return result

    original_unlink = Path.unlink

    def unlink(filename, *args, **kwargs):
        nonlocal fired
        original_unlink(filename, *args, **kwargs)
        if cut == "gitfile" and filename == nested / ".git" and not fired:
            fired = True
            raise ProcessLoss()

    monkeypatch.setattr(Path, "unlink", unlink)
    application = NativeApplication(path, admin, before, after, runner=runner,
                                    retention=repo)
    admitted = application.identity()
    assert [(d.path, d.effect) for d in admitted.dependencies] == [("dep", "remove")]
    if cut:
        with pytest.raises(ProcessLoss):
            application.apply(admitted)
        assert fired
    else:
        application.apply(admitted)
    application = NativeApplication(path, admin, before, after, runner=runner,
                                    retention=repo)
    application.apply(admitted)
    assert application.state() == "after"
    assert not nested.exists() and nested_admin.exists()
    assert [p.stat().st_ino for p in (path, admin)] == identity
    assert git(path, "rev-parse", "HEAD").stdout.strip() == before
    assert git(path, "write-tree").stdout.strip() == git(
        repo, "rev-parse", f"{after}^{{tree}}",
    ).stdout.strip()
    assert git(repo, "rev-parse",
               f"refs/devlegate/dependencies/{old}").stdout.strip() == old
    assert not any("worktree" in args or "submodule" in args or "reset" in args
                   for _directory, args in calls)


@pytest.mark.parametrize("material", ["ignored", "untracked", "dirty"])
def test_removed_dependency_refuses_surviving_material(removed_dependency, material):
    repo, path, admin, before, after, _old, git = removed_dependency
    nested = path / "dep"
    if material == "ignored":
        (admin / "dependency-ignore").write_text("precious\n")
        git(nested, "config", "core.excludesFile", str(admin / "dependency-ignore"))
    precious = nested / ("file" if material == "dirty" else "precious")
    precious.write_bytes(b"operator material\x00\xff")
    index = (admin / "index").read_bytes()
    application = NativeApplication(path, admin, before, after, runner=run_git,
                                    retention=repo)
    with pytest.raises(ApplicationHold, match="raw/index|untracked/ignored"):
        application.apply(application.identity())
    assert (admin / "index").read_bytes() == index
    assert precious.read_bytes() == b"operator material\x00\xff"
    assert (nested / ".git").exists()


@pytest.fixture(params=["add", "rename", "rename-admin", "rename-changed"])
def added_dependency(dependency, tmp_path, request):
    repo, original, _after, old, _new, git = dependency
    if request.param == "add":
        git(repo, "rm", "-f", "dep")
        git(repo, "commit", "-m", "no dependency")
        before = git(repo, "rev-parse", "HEAD").stdout.strip()
        git(repo, "submodule", "add", "--name", "added", str(tmp_path / "sub"), "new")
    else:
        before = original
        if request.param == "rename-changed":
            git(repo / "dep", "checkout", "--detach", _new)
        git(repo, "mv", "dep", "new")
        if request.param == "rename-admin":
            git(repo, "config", "-f", ".gitmodules", "--rename-section",
                "submodule.dep", "submodule.moved")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "add or rename dependency")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    path = tmp_path / "cycle"
    git(repo, "worktree", "add", "--detach", str(path), before)
    git(path, "submodule", "update", "--init", "--recursive")
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    return repo, path, admin, before, after, old, git


@pytest.mark.parametrize("cut", [None, "outer-index", "added-index"])
def test_added_or_renamed_dependency_replays_exact_native_result(added_dependency, cut):
    repo, path, admin, before, after, _old, git = added_dependency
    registration = git(repo, "worktree", "list", "--porcelain").stdout
    inode = path.stat().st_ino
    fired = False
    calls = []

    class LostAcknowledgement(Exception):
        pass

    def runner(directory, *args, **kwargs):
        nonlocal fired
        calls.append(args)
        result = run_git(directory, *args, **kwargs)
        if not fired and "read-tree" in args and "-u" in args and (
            (cut == "outer-index" and directory == path)
            or (cut == "added-index" and f"--work-tree={path / 'new'}" in args)
        ):
            fired = True
            raise LostAcknowledgement()
        return result

    application = NativeApplication(path, admin, before, after, runner=runner,
                                    retention=repo)
    admitted = application.identity()
    assert application.state() == "before"
    assert any(fact.path == "new" and fact.effect == "add"
               for fact in admitted.dependencies)
    if cut:
        with pytest.raises(LostAcknowledgement):
            application.apply(admitted)
        assert fired
    else:
        application.apply(admitted)
    resumed = NativeApplication(path, admin, before, after, runner=runner,
                                retention=repo, admitted=admitted)
    resumed.apply(admitted)
    assert resumed.state() == "after"
    assert (path / "new/file").read_text() in {"H\n", "C\n"}
    assert not (path / "dep").exists()
    assert path.stat().st_ino == inode
    assert git(repo, "worktree", "list", "--porcelain").stdout == registration
    assert not any("worktree" in args or "submodule" in args or "reset" in args
                   for args in calls)


@pytest.mark.parametrize("occupancy", [
    "ignored", "symlink", "foreign-admin", "foreign-checkout",
])
def test_added_dependency_refuses_unknown_occupancy_without_effects(
    added_dependency, occupancy,
):
    repo, path, admin, before, after, _old, git = added_dependency
    new = path / "new"
    if occupancy == "symlink":
        new.symlink_to(repo / "new", target_is_directory=True)
    elif occupancy == "foreign-admin":
        module = dependency_name(lambda *args, **kwargs: git(repo, *args, **kwargs),
                                 after, "new")
        # A renamed module's old administration is already legitimately owned;
        # occupy an otherwise unused target name to exercise the same refusal.
        if (admin / "modules" / module).exists():
            new.mkdir()
            (new / "foreign").write_bytes(b"operator bytes\x00")
        else:
            (admin / "modules" / module).mkdir(parents=True)
            (admin / "modules" / module / "foreign").write_bytes(b"operator bytes\x00")
    elif occupancy == "foreign-checkout":
        new.mkdir()
        git(new, "init")
    else:
        new.mkdir()
        (new / "precious").write_bytes(b"operator bytes\x00")
        git(path, "config", "core.excludesFile", str(admin / "dependency-ignore"))
        (admin / "dependency-ignore").write_text("new/\n")
    index = (admin / "index").read_bytes()
    old_material = ((path / "dep/file").read_bytes()
                    if (path / "dep/file").exists() else None)
    with pytest.raises(ApplicationHold, match="unsafe|occupied|occupants"):
        NativeApplication(path, admin, before, after, runner=run_git, retention=repo)
    assert (admin / "index").read_bytes() == index
    if old_material is not None:
        assert (path / "dep/file").read_bytes() == old_material
    if occupancy == "ignored":
        assert (new / "precious").read_bytes() == b"operator bytes\x00"


def test_added_dependency_real_partial_unpack_preserves_index_and_files(
    added_dependency,
):
    repo, path, admin, before, after, _old, git = added_dependency
    application = NativeApplication(path, admin, before, after, runner=run_git,
                                    retention=repo)
    admitted = application.identity()
    dependency = application.dependencies["new"]
    original_git = dependency.git

    def git_with_obstruction(*args, **kwargs):
        if "read-tree" in args and "-u" in args:
            locked = path / "new/locked"
            locked.mkdir(exist_ok=True)
            locked.chmod(0o555)
        return original_git(*args, **kwargs)

    dependency.git = git_with_obstruction
    try:
        with pytest.raises(ApplicationHold, match="native H-to-C application refused"):
            application.apply(admitted)
        assert (path / "new/file").read_text() in {"H\n", "C\n"}
        actual_index = (dependency.admin / "index").read_bytes()
        with pytest.raises(ApplicationHold, match="raw/index|partial"):
            NativeApplication(path, admin, before, after, runner=run_git,
                              retention=repo, admitted=admitted).apply(admitted)
        assert (dependency.admin / "index").read_bytes() == actual_index
    finally:
        if (path / "new/locked").exists():
            (path / "new/locked").chmod(0o755)


@pytest.mark.parametrize("replay", [False, True])
def test_added_nested_closure_survives_retirement_and_packages_exact_target(
    added_dependency, tmp_path, replay,
):
    from tools import ticket_source

    repo, path, admin, before, _after, _old, git = added_dependency
    new = repo / "new"
    git(new, "config", "user.name", "Nested Addition")
    git(new, "config", "user.email", "nested@example.test")
    git(new, "submodule", "add", str(tmp_path / "sub"), "inner")
    git(new, "commit", "-am", "add recursive dependency")
    git(repo, "add", "new")
    git(repo, "commit", "-m", "recursive target")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    class ProcessLoss(Exception):
        pass

    def interrupt(directory, *args, **kwargs):
        result = run_git(directory, *args, **kwargs)
        if (replay and "read-tree" in args and "-u" in args
                and f"--work-tree={path / 'new/inner'}" in args):
            raise ProcessLoss()
        return result

    application = NativeApplication(path, admin, before, after, runner=interrupt,
                                    retention=repo)
    admitted = application.identity()
    assert {fact.path for fact in admitted.dependencies} >= {"new", "new/inner"}
    if replay:
        with pytest.raises(ProcessLoss):
            application.apply(admitted)
        application = NativeApplication(path, admin, before, after, runner=run_git,
                                        retention=repo, admitted=admitted)
    application.apply(admitted)
    assert application.state() == "after"
    assert (path / "new/inner/file").read_text() == "C\n"
    git(repo, "worktree", "remove", "--force", str(path))
    assert not admin.exists()
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "gc", "--prune=now")
    for fact in admitted.dependencies:
        if fact.effect != "remove":
            assert git(repo, "rev-parse",
                       f"refs/devlegate/dependencies/{fact.after}").stdout.strip() == (
                fact.after
            )
    target = tmp_path / "historical-target"
    ticket_source.clone_at(repo, target, after)
    ticket_source.prepare_submodules(repo, target, after, live=False)
    assert (target / "new/inner/file").read_text() == "C\n"


@pytest.mark.parametrize("added_dependency", ["rename", "rename-changed"],
                         indirect=True)
def test_rename_reopens_after_worktree_config_before_attachment(added_dependency):
    repo, path, admin, before, after, _old, _git = added_dependency
    calls = []

    class ProcessLoss(Exception):
        pass

    def runner(directory, *args, **kwargs):
        calls.append(args)
        result = run_git(directory, *args, **kwargs)
        if args[-3:] == ("config", "core.worktree", os.path.relpath(
            path / "new", admin / "modules/dep",
        )):
            raise ProcessLoss()
        return result

    application = NativeApplication(path, admin, before, after, runner=runner,
                                    retention=repo)
    admitted = application.identity()
    with pytest.raises(ProcessLoss):
        application.apply(admitted)
    assert not (path / "new/.git").exists()
    # The acknowledged native config value is observed, not written again.
    resumed = NativeApplication(path, admin, before, after, runner=runner,
                                retention=repo, admitted=admitted)
    resumed.apply(admitted)
    assert resumed.state() == "after"
    assert sum(args[-3:] == ("config", "core.worktree", os.path.relpath(
        path / "new", admin / "modules/dep",
    ))
                for args in calls) == 1


@pytest.mark.parametrize("recursive", [False, True])
@pytest.mark.parametrize("cut", [None, "outer-index", "attachment", "nested-index"])
@pytest.mark.parametrize("added_dependency", ["add"], indirect=True)
def test_native_added_dependency_later_renames_same_admin(
    added_dependency, tmp_path, recursive, cut,
):
    repo, path, admin, before, after, _old, git = added_dependency
    if recursive:
        git(repo / "new", "config", "user.name", "Nested Rename")
        git(repo / "new", "config", "user.email", "nested@example.test")
        git(repo / "new", "submodule", "add", str(tmp_path / "sub"), "inner")
        git(repo / "new", "commit", "-am", "recursive source")
        git(repo, "commit", "-am", "recursive source")
        after = git(repo, "rev-parse", "HEAD").stdout.strip()
    first = NativeApplication(path, admin, before, after, runner=run_git,
                              retention=repo)
    first.apply(first.identity())
    assert first.state() == "after"
    git(path, "update-ref", "HEAD", after, before)
    dependency_admin = Path(git(path / "new", "rev-parse",
                                "--absolute-git-dir").stdout.strip())
    assert git(path / "new", "config", "--path", "--get", "core.worktree").stdout
    assert git(path / "new", "remote", "get-url", "origin").stdout.strip() == str(
        tmp_path / "sub",
    )
    first_copy = tmp_path / "first-copy"
    first_copy.mkdir()
    shutil.copytree(repo, first_copy / "repo")
    shutil.copytree(path, first_copy / "cycle")
    for relative in (["new", "new/inner"] if recursive else ["new"]):
        copied = first_copy / "cycle" / relative
        assert git(copied, "rev-parse", "--show-toplevel").stdout.strip() == str(copied)
    git(repo, "mv", "new", "renamed")
    git(repo, "commit", "-am", "later rename")
    target = git(repo, "rev-parse", "HEAD").stdout.strip()
    calls = []
    fired = False

    class ProcessLoss(Exception):
        pass

    def interrupt(directory, *args, **kwargs):
        nonlocal fired
        calls.append((directory, args))
        result = run_git(directory, *args, **kwargs)
        if not fired and (
            (cut == "outer-index" and directory == path and "read-tree" in args)
            or (cut == "attachment" and args[-3:-1] == ("config", "core.worktree"))
            or (cut == "nested-index" and "read-tree" in args and "-u" in args
                and f"--work-tree={path / 'renamed'}" in args)
        ):
            fired = True
            raise ProcessLoss()
        return result

    application = NativeApplication(path, admin, after, target, runner=interrupt,
                                    retention=repo)
    admitted = application.identity()
    if cut:
        with pytest.raises(ProcessLoss):
            application.apply(admitted)
        assert fired
    else:
        application.apply(admitted)
    resumed = NativeApplication(path, admin, after, target, runner=run_git,
                                retention=repo, admitted=admitted)
    resumed.apply(admitted)
    assert resumed.state() == "after"
    assert not (path / "new").exists()
    assert Path(git(path / "renamed", "rev-parse", "--absolute-git-dir").stdout.strip()
                ) == dependency_admin
    assert (path / "renamed/file").read_text() == "C\n"
    if recursive:
        assert (path / "renamed/inner/file").read_text() == "C\n"
    # Native relative attachment/config remains coherent in a stopped copy of
    # the complete repository and its owned cycle, without rewriting metadata.
    git(path, "update-ref", "HEAD", target, after)
    restored = tmp_path / "restored"
    restored.mkdir()
    shutil.copytree(repo, restored / "repo")
    shutil.copytree(path, restored / "cycle")
    # The outer worktree's registration is outside the module attachment contract.
    # Route it explicitly; all nested Gitfiles/core.worktree must work as copied.
    for relative in (["renamed", "renamed/inner"] if recursive else ["renamed"]):
        copied = restored / "cycle" / relative
        assert git(copied, "rev-parse", "--show-toplevel").stdout.strip() == str(copied)


@pytest.mark.parametrize(("cut", "availability"), [
    (False, "available"), (True, "available"),
    (False, "unavailable"), (False, "denied"),
])
def test_remote_only_recursive_addition_and_later_advancement(
    dependency, tmp_path, cut, availability,
):
    repo, before, _after, _old, _new, git = dependency
    git(repo, "update-ref", "HEAD", before)
    canonical = tmp_path / "canonical"
    git(tmp_path, "clone", str(repo), str(canonical))
    git(repo, "remote", "add", "origin", str(canonical))
    git(canonical, "config", "user.name", "Canonical")
    git(canonical, "config", "user.email", "canonical@example.test")
    module = tmp_path / "new-module"
    inner = tmp_path / "inner"
    for location in (inner, module):
        location.mkdir()
        git(location, "init", "-b", "main")
        git(location, "config", "user.name", "Dependency")
        git(location, "config", "user.email", "dependency@example.test")
        (location / "file").write_text("new independent object\n")
        git(location, "add", ".")
        git(location, "commit", "-m", "new independent object")
    inner_head = git(inner, "rev-parse", "HEAD").stdout.strip()
    git(module, "config", "-f", ".gitmodules", "submodule.inner.path", "inner")
    git(module, "config", "-f", ".gitmodules", "submodule.inner.url", "../inner")
    git(module, "update-index", "--add", "--cacheinfo", f"160000,{inner_head},inner")
    git(module, "add", ".gitmodules")
    git(module, "commit", "-m", "nested dependency without local initialization")
    module_head = git(module, "rev-parse", "HEAD").stdout.strip()
    git(canonical, "config", "-f", ".gitmodules", "submodule.new.path", "new")
    git(canonical, "config", "-f", ".gitmodules", "submodule.new.url", "../new-module")
    git(canonical, "update-index", "--add", "--cacheinfo", f"160000,{module_head},new")
    git(canonical, "add", ".gitmodules")
    git(canonical, "commit", "-m", "remote product adds dependency")
    target = git(canonical, "rev-parse", "HEAD").stdout.strip()
    git(repo, "fetch", "--no-recurse-submodules", "origin", target)
    path = tmp_path / "cycle"
    git(repo, "worktree", "add", "--detach", str(path), before)
    git(path, "submodule", "update", "--init", "--recursive")
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    operator_index = (repo / ".git/index").read_bytes()
    operator_modules = (repo / ".gitmodules").read_bytes()
    for commit in (module_head, inner_head):
        assert git(repo, "cat-file", "-e", f"{commit}^{{commit}}",
                   check=False).returncode
    calls = []
    if availability == "unavailable":
        module.rename(tmp_path / "offline-module")

    class ProcessLoss(Exception):
        pass

    def runner(directory, *args, **kwargs):
        calls.append((directory, args))
        policy = (("-c", "protocol.file.allow=never")
                  if availability == "denied" and "fetch" in args else ())
        result = git(directory, *policy, *args, **kwargs)
        if cut and "read-tree" in args and "-u" in args and (
            f"--work-tree={path / 'new/inner'}" in args
        ):
            raise ProcessLoss()
        return result

    if availability != "available":
        cycle_index = (admin / "index").read_bytes()
        with pytest.raises(ApplicationHold,
                           match="unavailable from immutable origin.*policy"):
            NativeApplication(path, admin, before, target, runner=runner,
                              retention=repo, product=repo)
        assert (admin / "index").read_bytes() == cycle_index
        assert not (path / "new").exists()
        assert not (admin / "modules/new").exists()
        assert git(path, "rev-parse", "HEAD").stdout.strip() == before
        assert (repo / ".git/index").read_bytes() == operator_index
        assert (repo / ".gitmodules").read_bytes() == operator_modules
        return
    application = NativeApplication(path, admin, before, target, runner=runner,
                                    retention=repo, product=repo)
    admitted = application.identity()
    if cut:
        with pytest.raises(ProcessLoss):
            application.apply(admitted)
    else:
        application.apply(admitted)
    application = NativeApplication(path, admin, before, target, runner=git,
                                    retention=repo, product=repo, admitted=admitted)
    application.apply(admitted)
    assert application.state() == "after"
    git(path, "update-ref", "HEAD", target, before)
    for relative, origin in (("new", module), ("new/inner", inner)):
        assert git(path / relative, "remote", "get-url", "origin").stdout.strip() == (
            str(origin)
        )
    (inner / "file").write_text("subsequent nested object\n")
    git(inner, "commit", "-am", "subsequent nested object")
    next_inner = git(inner, "rev-parse", "HEAD").stdout.strip()
    git(module, "update-index", "--cacheinfo", f"160000,{next_inner},inner")
    git(module, "commit", "-m", "subsequent dependency")
    next_module = git(module, "rev-parse", "HEAD").stdout.strip()
    git(canonical, "update-index", "--cacheinfo", f"160000,{next_module},new")
    git(canonical, "commit", "-m", "subsequent remote product")
    next_target = git(canonical, "rev-parse", "HEAD").stdout.strip()
    git(repo, "fetch", "--no-recurse-submodules", "origin", next_target)
    assert git(repo, "cat-file", "-e", f"{next_inner}^{{commit}}",
               check=False).returncode
    later = NativeApplication(path, admin, target, next_target, runner=git,
                              retention=repo, product=repo)
    later.apply(later.identity())
    assert later.state() == "after"
    assert (path / "new/inner/file").read_text() == "subsequent nested object\n"
    for commit in (module_head, inner_head, next_module, next_inner):
        assert git(repo, "rev-parse",
                   f"refs/devlegate/dependencies/{commit}").stdout.strip() == commit
    assert not (repo / "new").exists()
    assert (repo / ".git/index").read_bytes() == operator_index
    assert (repo / ".gitmodules").read_bytes() == operator_modules
    assert git(repo, "rev-parse", "HEAD").stdout.strip() == before
    fetches = [args for _directory, args in calls if "fetch" in args]
    assert fetches
    assert all("--no-recurse-submodules" in args and len(args[-1]) == 40
               for args in fetches)


@pytest.mark.parametrize("effect", ["change", "add", "remove", "rename"])
@pytest.mark.parametrize("unknown", [None, "raw", "index"])
def test_attribute_conversion_composes_with_dependency_cuts(
    dependency, tmp_path, effect, unknown,
):
    repo, before, _after, _old, new, git = dependency
    git(repo, "update-ref", "HEAD", before)
    (repo / ".gitattributes").write_text("*.txt -text\n")
    (repo / "expanded.txt").write_bytes(b"expanded unchanged blob\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "source attributes")
    before = git(repo, "rev-parse", "HEAD").stdout.strip()
    if effect == "change":
        git(repo, "update-index", "--cacheinfo", f"160000,{new},dep")
    elif effect == "add":
        git(repo, "config", "-f", ".gitmodules", "submodule.added.path", "added")
        git(repo, "config", "-f", ".gitmodules", "submodule.added.url",
            str(tmp_path / "sub"))
        git(repo, "update-index", "--add", "--cacheinfo", f"160000,{new},added")
    elif effect == "remove":
        git(repo, "rm", "-f", "dep")
    else:
        git(repo, "mv", "dep", "renamed")
    (repo / ".gitattributes").write_text("*.txt text eol=crlf\n")
    git(repo, "add", ".gitattributes", ".gitmodules")
    git(repo, "commit", "-m", "dependency and expanded conversion")
    after = git(repo, "rev-parse", "HEAD").stdout.strip()
    path = tmp_path / "cycle"
    git(repo, "worktree", "add", "--detach", str(path), before)
    git(path, "submodule", "update", "--init", "--recursive")
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    (path / "environment").mkdir()
    precious = path / "environment/config"
    precious.write_bytes(b"ignored independent bytes\x00\xff")
    (repo / ".git/info").mkdir(exist_ok=True)
    (repo / ".git/info/exclude").write_text("environment/\n")
    assert git(path, "check-ignore", "environment/config").returncode == 0
    outer_unpacks = 0

    class ProcessLoss(Exception):
        pass

    def interrupt(directory, *args, **kwargs):
        nonlocal outer_unpacks
        result = run_git(directory, *args, **kwargs)
        if directory == path and "read-tree" in args and "-u" in args:
            outer_unpacks += 1
            raise ProcessLoss()
        return result

    application = NativeApplication(path, admin, before, after, runner=interrupt,
                                    retention=repo)
    admitted = application.identity()
    assert application.expanded == {"expanded.txt"}
    with pytest.raises(ProcessLoss):
        application.apply(admitted)
    assert (path / "expanded.txt").read_bytes() == b"expanded unchanged blob\n"
    if unknown == "raw":
        (path / "expanded.txt").write_bytes(b"operator third raw bytes\n")
    elif unknown == "index":
        (path / "expanded.txt").write_bytes(b"operator third indexed bytes\n")
        git(path, "add", "expanded.txt")
    actual_index = (admin / "index").read_bytes()
    actual_raw = (path / "expanded.txt").read_bytes()
    resumed = NativeApplication(path, admin, before, after, runner=interrupt,
                                retention=repo, admitted=admitted)
    if unknown:
        with pytest.raises(ApplicationHold, match="raw/index|partial"):
            resumed.apply(admitted)
        assert (admin / "index").read_bytes() == actual_index
        assert (path / "expanded.txt").read_bytes() == actual_raw
    else:
        assert resumed.state() == "dependency"
        resumed.apply(admitted)
        assert resumed.state() == "after"
        assert (path / "expanded.txt").read_bytes() == b"expanded unchanged blob\r\n"
        expected = {"change": "dep", "add": "added", "rename": "renamed"}.get(effect)
        if expected:
            assert (path / expected / "file").read_text() in {"H\n", "C\n"}
    assert outer_unpacks == 1
    assert precious.read_bytes() == b"ignored independent bytes\x00\xff"
