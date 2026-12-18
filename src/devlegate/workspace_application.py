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
import tempfile
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

from devlegate.execution_workspace import ExecutionWorkspaceError


class ApplicationHold(ExecutionWorkspaceError):
    """Keep the actual index/files; no reset, cleanup, or destructive fallback."""


@dataclass(frozen=True)
class ApplicationIdentity:
    policy: str


@dataclass(frozen=True)
class Entry:
    mode: str
    object_id: str


class NativeApplication:
    def __init__(self, path: Path, admin: Path, before: str, after: str, *, runner):
        self.path, self.admin = path, admin
        self.before, self.after, self.runner = before, after, runner
        self.filemode = True
        self.symlinks = True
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
        self.expanded: set[str] = set()
        self.attribute_trees: dict[str, dict[str, Entry]] = {}
        self._policy_storage: dict[str, tuple[Path, Path]] = {}
        scopes = {str(Path(name).parent) for name in self.names
                  if Path(name).name == ".gitattributes"}
        if scopes:
            for commit in (before, after):
                self.attribute_trees[commit] = self._tree(commit)
            candidates = sorted({name for tree in self.attribute_trees.values()
                                 for name, entry in tree.items()
                                 if entry.mode in {"100644", "100755"} and any(
                                     scope == "." or name.startswith(scope + "/")
                                     for scope in scopes)})
            with (
                self._conversion(before, candidates) as old_conversion,
                self._conversion(after, candidates) as new_conversion,
            ):
                old_policy = self._attributes(old_conversion, candidates)
                new_policy = self._attributes(new_conversion, candidates)
                for name in candidates:
                    entry = self.attribute_trees[after].get(name)
                    if (old_policy[name] == new_policy[name] or entry is None
                            or entry.mode not in {"100644", "100755"}):
                        continue
                    for values in (old_policy[name], new_policy[name]):
                        self._require_no_filter(name, values)
                    if self._converted(old_conversion, name, entry) == (
                        self._converted(new_conversion, name, entry)
                    ):
                        continue
                    for entries, commit in ((self.old, before), (self.new, after)):
                        tree_entry = self.attribute_trees[commit].get(name)
                        if tree_entry is not None:
                            entries[name] = tree_entry
                    self.expanded.add(name)
            self.names = sorted(self.old.keys() | self.new.keys())
        if any(entry.mode == "160000" for entry in (*self.old.values(),
                                                     *self.new.values())):
            # TODO: replace this gate with attempt-scoped dependency application
            # facts before enabling changed/add/remove/rename gitlink effects.
            raise ApplicationHold(
                "H-to-C changes a gitlink; dependency application is not admitted; "
                "preserving the initialized dependency and cycle index"
            )

    def git(self, *args, **kwargs):
        return self.runner(
            self.path, "--no-optional-locks", "-c", "core.fsmonitor=false",
            "-c", "core.untrackedCache=false", *args, **kwargs,
        )

    def _tree(self, commit: str) -> dict[str, Entry]:
        entries = {}
        for record in self.git("ls-tree", "-r", "-z", commit).stdout.split("\0"):
            if not record:
                continue
            metadata, separator, name = record.partition("\t")
            fields = metadata.split()
            if (not separator or len(fields) != 3 or Path(name).is_absolute()
                    or any(p in {".", "..", ".git"} for p in name.split("/"))):
                raise ApplicationHold("cannot enumerate immutable attribute scope")
            entries[name] = Entry(fields[0], fields[2])
        return entries

    @contextmanager
    def _conversion(self, commit: str, names: list[str] | None = None):
        """Git 2.31-compatible immutable attributes, without a second checkout.

        Only attribute blobs are materialized. An empty private index prevents
        fallback to today's mutable index for absent/deleted attribute files.
        Repository config/info attributes still apply, and are witnessed by the
        effective H/C policies. This is observation scratch, never a raw backup.
        """
        if not self.attribute_trees:
            yield self.git
            return
        if commit in self._policy_storage and (names is None or names == self.names):
            yield self._policy_runner(*self._policy_storage[commit])
            return
        scope = self.names if names is None else names
        with self._policy_files(commit, scope) as files:
            yield self._policy_runner(*files)

    @contextmanager
    def observe_policies(self):
        """Carry immutable attribute storage across this uninterrupted owner path.

        Current config/external attributes are still read by every observation;
        only retained H/C blobs and private empty indexes avoid repeated creation.
        """
        with ExitStack() as stack:
            try:
                for commit in self.attribute_trees:
                    self._policy_storage[commit] = stack.enter_context(
                        self._policy_files(commit, self.names),
                    )
                yield
            finally:
                self._policy_storage.clear()

    def _policy_runner(self, root: Path, tree: Path):
        attributes_file = self.git(
            "config", "--null", "--path", "--get", "core.attributesFile",
            check=False,
        )
        if attributes_file.returncode not in {0, 1}:
            raise ApplicationHold("cannot observe external attribute policy")
        external = []
        if attributes_file.returncode == 0:
            value = attributes_file.stdout.removesuffix("\0")
            if value:
                filename = Path(value)
                value = str(filename if filename.is_absolute()
                            else self.path / filename)
            external = ["-c", f"core.attributesFile={value}"]

        def observe(*args, **kwargs):
            return self.runner(
                tree, "--no-optional-locks", f"--git-dir={self.admin}",
                f"--work-tree={tree}", "-c", "core.hooksPath=/dev/null",
                "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                *external, *args, index_file=root / "index", **kwargs,
            )

        return observe

    @contextmanager
    def _policy_files(self, commit: str, names: list[str]):
        with tempfile.TemporaryDirectory(
            prefix="attribute-proof-", dir=self.admin,
        ) as root:
            root = Path(root)
            tree = root / "policy"
            tree.mkdir()
            ancestors = {str(parent / ".gitattributes") for name in names
                         for parent in Path(name).parents}
            for name, entry in self.attribute_trees[commit].items():
                if name not in ancestors or entry.mode not in {
                    "100644", "100755",
                }:
                    continue
                target = tree / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(self.git("cat-file", "blob", entry.object_id,
                                             output_bytes=True).stdout)

            self._policy_runner(root, tree)("read-tree", "--empty")
            yield root, tree

    @staticmethod
    def _attributes(git, names: list[str]) -> dict[str, tuple[tuple[str, str], ...]]:
        result = {name: [] for name in names}
        fields = git(
            "check-attr", "-z", "--stdin", "filter", "text", "crlf", "eol", "ident",
            "working-tree-encoding", input_text="".join(n + "\0" for n in names),
        ).stdout.split("\0")
        if fields[-1] != "" or len(fields) % 3 != 1:
            raise ApplicationHold("cannot observe affected conversion policy")
        for name, attribute, value in zip(fields[::3], fields[1::3], fields[2::3],
                                          strict=False):
            if name not in result:
                raise ApplicationHold("unexpected conversion-policy path")
            result[name].append((attribute, value))
        return {name: tuple(values) for name, values in result.items()}

    def _attributes_at(self, commit: str, names: list[str]):
        with self._conversion(commit, names) as git:
            return self._attributes(git, names)

    @staticmethod
    def _require_no_filter(name: str, values) -> None:
        for attribute, value in values:
            if attribute == "filter" and value not in {"unspecified", "unset"}:
                raise ApplicationHold(
                    f"external filter {value!r} on affected path {name!r}; "
                    "raw preimage/materialization is not independently provable"
                )

    @staticmethod
    def _converted(git, name: str, entry: Entry) -> bytes:
        return git("cat-file", "--filters", f"--path={name}", entry.object_id,
                   output_bytes=True).stdout

    def _require_live_attributes(self, commit: str) -> None:
        if self.attribute_trees and self._attributes(self.git, self.names) != (
            self._attributes_at(commit, self.names)
        ):
            raise ApplicationHold("actual affected attributes differ from immutable "
                                  "installation policy; preserving raw material")

    def identity(self) -> ApplicationIdentity:
        # Bind conversion/native index policy, not unrelated options or absolute
        # configuration paths. Logical custody survives a coherent stopped copy.
        config = self.git(
            "config", "--includes", "--null", "--get-regexp",
            r"^(core\.(filemode|symlinks|autocrlf|eol|safecrlf|ignorecase|ignorestat|"
            r"protectntfs|protecthfs|precomposeunicode|sparsecheckout|"
            r"sparsecheckoutcone)|index\.sparse)$", check=False,
        )
        if config.returncode not in {0, 1}:
            raise ApplicationHold("cannot observe native materialization policy")
        policy = dict(record.split("\n", 1) if "\n" in record else (record, "true")
                      for record in config.stdout.split("\0") if record)
        self.filemode = policy.get("core.filemode", "true").lower() not in {
            "false", "no", "off", "0", "",
        }
        self.symlinks = policy.get("core.symlinks", "true").lower() not in {
            "false", "no", "off", "0", "",
        }
        if self.names and policy.get("core.sparsecheckout", "false").lower() not in {
            "false", "no", "off", "0", "",
        }:
            raise ApplicationHold(
                "sparse checkout can change index/material outside H-to-C paths; "
                "preserve sparse patterns and index before explicit disposition"
            )
        if self.names and policy.get("core.ignorestat", "false").lower() not in {
            "false", "no", "off", "0", "",
        }:
            raise ApplicationHold("core.ignoreStat would hide affected native index "
                                  "entries; preserve index before explicit disposition")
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
        attributes = [self._attributes_at(commit, self.names)
                      for commit in ((self.before, self.after) if self.attribute_trees
                                     else (self.before,))]
        for policy_attributes in attributes:
            for name, values in policy_attributes.items():
                self._require_no_filter(name, values)
        return ApplicationIdentity(
            hashlib.sha256((repr(sorted(policy.items())) + "\0" + repr(attributes))
                           .encode()).hexdigest(),
        )

    def require_identity(self, admitted: ApplicationIdentity) -> None:
        if self.identity() != admitted:
            raise ApplicationHold(
                "application materialization policy changed"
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

    def _raw(self, name: str, entry: Entry, conversion=None) -> bool:
        path = self.path / name
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            return False
        if entry.mode == "120000":
            if self.symlinks:
                if not stat.S_ISLNK(metadata.st_mode):
                    return False
                actual = os.fsencode(os.readlink(path))
            else:
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                    return False
                actual = path.read_bytes()
            expected = self.git("cat-file", "blob", entry.object_id,
                                output_bytes=True).stdout
        else:
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                return False
            if (self.filemode
                    and bool(metadata.st_mode & stat.S_IXUSR)
                    != (entry.mode == "100755")):
                return False
            actual = path.read_bytes()
            expected = self._converted(conversion or self.git, name, entry)
        return actual == expected

    def material(self, commit: str) -> bool:
        """Prove raw native bytes, not just status/stat-cache/normalized equality."""
        with self._conversion(commit) as conversion:
            return self._material(commit, conversion)

    def _material(self, commit: str, conversion, old_conversion=None) -> bool:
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
                    if (not self._raw(name, entries[name], conversion)
                            and not (old_conversion is not None
                                     and name in self.expanded
                                     and self._raw(name, entries[name],
                                                   old_conversion))):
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
            self._require_live_attributes(self.after)
            return "after"
        if self._index(self.before) and self.material(self.before):
            self._require_live_attributes(self.before)
            return "before"
        if self.expanded and self._index(self.after) and self._conversion_cut():
            self._require_live_attributes(self.after)
            return "conversion"
        raise ApplicationHold(
            "H-to-C application has overlapping raw/index material or a partial "
            f"native effect ({self.mismatch}); preserving files/index and "
            "independent roots; "
            "explicit disposition required"
        )

    def _conversion_cut(self) -> bool:
        # read-tree leaves equal entries alone and may use the pre-unpack H
        # attributes for changed blobs. With exact C index, the only resumable
        # bytes are each C blob under immutable H or C conversion. Any third raw
        # value, unsafe hierarchy or partial changed-blob unpack still holds.
        with self._conversion(self.before) as old, self._conversion(self.after) as new:
            return self._material(self.after, new, old_conversion=old)

    def apply(self, admitted: ApplicationIdentity) -> None:
        self.require_identity(admitted)
        state = self.state()
        if state == "after":
            return
        if state == "before":
            result = self.git("read-tree", "--no-recurse-submodules", "-m", "-u",
                              self.before, self.after,
                              check=False)
            if result.returncode:
                raise ApplicationHold(
                    "native H-to-C application refused; preserve actual files/index: "
                    + result.stderr.strip()
                )
        self._require_live_attributes(self.after)
        if self.expanded:
            # Reobserve the exact admitted raw preimages after unpack and before
            # targeted native conversion. No third-party edit is overwriteable.
            if not self._index(self.after) or not self._conversion_cut():
                raise ApplicationHold(
                    "partial attribute application; preserve files/index",
                )
            with self._conversion(self.after) as conversion:
                remaining = [name for name in sorted(self.expanded)
                             if name in self.new
                             and not self._raw(name, self.new[name], conversion)]
            if remaining:
                # Git restore otherwise trusts the unchanged entry's stat cache
                # and can leave H's raw conversion in place despite C attributes.
                # Invalidate only these already-proved entries, keeping exact C
                # object/mode; normalized index and all other entries are intact.
                self.git("update-index", "-z", "--index-info", input_text="".join(
                    f"{self.new[n].mode} {self.new[n].object_id}\t{n}\0"
                    for n in remaining
                ))
                result = self.git("restore", "--no-recurse-submodules", "--worktree",
                                  "--source", self.after,
                                  "--pathspec-from-file=-", "--pathspec-file-nul",
                                  input_text="".join(n + "\0" for n in remaining),
                                  check=False)
                if result.returncode:
                    raise ApplicationHold(
                        "native attribute conversion interrupted; "
                        "preserve files/index: " + result.stderr.strip(),
                    )
        self.require_identity(admitted)
        if self.state() != "after":
            raise ApplicationHold("native application did not prove exact C material")
