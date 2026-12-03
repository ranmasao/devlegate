# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Shared read-only Git primitives for inspection and independent mutation proofs."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path

from devlegate.abandonment_evidence import EvidenceError
from devlegate.change_explorer import observation_timeout
from devlegate.execution_workspace import (
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
)
from devlegate.resource_binding import _safe_path


def canonical_digest(identity: dict) -> str:
    """Canonical private admission identity; never a public observation token."""
    return hashlib.sha256(json.dumps(
        identity, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")).hexdigest()


def observe_git(
    repo: Path, *args: str, check: bool = True,
    input_text: str | None = None, binary: bool = False, **kwargs,
):
    """No index refresh, lazy fetch, hooks, fsmonitor, or ambient Git injection."""
    _safe_path(repo)
    environment = {
        key: value for key, value in os.environ.items()
        if not key.startswith("GIT_") or key in {
            "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM",
        }
    }
    environment.update({
        "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1",
        "GIT_TERMINAL_PROMPT": "0",
    })
    payload = input_text
    if binary and input_text is not None:
        payload = input_text.encode("ascii")
    return subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "--no-pager",
         "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
         "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args],
        input=payload, text=not binary, capture_output=True, check=check,
        env=environment, timeout=observation_timeout(),
        **kwargs,
    )


def _tree(repo: Path, revision: str, *paths: str, runner=None) -> dict[str, str]:
    runner = runner or observe_git
    result = runner(repo, "ls-tree", "-r", "-z", revision, "--", *paths)
    tree = {}
    for entry in result.stdout.split("\0"):
        if not entry:
            continue
        metadata, path = entry.split("\t", 1)
        mode, kind, oid = metadata.split()
        if mode != "100644" or kind != "blob":
            raise EvidenceError(f"non-regular canonical evidence: {path}")
        tree[path] = oid
    return tree


def _blob(repo: Path, oid: str, *, runner=None) -> str:
    runner = runner or observe_git
    return runner(repo, "cat-file", "blob", oid).stdout


def _history(repo: Path, head: str, path: str, oid: str, *, runner=None) -> str:
    runner = runner or observe_git
    changes = runner(
        repo, "log", "--format=%H", "--full-history", head, "--", path,
    ).stdout.splitlines()
    if (len(changes) != 1
            or _tree(repo, changes[0], path, runner=runner).get(path) != oid):
        raise EvidenceError(
            f"immutable artifact changed or has ambiguous history: {path}"
        )
    return changes[0]


def _working_evidence_blockers(control: Path, tree: dict[str, str]) -> list[str]:
    """Missing/unsafe working copies cannot hide immutable committed evidence."""
    blockers = []
    for relative, oid in tree.items():
        candidate = control / relative
        try:
            _safe_path(candidate)
            if not stat.S_ISREG(candidate.stat().st_mode):
                raise EvidenceError("not a regular working evidence file")
            if candidate.read_bytes() != _blob(control, oid).encode("utf-8"):
                blockers.append(f"working evidence differs: {relative}")
        except (ValueError, RuntimeError, OSError, ExecutionWorkspaceError) as error:
            blockers.append(f"working evidence unavailable: {relative}: {error}")
    return blockers


def _control_identity(
    owner, control: Path, head: str, *, committed_only=False, runner=observe_git,
) -> dict:
    """A matching HEAD alone cannot identify the configured control checkout."""
    manager = ExecutionWorkspaceManager(
        owner.repo, owner.execution_worktree_root, "inspection", runner=runner,
    )
    registration = manager._registrations().get(control.resolve())
    common = runner(
        owner.repo, "rev-parse", "--path-format=absolute", "--git-common-dir",
    ).stdout.strip()
    observed_common = runner(
        control, "rev-parse", "--path-format=absolute", "--git-common-dir",
    ).stdout.strip()
    top = runner(control, "rev-parse", "--show-toplevel").stdout.strip()
    branch = runner(control, "symbolic-ref", "--quiet", "HEAD").stdout.strip()
    if (
        registration is None or registration.get("path") != str(control)
        or registration.get("head") != head
        or registration.get("branch") != owner.control_branch
        or "locked" in registration or "prunable" in registration
        or common != observed_common or top != str(control)
        or branch != f"refs/heads/{owner.control_branch}"
    ):
        raise EvidenceError("control checkout has foreign or conflicting registration")
    admin = Path(runner(control, "rev-parse", "--absolute-git-dir").stdout.strip())
    _safe_path(admin)
    for root in () if committed_only else (admin, Path(common)):
        _safe_path(root)
        if any(root.glob("*.lock")) or any((root / name).exists() for name in (
            "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
            "rebase-apply", "sequencer", "BISECT_LOG",
        )):
            raise EvidenceError("control Git administrative state conflicts")
    return {"path": str(control), "registration": registration, "common": common,
            "admin": str(admin)}
