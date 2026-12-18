# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Bounded native two-tree application, with observe-first interruption handling.

This module grants no source, candidate, ref, or worker authority. Its caller
must hold exclusive cycle custody and retain both immutable input commits.
"""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from devlegate.execution_workspace import ExecutionWorkspaceError


class ApplicationHold(ExecutionWorkspaceError):
    """Keep the actual index/files; no reset, cleanup, or destructive fallback."""


@dataclass(frozen=True)
class ApplicationIdentity:
    policy: str
    workspace_device: int
    workspace_inode: int
    admin_device: int
    admin_inode: int


@dataclass(frozen=True)
class Entry:
    mode: str
    object_id: str


class NativeApplication:
    def __init__(self, path: Path, admin: Path, before: str, after: str, *, runner):
        self.path, self.admin = path, admin
        self.before, self.after, self.runner = before, after, runner
        self.mismatch = "index differs from both exact H/C trees"
        self.old: dict[str, Entry] = {}
        self.new: dict[str, Entry] = {}
        fields = self.git("diff-tree", "--no-commit-id", "--raw", "-r", "-z",
                          "--no-renames", before, after).stdout.split("\0")
        if fields[-1] != "" or len(fields) % 2 != 1:
            raise ApplicationHold("cannot enumerate exact H-to-C material")
        for metadata, name in zip(fields[::2], fields[1::2], strict=False):
            values = metadata.split()
            if (len(values) != 5 or not values[0].startswith(":")
                    or not name or Path(name).is_absolute()
                    or any(part in {".", "..", ".git"} for part in name.split("/"))):
                raise ApplicationHold("unsafe H-to-C tree entry")
            old_mode, new_mode, old_id, new_id, _status = values
            old_mode = old_mode.removeprefix(":")
            for entries, mode, object_id in (
                (self.old, old_mode, old_id), (self.new, new_mode, new_id),
            ):
                if mode != "000000":
                    if mode not in {"100644", "100755", "120000", "160000"}:
                        raise ApplicationHold(f"unsupported tracked mode at {name!r}")
                    entries[name] = Entry(mode, object_id)
        self.names = sorted(self.old.keys() | self.new.keys())
        if any(Path(name).name == ".gitattributes" for name in self.names):
            raise ApplicationHold(
                "H-to-C changes .gitattributes; conversion/hierarchy scope requires "
                "explicit disposition; preserving the existing checkout"
            )
        if any(entry.mode == "160000" for entry in (*self.old.values(),
                                                     *self.new.values())):
            # TODO: replace this gate with attempt-scoped dependency application
            # facts before enabling changed/add/remove/rename gitlink effects.
            raise ApplicationHold(
                "H-to-C changes a gitlink; dependency application is not admitted; "
                "preserving the initialized dependency and cycle index"
            )

    def git(self, *args, **kwargs):
        return self.runner(self.path, "--no-optional-locks", *args, **kwargs)

    def identity(self) -> ApplicationIdentity:
        config = self.git("config", "--includes", "--null", "--list").stdout
        if self.names:
            hook = Path(self.git(
                "rev-parse", "--git-path", "hooks/post-index-change",
            ).stdout.strip())
            if not hook.is_absolute():
                hook = self.path / hook
            if os.access(hook, os.X_OK):
                raise ApplicationHold(
                    "active post-index-change hook has unbounded workspace effects; "
                    "preserve material before explicit repository-policy disposition"
                )
        attributes = self.git(
            "check-attr", "-z", "--stdin", "filter", "text", "eol", "ident",
            "working-tree-encoding", input_text="".join(n + "\0" for n in self.names),
        ).stdout
        fields = attributes.split("\0")
        if fields[-1] != "" or len(fields) % 3 != 1:
            raise ApplicationHold("cannot observe affected conversion policy")
        for name, attribute, value in zip(fields[::3], fields[1::3], fields[2::3],
                                           strict=False):
            if attribute == "filter" and value not in {"unspecified", "unset"}:
                raise ApplicationHold(
                    f"external filter {value!r} on affected path {name!r}; "
                    "raw preimage/materialization is not independently provable"
                )
        workspace, admin = self.path.stat(), self.admin.stat()
        return ApplicationIdentity(
            hashlib.sha256((config + "\0" + attributes).encode()).hexdigest(),
            workspace.st_dev, workspace.st_ino, admin.st_dev, admin.st_ino,
        )

    def require_identity(self, admitted: ApplicationIdentity) -> None:
        if self.identity() != admitted:
            raise ApplicationHold(
                "application checkout/admin or conversion policy changed"
            )

    def _index(self, commit: str) -> bool:
        result = self.git("diff-index", "--cached", "--quiet", commit, "--",
                          check=False)
        if result.returncode not in {0, 1}:
            raise ApplicationHold("cannot observe the native application index")
        flags = self.git("ls-files", "-v", "-z").stdout
        for record in flags.split("\0"):
            if record and record[2:] in self.names and record[0] != "H":
                raise ApplicationHold(
                    f"hidden/unmerged index boundary at {record[2:]!r}; preserve index"
                )
        return result.returncode == 0

    def _raw(self, name: str, entry: Entry) -> bool:
        path = self.path / name
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            return False
        if entry.mode == "120000":
            if not stat.S_ISLNK(metadata.st_mode):
                return False
            actual = os.fsencode(os.readlink(path))
            expected = self.git("cat-file", "blob", entry.object_id,
                                output_bytes=True).stdout
        else:
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                return False
            executable = self.git("config", "--bool", "core.filemode",
                                  check=False).stdout.strip() != "false"
            if (executable
                    and bool(metadata.st_mode & 0o111) != (entry.mode == "100755")):
                return False
            actual = path.read_bytes()
            expected = self.git("cat-file", "--filters", f"--path={name}",
                                entry.object_id, output_bytes=True).stdout
        return actual == expected

    def material(self, commit: str) -> bool:
        """Prove raw native bytes, not just status/stat-cache/normalized equality."""
        entries = self.old if commit == self.before else self.new
        # A tracked ancestor can become a directory (or vice versa). Inspect
        # only that affected hierarchy, including ignored occupants within it.
        directories = {str(parent) for name in entries for parent in Path(name).parents
                       if str(parent) != "."}
        for name in self.names:
            path = self.path / name
            for parent in Path(name).parents:
                if str(parent) == ".":
                    continue
                ancestor = self.path / parent
                if (ancestor.is_symlink()
                        or (ancestor.exists() and not ancestor.is_dir())):
                    # The expected tree itself may have the tracked ancestor.
                    if str(parent) in entries and name not in entries:
                        break
                    self.mismatch = f"unsafe affected ancestor {str(parent)!r}"
                    return False
            else:
                if name in entries:
                    if not self._raw(name, entries[name]):
                        self.mismatch = f"raw bytes/type/mode differ at {name!r}"
                        return False
                elif name in directories:
                    if not path.is_dir() or path.is_symlink():
                        self.mismatch = f"affected hierarchy differs at {name!r}"
                        return False
                    for root, dirs, files in os.walk(path, followlinks=False):
                        for item in (*dirs, *files):
                            relative = str((Path(root) / item).relative_to(self.path))
                            if relative not in entries and relative not in directories:
                                self.mismatch = (
                                    f"untracked/ignored occupant {relative!r}"
                                )
                                return False
                elif path.exists() or path.is_symlink():
                    self.mismatch = f"untracked/ignored occupant {name!r}"
                    return False
        return True

    def state(self) -> str:
        if self._index(self.after) and self.material(self.after):
            return "after"
        if self._index(self.before) and self.material(self.before):
            return "before"
        raise ApplicationHold(
            "H-to-C application has overlapping raw/index material or a partial "
            f"native effect ({self.mismatch}); preserving files/index and "
            "independent roots; "
            "explicit disposition required"
        )

    def apply(self, admitted: ApplicationIdentity) -> None:
        self.require_identity(admitted)
        if self.state() == "after":
            return
        result = self.git("read-tree", "-m", "-u", self.before, self.after,
                          check=False)
        if result.returncode:
            raise ApplicationHold(
                "native H-to-C application refused; preserve actual files/index: "
                + result.stderr.strip()
            )
        self.require_identity(admitted)
        if self.state() != "after":
            raise ApplicationHold("native application did not prove exact C material")
