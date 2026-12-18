# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real native dependency effect boundaries."""

from pathlib import Path

import pytest

from devlegate.git import run_git
from devlegate.workspace_application import ApplicationHold, NativeApplication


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
