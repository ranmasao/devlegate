# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real index/raw-file proof boundary for conditional native application."""

import os
from pathlib import Path

import pytest

from devlegate.git import run_git
from devlegate.workspace_application import ApplicationHold, NativeApplication


@pytest.fixture
def application(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(repo, "init", "-b", "main")
    run_git(repo, "config", "user.name", "Application Test")
    run_git(repo, "config", "user.email", "application@example.test")
    (repo / ".gitignore").write_text("environment/\noccupied\n")
    (repo / ".gitattributes").write_text("crlf text eol=crlf\n")
    for name in ("changed", "deleted", "mode", "survivor", "crlf"):
        (repo / name).write_bytes(b"old\n")
    (repo / "locked").mkdir()
    (repo / "locked/entry").write_text("old\n")
    (repo / "symlink").symlink_to("survivor")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "H")
    before = run_git(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / "changed").write_bytes(b"new\x00\xff\n")
    (repo / "crlf").write_bytes(b"new\n")
    (repo / "added").write_text("new\n")
    (repo / "locked/entry").write_text("new\n")
    (repo / "deleted").unlink()
    (repo / "mode").chmod(0o755)
    (repo / "symlink").unlink()
    (repo / "symlink").symlink_to("added")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "C")
    after = run_git(repo, "rev-parse", "HEAD").stdout.strip()
    path = tmp_path / "cycle"
    run_git(repo, "worktree", "add", "-b", "cycle", str(path), before)
    admin = Path(run_git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    return repo, path, admin, before, after


def plan(application, runner=run_git):
    _repo, path, admin, before, after = application
    return NativeApplication(path, admin, before, after, runner=runner)


def test_native_materialization_preserves_registration_and_unaffected_raw(application):
    repo, path, admin, before, after = application
    survivor = path / "survivor"
    survivor.write_bytes(b"operator raw bytes\r\n")
    run_git(path, "update-index", "--assume-unchanged", "survivor")
    environment = path / "environment"
    environment.mkdir()
    (environment / "config").write_bytes(b"ignored independent config\x00\xff")
    identities = [p.stat().st_ino for p in (path, admin, survivor, environment)]
    product_index = (repo / ".git/index").read_bytes()
    calls = []

    def runner(directory, *args, **kwargs):
        calls.append(args)
        return run_git(directory, *args, **kwargs)

    native = plan(application, runner)
    admitted = native.identity()
    assert native.state() == "before"
    native.apply(admitted)
    assert native.state() == "after"
    assert run_git(path, "rev-parse", "HEAD").stdout.strip() == before
    assert (path / "changed").read_bytes() == b"new\x00\xff\n"
    assert (path / "crlf").read_bytes() == b"new\r\n"
    assert not (path / "deleted").exists()
    assert os.readlink(path / "symlink") == "added"
    assert survivor.read_bytes() == b"operator raw bytes\r\n"
    assert (environment / "config").read_bytes() == (
        b"ignored independent config\x00\xff"
    )
    assert identities == [p.stat().st_ino for p in (path, admin, survivor, environment)]
    assert run_git(path, "ls-files", "-v", "survivor").stdout == "h survivor\n"
    assert (repo / ".git/index").read_bytes() == product_index
    assert run_git(repo, "rev-parse", "HEAD").stdout.strip() == after
    reads = sum("read-tree" in args for args in calls)
    plan(application, runner).apply(admitted)
    assert sum("read-tree" in args for args in calls) == reads == 1
    assert not any("worktree" in args or "reset" in args or "checkout" in args
                   for args in calls)


@pytest.mark.parametrize("collision", [
    "untracked", "ignored", "hidden", "raw", "partial",
])
def test_unknown_material_is_held_without_effect(application, collision):
    _repo, path, admin, _before, _after = application
    if collision == "untracked":
        (path / "added").write_text("untracked precious data\n")
    elif collision == "ignored":
        # A local ignore rule must not turn a collision into write permission.
        run_git(path, "config", "core.excludesFile", str(admin / "local-ignore"))
        (admin / "local-ignore").write_text("added\n")
        (path / "added").write_text("ignored precious data\n")
    elif collision == "hidden":
        run_git(path, "update-index", "--assume-unchanged", "changed")
    elif collision == "raw":
        # Normalized equality under eol=crlf is not native raw preimage equality.
        (path / "crlf").write_bytes(b"old\n")
    else:
        # A real interrupted unpack can change files without committing index.lock.
        (path / "changed").write_bytes(b"new\x00\xff\n")
    index = (admin / "index").read_bytes()
    surviving = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()
                 and not p.is_symlink()}
    native = plan(application)
    with pytest.raises(ApplicationHold, match="raw/index|hidden"):
        native.apply(native.identity())
    assert (admin / "index").read_bytes() == index
    assert surviving == {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()
                         and not p.is_symlink()}


@pytest.mark.parametrize("same_commit", [False, True])
def test_no_tree_effect_does_not_rewrite_index_or_files(application, same_commit):
    _repo, path, admin, before, _after = application
    after = before if same_commit else run_git(
        path, "commit-tree", f"{before}^{{tree}}", "-p", before,
        input_text="identity-only result\n",
    ).stdout.strip()
    native = NativeApplication(path, admin, before, after, runner=run_git)
    index = (admin / "index").read_bytes()
    inode = (path / "changed").stat().st_ino
    native.apply(native.identity())
    assert (admin / "index").read_bytes() == index
    assert (path / "changed").stat().st_ino == inode


