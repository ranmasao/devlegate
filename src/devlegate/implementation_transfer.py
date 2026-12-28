# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Owner-held preparation of a private candidate from an admitted A/B/H."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from subprocess import CompletedProcess

from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.git import (
    GitAncestryError,
    GitObservationError,
    GitRunner,
    commit_parents,
    common_dir,
    is_ancestor,
    resolve_commit,
    worktree_paths,
)
from devlegate.resource_binding import (
    _identity,
    _safe_path,
    _sync_directory,
)
from devlegate.transfer_scratch import ScratchDisposition, TransferScratch

_OID = re.compile(r"[0-9a-f]{40}")
_TOKEN = re.compile(r"[0-9a-f]{64}")
_GIT_OPTIONS = (
    "--no-replace-objects",
    "-c", "core.hooksPath=/dev/null",
    "-c", "core.fsmonitor=false",
    "-c", "core.autocrlf=false",
    "-c", "core.filemode=true",
    "-c", "core.fsync=all",
    "-c", "core.logAllRefUpdates=always",
    "-c", "init.defaultRefFormat=files",
    "-c", "protocol.allow=never",
    "-c", "maintenance.auto=false",
    "-c", "gc.auto=0",
    "-c", "submodule.recurse=false",
    "-c", "rerere.enabled=false",
    "-c", "commit.gpgSign=false",
    "-c", "user.name=Devlegate Transfer",
    "-c", "user.email=transfer@devlegate.invalid",
)


@dataclass(frozen=True)
class TransferIdentity:
    owner: str
    ticket: str
    source_generation: str
    attempt: str
    original_base: str
    checkpoint: str
    target: str

    def __post_init__(self) -> None:
        if not (
            self.owner and self.ticket
            and _TOKEN.fullmatch(self.source_generation)
            and _TOKEN.fullmatch(self.attempt)
            and all(_OID.fullmatch(oid) for oid in (
                self.original_base, self.checkpoint, self.target,
            ))
        ):
            raise ValueError("transfer requires admitted identity and full object IDs")


class TransferEffect(StrEnum):
    CHANGED = "changed"
    SOURCE_EMPTY = "source-empty"
    ALREADY_ANCESTOR = "already-ancestor"
    TARGET_TREE_UNCHANGED = "target-tree-unchanged"


@dataclass(frozen=True)
class TransferReady:
    identity: TransferIdentity
    path: Path | None
    head: str
    tree: str
    effect: TransferEffect
    externally_resolved: bool


@dataclass(frozen=True)
class TransferConflict:
    identity: TransferIdentity
    path: Path
    unmerged: tuple[str, ...]


@dataclass(frozen=True)
class ResolutionAuthorization:
    conflict: TransferConflict
    tree: str
    justification: str
    source_digest: str | None = None


@dataclass(frozen=True)
class TransferUnavailable:
    identity: TransferIdentity
    reason: str


@dataclass(frozen=True)
class TransferInterrupted:
    identity: TransferIdentity
    reason: str


type TransferResult = (
    TransferReady | TransferConflict | TransferUnavailable | TransferInterrupted
)
type _Inputs = tuple[bool, str, TransferEffect | None]
type _Progress = tuple[TransferReady | TransferConflict, Path | None, set[str]]


class _Unsafe(ExecutionWorkspaceError):
    pass


class _Interrupted(_Unsafe):
    pass


class ResolutionEditError(ExecutionWorkspaceError):
    """A fresh source decision is needed; no staged tree was authorized."""