def test_real_native_io_failure_keeps_partial_files_and_old_index(application):
    _repo, path, admin, _before, _after = application
    native = plan(application)
    admitted = native.identity()
    index = (admin / "index").read_bytes()
    (path / "environment").mkdir()
    (path / "environment/config").write_bytes(b"surviving ignored config\x00")
    (path / "locked").chmod(0o555)
    try:
        with pytest.raises(ApplicationHold, match="native H-to-C application refused"):
            native.apply(admitted)
        # This is Git's real failed unpack, not a hand-manufactured clean HEAD.
        assert (path / "changed").read_bytes() == b"new\x00\xff\n"
        assert (path / "locked/entry").read_bytes() == b"old\n"
        assert (admin / "index").read_bytes() == index
        assert (path / "environment/config").read_bytes() == (
            b"surviving ignored config\x00"
        )
        surviving = (path / "changed").read_bytes()
        with pytest.raises(ApplicationHold, match="partial native effect"):
            plan(application).apply(admitted)
        assert (path / "changed").read_bytes() == surviving
        assert (admin / "index").read_bytes() == index
    finally:
        (path / "locked").chmod(0o755)


@pytest.mark.parametrize("transition", [
    "file-directory", "directory-file", "symlink-directory",
])
@pytest.mark.parametrize("collision", [False, True])
def test_native_hierarchy_scope(application, transition, collision):
    repo, path, admin, before, _after = application
    name = {"file-directory": "survivor", "directory-file": "locked",
            "symlink-directory": "symlink"}[transition]
    product = repo / name
    if transition == "directory-file":
        (product / "entry").unlink()
        product.rmdir()
        product.write_text("replacement file\n")
    else:
        product.unlink()
        product.mkdir()
        (product / "entry").write_text("replacement child\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "hierarchy transition")
    after = run_git(repo, "rev-parse", "HEAD").stdout.strip()
    native = NativeApplication(path, admin, before, after, runner=run_git)
    if collision:
        if transition == "directory-file":
            (path / name / "operator").write_bytes(b"ignored occupied hierarchy")
            (admin / "local-ignore").write_text("operator\n")
            run_git(path, "config", "core.excludesFile", str(admin / "local-ignore"))
        else:
            (path / name).unlink()
            (path / name).symlink_to(repo)
        index = (admin / "index").read_bytes()
        with pytest.raises(ApplicationHold, match="raw/index"):
            native.apply(native.identity())
        assert (admin / "index").read_bytes() == index
    else:
        native.apply(native.identity())
        assert native.state() == "after"
        if transition == "directory-file":
            assert (path / name).read_text() == "replacement file\n"
        else:
            assert (path / name / "entry").read_text() == "replacement child\n"


def test_filter_gate_precedes_native_conversion(application):
    _repo, path, admin, _before, _after = application
    attributes = admin / "local-attributes"
    attributes.write_text("changed filter=operator\n")
    marker = admin / "filter-ran"
    run_git(path, "config", "core.attributesFile", str(attributes))
    run_git(path, "config", "filter.operator.smudge", f"touch {marker}")
    native = plan(application)
    index = (admin / "index").read_bytes()
    with pytest.raises(ApplicationHold, match="external filter.*changed"):
        native.apply(native.identity())
    assert not marker.exists()
    assert (admin / "index").read_bytes() == index


def test_replay_binds_materialization_policy_only(application):
    _repo, path, _admin, _before, _after = application
    native = plan(application)
    admitted = native.identity()
    run_git(path, "config", "color.ui", "always")
    run_git(path, "config", "user.name", "Unrelated identity change")
    native.apply(admitted)
    assert native.state() == "after"
    run_git(path, "config", "core.autocrlf", "true")
    with pytest.raises(ApplicationHold, match="materialization policy"):
        plan(application).apply(admitted)


def test_git_executable_bit_is_owner_execute(application):
    _repo, path, _admin, _before, _after = application
    # Group execute alone is not Git's tracked executable mode.
    (path / "mode").chmod(0o654)
    native = plan(application)
    native.apply(native.identity())
    assert native.state() == "after"


def test_native_symlink_materialization_with_core_symlinks_false(application):
    repo, original, _admin, before, after = application
    run_git(repo, "config", "core.symlinks", "false")
    path = original.with_name("cycle-no-symlinks")
    run_git(repo, "worktree", "add", "-b", "cycle-no-symlinks", str(path), before)
    admin = Path(run_git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    native = NativeApplication(path, admin, before, after, runner=run_git)
    native.apply(native.identity())
    assert not (path / "symlink").is_symlink()
    assert (path / "symlink").read_bytes() == b"added"
    assert native.state() == "after"


def test_sparse_pattern_effect_is_not_authorized_by_tree_diff(application):
    _repo, path, admin, _before, _after = application
    run_git(path, "config", "core.sparseCheckout", "true")
    (admin / "info").mkdir(exist_ok=True)
    (admin / "info/sparse-checkout").write_text("/survivor\n")
    index = (admin / "index").read_bytes()
    native = plan(application)
    with pytest.raises(ApplicationHold, match="outside H-to-C paths"):
        native.apply(native.identity())
    assert (admin / "index").read_bytes() == index
    assert (path / "survivor").read_bytes() == b"old\n"