def source_resolution_digest(path: Path) -> str:
    """Bind operator consent to source bytes, modes and paths, not the Git index."""
    _safe_path(path)
    if not path.is_dir() or not (path / ".git").is_dir():
        raise _Unsafe("resolution path is not a candidate checkout")
    digest = hashlib.sha256()

    def visit(directory):
        _safe_path(directory)
        for entry in sorted(directory.iterdir()):
            if entry.name == ".git":
                if directory != path:
                    raise _Unsafe("nested Git administration in resolution source")
                continue
            before = entry.lstat()
            if stat.S_ISDIR(before.st_mode):
                visit(entry)
                continue
            name = os.fsencode(entry.relative_to(path))
            if stat.S_ISLNK(before.st_mode):
                content = hashlib.sha256(os.fsencode(entry.readlink()))
            elif stat.S_ISREG(before.st_mode):
                fd = os.open(entry, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    if os.fstat(stream.fileno()) != before:
                        raise _Interrupted("resolution source changed while reading")
                    content = hashlib.file_digest(stream, "sha256")
            else:
                raise _Unsafe("resolution source contains a special file")
            after = entry.lstat()
            # Reading can advance atime; only inode, metadata and content matter.
            if (before.st_ino, before.st_dev, before.st_mode, before.st_size,
                before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_ino, after.st_dev, after.st_mode, after.st_size,
                    after.st_mtime_ns, after.st_ctime_ns,
            ):
                raise _Interrupted("resolution source changed during observation")
            digest.update(name + b"\0" + str(before.st_mode).encode() + b"\0")
            digest.update(content.digest())

    visit(path)
    return digest.hexdigest()


class ImplementationTransfer:
    """Runs inside the existing owner region; the caller retains source evidence.

    Only paths named by durable outcomes are ever reopened. An unpublished
    scratch checkout is not a resolver workspace and cannot supply a result.
    """

    def __init__(
        self, repo: Path, workspace_root: Path, identity: TransferIdentity, *,
        require_owner: Callable[[], None],
        require_source: Callable[[TransferIdentity], None],
        read_fact: Callable[[str], dict | None],
        write_fact: Callable[[str, dict], None],
        read_scratch: Callable[[], TransferScratch | None],
        write_scratch: Callable[[TransferScratch], None],
        runner: GitRunner,
    ) -> None:
        self.source = repo.absolute()
        self.root = workspace_root.absolute() / "transfers"
        self.identity = identity
        self._require_owner = require_owner
        self._require_source = require_source
        self._read_fact = read_fact
        self._write_fact = write_fact
        self._read_scratch = read_scratch
        self._write_scratch = write_scratch
        self._runner = runner

    def prepare(self) -> TransferResult:
        return self._run(None)

    def reserved(self) -> bool:
        return self._read_scratch() is not None

    def observe(self) -> TransferResult:
        """Reobserve an existing outcome without creating another checkout."""
        return self._run(None, prepare=False)

    def checkpoint_resolution(
        self, authorization: ResolutionAuthorization,
    ) -> TransferResult:
        return self._run(authorization)

    def stage_resolution(
        self, conflict: TransferConflict, paths: tuple[str, ...],
    ) -> str:
        """Stage explicit editor paths for the owner to consider authorizing."""
        self._require_owner()
        self._check_conflict(conflict)
        if not paths or any(not p or Path(p).is_absolute() for p in paths):
            raise _Unsafe("resolution staging requires explicit relative paths")
        self._command(conflict.path, "--literal-pathspecs", "add", "-A", "--", *paths)
        return self._staged_tree(conflict.path)

    def resolution_tree(self, conflict: TransferConflict) -> str:
        self._require_owner()
        self._check_conflict(conflict)
        return self._staged_tree(conflict.path)

    def stage_source_resolution(self, conflict: TransferConflict) -> str:
        """Stage a source-only edit after deliberate owner admission."""
        self._require_owner()
        self._check_conflict(conflict)
        path = conflict.path
        if any(record.startswith("160000 ") for record in conflict.unmerged):
            raise ResolutionEditError(
                "source-only resolution cannot select a gitlink commit; "
                f"devlegate reset {conflict.identity.ticket} can discard this transfer "
                "only while the original generation is safe to retire"
            )
        self._status(path)  # Reject hidden index entries before staging.
        self._command(path, "add", "-A", "--", ".")
        tree = self._staged_tree(path)
        # The original conflict paths survive a crash after staging. Recognize
        # cherry-pick labels, not bare runs of punctuation (e.g. doctest >>>).
        oid = conflict.identity.checkpoint
        labels = "|".join(oid[:size] for size in range(4, len(oid) + 1))
        marker = rf"^(<{{7,}} HEAD|(>+ |\|+ parent of )({labels})( \(.*\))?)" "\r?$"
        names = sorted({record.partition("\t")[2] for record in conflict.unmerged})
        for name in names:
            markers = self._git(
                path, "--literal-pathspecs", "grep", "-I", "-l", "-E",
                marker, tree, "--", name,
            )
            if markers.returncode == 0:
                raise ResolutionEditError(f"unresolved conflict markers in {name}")
            if markers.returncode != 1:
                raise _Unsafe(f"cannot inspect conflict markers in {name}")
        return tree

    def _run(
        self, authorization: ResolutionAuthorization | None, *, prepare: bool = True,
    ) -> TransferResult:
        self._require_owner()
        try:
            if authorization is not None:
                conflict = authorization.conflict
                self._check_conflict(conflict)
                if (
                    not authorization.justification.strip()
                    or "\0" in authorization.justification
                    or self._staged_tree(conflict.path) != authorization.tree
                    or (authorization.source_digest is not None
                        and source_resolution_digest(conflict.path)
                        != authorization.source_digest)
                ):
                    raise _Unsafe("resolution authorization differs from staged tree")
                self._write_fact("resolution", {
                    "tree": authorization.tree,
                    "justification": authorization.justification,
                    "source_digest": authorization.source_digest,
                })
            return self._observe(prepare=prepare)[0]
        except _Interrupted as error:
            return TransferInterrupted(self.identity, str(error))
        except (ExecutionWorkspaceError, GitObservationError, GitAncestryError, OSError,
                UnicodeError) as error:
            return TransferUnavailable(self.identity, str(error))

    def _git(
        self, cwd: Path, *args: str, check: bool = False, **kwargs,
    ) -> CompletedProcess[str]:
        private = () if cwd == self.source else (
            f"--git-dir={cwd / '.git'}", f"--work-tree={cwd}",
        )
        return self._runner(cwd, *_GIT_OPTIONS, *private, *args, check=check, **kwargs)

    def _command(self, cwd: Path, *args: str, **kwargs) -> str:
        result = self._git(cwd, *args, **kwargs)
        if result.returncode:
            raise _Unsafe(f"transfer Git {args[0]} failed: {result.stderr.strip()}")
        return result.stdout

    def _tree(self, path: Path, commit: str) -> str:
        return self._command(
            path, "rev-parse", "--verify", f"{commit}^{{tree}}",
        ).strip()

    def _inputs(self) -> _Inputs:
        identity = self.identity
        a, h, b = identity.original_base, identity.checkpoint, identity.target
        if a == b:
            raise _Unsafe("unchanged base requires logical continuation, not transfer")
        for oid in {a, h, b}:
            if resolve_commit(self.source, oid, runner=self._git) != oid:
                raise _Unsafe("exact admitted input object is unavailable")
        if a != h and commit_parents(self.source, h, runner=self._git) != (a,):
            raise _Unsafe("source is not the exact admitted single-parent aggregate")
        if self._tree(self.source, a) == self._tree(self.source, h):
            return False, b, TransferEffect.SOURCE_EMPTY
        if is_ancestor(self.source, h, b, runner=self._git):
            return False, b, TransferEffect.ALREADY_ANCESTOR
        return True, b, None

    def _observe(self, *, prepare: bool, verify_source: bool = True) -> _Progress:
        scratch = self._read_scratch()
        if scratch is not None and scratch.attempt != self.identity.attempt:
            raise _Unsafe("scratch reservation targets a different attempt")
        if scratch is not None and scratch.disposition != ScratchDisposition.OPEN:
            raise _Unsafe("candidate has been released")
        if scratch is None and not prepare:
            raise _Unsafe("transfer reservation is unavailable")
        if verify_source:
            self._require_source(self.identity)
        common = common_dir(self.source, runner=self._git)
        if scratch is None and any(self.root.is_relative_to(p) for p in (
            *worktree_paths(self.source, runner=self._git), common,
        )):
            raise _Unsafe("transfer storage overlaps a canonical repository path")
        objects = common / "objects"
        aggregate, start, effect = self._inputs()
        if scratch is None:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            _sync_directory(self.root.parent)
            storage = None
            if aggregate:
                directory = Path(tempfile.mkdtemp(
                    dir=self.root, prefix=f"{self.identity.attempt}-",
                ))
                self._create_pool(directory, objects)
                _sync_directory(self.root)
                storage = directory.name
            scratch = TransferScratch(self.identity.attempt, storage)
            self._write_scratch(scratch)
        if not aggregate:
            if scratch.storage is not None or effect is None:
                raise _Unsafe("no-transfer intent differs from admitted inputs")
            tree = self._tree(self.source, start)
            ready = TransferReady(self.identity, None, start, tree, effect, False)
            return ready, None, set()
        directory = self._directory(scratch)
        return self._advance(directory, aggregate, start, objects, prepare=prepare)

    def _directory(self, scratch: TransferScratch, *, released: bool = False) -> Path:
        name = scratch.storage
        if scratch.attempt != self.identity.attempt or name is None:
            raise _Unsafe("invalid transfer storage name")
        directory = self.root / (f"{name}.released" if released else name)
        _safe_path(directory)
        if not directory.is_dir():
            raise _Unsafe("transfer storage is unavailable")
        if not released:
            _safe_path(directory / "objects")
            if not (directory / "objects").is_dir():
                raise _Unsafe("transfer object pool is unavailable")
        return directory

    def _create_pool(self, directory: Path, objects: Path) -> None:
        if b"\n" in os.fsencode(objects):
            raise _Unsafe("cannot bind candidate object alternate")
        pool = directory / "objects"
        alternate = pool / "info/alternates"
        alternate.parent.mkdir(parents=True, mode=0o700)
        (pool / "pack").mkdir(mode=0o700)
        with alternate.open("xb") as stream:
            stream.write(os.fsencode(objects) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        _sync_directory(alternate.parent)
        _sync_directory(pool)
        _sync_directory(directory)

    def _registration(self, path: Path, objects: Path) -> dict:
        admin = path / ".git"
        config = admin / "config"
        pool = path.parent / "objects"
        alternate = pool / "info/alternates"
        for entry in (config, alternate):
            _safe_path(entry)
            if not entry.is_file():
                raise _Unsafe(f"candidate Git evidence missing: {entry.name}")
        if (
            (admin / "objects").readlink() != Path("../../objects")
            or alternate.read_bytes() != os.fsencode(objects) + b"\n"
        ):
            raise _Unsafe("candidate object alternate has changed")
        for name in (
            "commondir", "info/grafts", "shallow", "index.lock", "HEAD.lock",
            "sequencer", "rebase-merge", "rebase-apply", "MERGE_HEAD", "REVERT_HEAD",
        ):
            entry = admin / name
            _safe_path(entry)
            if entry.exists():
                raise _Unsafe(f"unexpected candidate Git state: {name}")
        for name in ("HEAD", "index", "logs/HEAD", "refs", "packed-refs",
                     "CHERRY_PICK_HEAD"):
            _safe_path(admin / name)
        return {"config": hashlib.sha256(config.read_bytes()).hexdigest()}

    def _prove_checkout(self, path: Path, objects: Path, registration: object) -> None:
        if registration != self._registration(path, objects):
            raise _Unsafe("candidate repository identity has changed")
        if self._command(path, "for-each-ref", "--format=%(refname)"):
            raise _Unsafe("unexpected candidate refs")
        if self._git(path, "symbolic-ref", "-q", "HEAD").returncode != 1:
            raise _Unsafe("candidate HEAD is not detached")

    def _marker(self, path: Path) -> str | None:
        marker = path / ".git/CHERRY_PICK_HEAD"
        return marker.read_text(encoding="ascii").strip() if marker.is_file() else None

    def _status(self, path: Path) -> str:
        flags = self._command(path, "ls-files", "-v", "-z").split("\0")
        if any(flag[:1].islower() or flag.startswith("S ") for flag in flags):
            raise _Unsafe("candidate index hides working tree changes")
        return self._command(
            path, "status", "--porcelain=v1", "--no-renames", "-z",
            "--untracked-files=all", "--ignored", "--ignore-submodules=none",
        )

    def _require_clean(self, path: Path) -> None:
        if self._marker(path) is not None or self._status(path):
            raise _Unsafe("candidate no longer matches its clean checkpoint")

    def _materialize(
        self, directory: Path, objects: Path, start: str,
    ) -> dict:
        # No fixed scratch path or Git effect is adopted on replay. Only the
        # outcome publication below makes a checkout eligible for later use.
        path = Path(tempfile.mkdtemp(dir=directory, prefix="candidate-"))
        _sync_directory(directory)
        witness = _identity(path)
        self._command(path, "init", "--template=", "--object-format=sha1")
        if _identity(path) != witness:
            raise _Unsafe("candidate reservation has changed")
        local_objects = path / ".git/objects"
        _safe_path(local_objects)
        for entry in (local_objects / "info", local_objects / "pack", local_objects):
            entry.rmdir()
        local_objects.symlink_to("../../objects", target_is_directory=True)
        _sync_directory(local_objects.parent)
        registration = self._registration(path, objects)
        self._command(path, "checkout", "--detach", start, "--")
        self._prove_checkout(path, objects, registration)
        self._require_clean(path)
        if resolve_commit(path, "HEAD", runner=self._git) != start:
            raise _Interrupted("candidate materialization is not attributable")
        # H has exactly parent A: the native pick therefore uses precisely A,
        # including when B has a different natural merge base with H.
        pick = self._git(
            path, "-c", "core.abbrev=40", "cherry-pick", "--no-commit",
            self.identity.checkpoint,
        )
        self._prove_checkout(path, objects, registration)
        if resolve_commit(path, "HEAD", runner=self._git) != start:
            raise _Interrupted("aggregate application is not attributable")
        unmerged = self._command(path, "ls-files", "--unmerged", "-z").split("\0")[:-1]
        marker = self._marker(path)
        if marker not in {None, self.identity.checkpoint}:
            raise _Interrupted("aggregate application has a foreign conflict marker")
        if pick.returncode not in (0, 1) or bool(pick.returncode) != bool(unmerged):
            raise _Interrupted(f"unproved aggregate application: {pick.stderr.strip()}")
        tree = None if unmerged else self._staged_tree(path)
        head = start
        if tree is not None and tree != self._tree(self.source, start):
            head = self._commit_object(
                path, tree, "Native exact aggregate reconciliation.", write=True,
            )
            self._command(path, "update-ref", "--no-deref", "HEAD", head, start)
            if resolve_commit(path, "HEAD", runner=self._git) != head:
                raise _Interrupted("aggregate result HEAD is not attributable")
            self._require_clean(path)
        return {"path": path.name, "registration": registration, "start": start,
                "head": head, "base": self.identity.original_base,
                "tree": tree, "marker": marker, "unmerged": unmerged}

    def _advance(
        self, directory: Path, aggregate: bool, start: str,
        objects: Path, *, prepare: bool,
    ) -> _Progress:
        result = self._read_fact("outcome")
        if result is None:
            if not prepare:
                raise _Unsafe("candidate has no matching outcome evidence")
            result = self._materialize(directory, objects, start)
            self._write_fact("outcome", result)
        name = result.get("path")
        if (not aggregate or not isinstance(name, str)
                or not re.fullmatch(r"candidate-[a-z0-9_]+", name)
                or not isinstance(result.get("head"), str)
                or not _OID.fullmatch(result["head"])
                or result.get("start") != start
                or result.get("base") != self.identity.original_base):
            raise _Unsafe("invalid aggregate outcome evidence")
        path = directory / name
        expected = {"objects", name}
        self._prove_checkout(path, objects, result.get("registration"))
        observed_head = resolve_commit(path, "HEAD", runner=self._git)
        if self._marker(path) != result.get("marker"):
            raise _Unsafe("candidate no longer matches the recorded conflict")
        unmerged = result.get("unmerged")
        if not isinstance(unmerged, list) or any(
            not isinstance(entry, str) or not re.fullmatch(
                r"[0-7]{6} [0-9a-f]{40} [123]\t.+", entry, re.DOTALL,
            ) for entry in unmerged
        ):
            raise _Unsafe("invalid original conflict paths")
        conflict = TransferConflict(
            self.identity, path, tuple(unmerged),
        )
        target_tree = self._tree(self.source, start)
        if not unmerged:
            head, tree = result["head"], result.get("tree")
            if observed_head != head or self._tree(path, head) != tree:
                raise _Unsafe("candidate no longer matches its recorded HEAD/tree")
            self._require_clean(path)
            effect = (TransferEffect.TARGET_TREE_UNCHANGED if tree == target_tree
                      else TransferEffect.CHANGED)
            return TransferReady(
                self.identity, path, head, tree, effect, False,
            ), directory, expected
        plan = self._read_fact("resolution")
        if plan is None:
            if observed_head != start or result["head"] != start:
                raise _Unsafe("candidate no longer matches its recorded HEAD")
            return conflict, directory, expected
        tree = plan.get("tree")
        head = self._resolution_commit(
            conflict, plan,
            write=prepare and observed_head == start and tree != target_tree,
            settled=observed_head != start,
        )
        effect = (TransferEffect.TARGET_TREE_UNCHANGED if tree == target_tree
                  else TransferEffect.CHANGED)
        if tree == target_tree:
            head = start
        elif resolve_commit(path, head, runner=self._git) != head:
            raise _Unsafe("aggregate result object has not been settled")
        if observed_head not in {start, head}:
            raise _Unsafe("candidate no longer matches its authorized HEAD")
        if observed_head != head:
            if not prepare:
                raise _Unsafe("authorized result HEAD has not been settled")
            self._command(path, "update-ref", "--no-deref", "HEAD", head, start)
            self._require_authorized_tree(path, tree)
        return TransferReady(
            self.identity, path, head, tree, effect, bool(unmerged),
        ), directory, expected

    def _check_conflict(self, conflict: TransferConflict) -> None:
        current, _, _ = self._observe(prepare=False)
        if current != conflict:
            raise _Unsafe("resolution authorization is stale or for another attempt")

    def _staged_tree(self, path: Path) -> str:
        if self._command(path, "ls-files", "--unmerged", "-z"):
            raise _Unsafe("candidate index still has unresolved entries")
        if any(record[1:2] != " " or record[:1] in {"?", "!"}
               for record in self._status(path).split("\0") if record):
            raise _Unsafe("candidate contains unstaged, untracked or ignored edits")
        return self._command(path, "write-tree").strip()

    def _resolution_commit(
        self, conflict: TransferConflict, plan: dict, *, write: bool,
        settled: bool = False,
    ) -> str:
        tree, justification = plan.get("tree"), plan.get("justification")
        if (not isinstance(tree, str) or not _OID.fullmatch(tree)
                or not isinstance(justification, str) or not justification.strip()):
            raise _Unsafe("invalid resolution authorization evidence")
        if settled:
            if self._status(conflict.path) or self._tree(conflict.path, "HEAD") != tree:
                raise _Interrupted("authorized resolution changed; candidate retained")
        else:
            self._require_authorized_tree(conflict.path, tree)
        source = plan.get("source_digest")
        if source is not None and source_resolution_digest(conflict.path) != source:
            raise _Interrupted("authorized source changed; candidate retained")
        head = self._commit_object(conflict.path, tree, justification, write=write)
        if write:
            self._require_authorized_tree(conflict.path, tree)
        return head

    def _commit_object(self, path, tree, justification, *, write):
        content = (
            f"tree {tree}\nparent {self.identity.target}\n"
            "author Devlegate Transfer <transfer@devlegate.invalid> 0 +0000\n"
            "committer Devlegate Transfer <transfer@devlegate.invalid> 0 +0000\n\n"
            f"Reconcile aggregate {self.identity.checkpoint}\n\n"
            f"{justification}\n\nTransfer-Attempt: {self.identity.attempt}\n"
        )
        # Object formation is deterministic. The owner then roots the exact result
        # by an expected-old HEAD update, without another checkout or source edit.
        return self._command(
            path, "hash-object", *(("-w",) if write else ()),
            "-t", "commit", "--stdin", input_text=content,
        ).strip()

    def _require_authorized_tree(self, path: Path, tree: str) -> None:
        try:
            current = self._staged_tree(path)
        except _Unsafe as error:
            raise _Interrupted(f"authorized resolution changed: {error}") from error
        if current != tree:
            raise _Interrupted("authorized resolution tree changed; candidate retained")

    def release(
        self, ready: TransferReady, *,
        require_consumed: Callable[[TransferReady], None],
    ) -> None:
        """Seal downstream custody; remove only fully attributed, unchanged storage."""
        self._require_owner()
        if ready.identity != self.identity:
            raise _Unsafe("release targets a different attempt")
        scratch = self._read_scratch()
        if scratch is None:
            raise _Unsafe("transfer reservation is unavailable")
        if scratch.attempt != self.identity.attempt:
            raise _Unsafe("scratch reservation targets a different attempt")
        # This is an observation of the exact native installation, not a second
        # handoff effect. Its retained C replaces the former duplicated claim.
        require_consumed(ready)
        if scratch.disposition == ScratchDisposition.REMOVED:
            if scratch.storage is not None and any(
                (self.root / name).exists() or (self.root / name).is_symlink()
                for name in (
                    scratch.storage, f"{scratch.storage}.released",
                )
            ):
                raise _Unsafe("released storage has a new occupant; candidate retained")
            return
        if scratch.disposition == ScratchDisposition.OPEN:
            result, directory, expected = self._observe(
                prepare=False, verify_source=False,
            )
            if result != ready:
                raise _Unsafe("candidate has no matching final checkpoint evidence")
            # Unknown scratch content may contain edits. Keep the entire volume
            # (including alternates dependencies) instead of trying to adopt it.
            removable = directory is None or {
                p.name for p in directory.iterdir()
            } == expected
            scratch = replace(scratch, disposition=(
                ScratchDisposition.REMOVE if removable else ScratchDisposition.RETAIN
            ))
            self._write_scratch(scratch)
        if (scratch.disposition == ScratchDisposition.REMOVE
                and scratch.storage is not None):
            name = scratch.storage
            directory, grave = self.root / name, self.root / f"{name}.released"
            _safe_path(directory)
            _safe_path(grave)
            if directory.exists():
                # Re-prove on retries before moving a still-visible checkout.
                bound = self._directory(scratch)
                objects = common_dir(self.source, runner=self._git) / "objects"
                aggregate, start, _ = self._inputs()
                result, _, expected = self._advance(
                    bound, aggregate, start, objects, prepare=False,
                )
                entries = sorted(p.name for p in bound.iterdir())
                if (result != ready or entries != sorted(expected)
                        or grave.exists()):
                    raise _Unsafe("release storage has changed; candidate retained")
                bound.rename(grave)
                _sync_directory(self.root)
            if grave.exists():
                shutil.rmtree(self._directory(scratch, released=True))
        if scratch.disposition == ScratchDisposition.REMOVE:
            # Absence observed after lost removal ACK still needs a durable
            # parent sync before SQL can acknowledge completed cleanup.
            _sync_directory(self.root)
            self._write_scratch(replace(
                scratch, disposition=ScratchDisposition.REMOVED,
            ))
