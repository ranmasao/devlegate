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

_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class ApplicationHold(ExecutionWorkspaceError):
    """Keep the actual index/files; no reset, cleanup, or destructive fallback."""


@dataclass(frozen=True)
class ApplicationIdentity:
    policy: str
    dependencies: tuple[DependencyIdentity, ...] = ()


@dataclass(frozen=True)
class DependencyIdentity:
    path: str
    before: str
    after: str
    policy: str
    effect: str = "change"


@dataclass(frozen=True)
class Entry:
    mode: str
    object_id: str


def dependency_name(git, commit: str, path: str) -> str:
    result = git("config", "--blob", f"{commit}:.gitmodules", "--null",
                 "--get-regexp", r"^submodule\..*\.path$", check=False)
    names = []
    paths = set()
    used_names = set()
    for record in result.stdout.split("\0"):
        if not record:
            continue
        key, separator, value = record.partition("\n")
        name = key[len("submodule."):-len(".path")]
        if (not separator or not name or Path(name).is_absolute()
                or any(p in {"", ".", "..", ".git"} for p in name.split("/"))
                or "\\" in name or value in paths or name in used_names):
            raise ApplicationHold("unsafe/ambiguous immutable dependency mapping")
        paths.add(value)
        used_names.add(name)
        if value == path:
            names.append(name)
    if result.returncode or len(names) != 1:
        raise ApplicationHold(f"immutable dependency mapping unavailable at {path!r}")
    return names[0]


def dependency_administrations(path, admin, source, facts, *, runner, target=None):
    """Derive module slots from admitted immutable source mappings, not new HEAD."""
    slots = {"": admin}
    commits = {"": source}
    targets = {"": target}
    for fact in sorted(facts, key=lambda fact: (fact.path.count("/"), fact.path)):
        parent = max((name for name in slots
                      if not name or fact.path.startswith(name + "/")), key=len)
        relative = fact.path.removeprefix(parent + "/") if parent else fact.path
        name = dependency_name(
            lambda *args, **kwargs: runner(
                path, f"--git-dir={slots[parent]}", *args, **kwargs,
            ), targets[parent] if fact.effect == "add" else commits[parent], relative,
        )
        slots[fact.path] = slots[parent] / "modules" / name
        commits[fact.path] = fact.before
        targets[fact.path] = fact.after
    del slots[""]
    return slots


def dependency_url(git, commit, path, object_id, *, parent_url, runner):
    """Use the immutable mapping and Git's own relative submodule URL rules.

    Relative resolution uses an empty policy repository, never the operator's
    index/config or a checkout of the product. No transport is enabled here.
    """
    name = dependency_name(git, commit, path)
    result = git("config", "--blob", f"{commit}:.gitmodules", "--null",
                 "--get-all", f"submodule.{name}.url", check=False)
    values = result.stdout.split("\0")
    if result.returncode or len(values) != 2 or not values[0] or values[1]:
        raise ApplicationHold(f"immutable dependency URL unavailable at {path!r}")
    url = values[0]
    if url.startswith(("-", "!")):
        raise ApplicationHold(f"unsafe immutable dependency URL at {path!r}")
    if not url.startswith(("./", "../")):
        return url
    if not parent_url:
        raise ApplicationHold(
            f"relative dependency URL has no parent origin at {path!r}",
        )
    with tempfile.TemporaryDirectory(prefix="dependency-url-") as temporary:
        policy = Path(temporary)
        runner(policy, "-c", "init.templateDir=", "init")
        runner(policy, "config", "remote.origin.url", parent_url)
        runner(policy, "config", "-f", ".gitmodules", f"submodule.{name}.path", path)
        runner(policy, "config", "-f", ".gitmodules", f"submodule.{name}.url", url)
        runner(policy, "update-index", "--add", "--cacheinfo",
               f"160000,{object_id},{path}")
        result = runner(policy, "--literal-pathspecs", "submodule", "init", "--",
                        path, check=False)
        if result.returncode:
            raise ApplicationHold(
                f"cannot resolve immutable dependency URL at {path!r}",
            )
        return runner(policy, "config", "--get", f"submodule.{name}.url").stdout.strip()


def require_removed_dependency(path, admin, fact, *, runner):
    """Read-only exact empty-index/detached-H cut for explicit disposition.

    Missing/empty attachment alone is not proof: require the admitted source's
    expected module administration and actual completed native removal index.
    """
    if fact.effect != "remove" or fact.after != _EMPTY_TREE:
        raise ApplicationHold("dependency removal was not admitted")
    for component in (path, *path.parents, admin, *admin.parents):
        if component.is_symlink():
            raise ApplicationHold("unsafe removed dependency slot")
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ApplicationHold("removed dependency has foreign/unknown occupants")

    def git(*args, **kwargs):
        # This is an administration/index proof, not a worktree operation. A
        # recursively removed slot can have no surviving parent to resolve.
        return runner(admin, f"--git-dir={admin}", f"--work-tree={admin}",
                      *args, **kwargs)

    if (git("symbolic-ref", "-q", "HEAD", check=False).returncode != 1
            or git("rev-parse", "HEAD").stdout.strip() != fact.before
            or git("diff-index", "--ignore-submodules=none", "--cached", "--quiet",
                   fact.after, check=False).returncode):
        raise ApplicationHold("removed dependency administration/index differs")


def dependency_sources(repo, commit, sources, *, runner):
    """Immutable Gitlinks and bounded local object sources, including retired admins."""
    sources = [source for source in sources if source.is_dir()]
    for record in runner(repo, "ls-tree", "-r", "-z", commit).stdout.split("\0"):
        if not record:
            continue
        metadata, separator, relative = record.partition("\t")
        fields = metadata.split()
        if len(fields) != 3 or not separator:
            raise ApplicationHold("cannot enumerate retained dependency closure")
        if fields[0] != "160000":
            continue
        if (Path(relative).is_absolute()
                or any(p in {"", ".", "..", ".git"} for p in relative.split("/"))):
            raise ApplicationHold("unsafe retained nested dependency path")
        module_name = dependency_name(
            lambda *args, **kwargs: runner(repo, *args, **kwargs), commit, relative,
        )
        children = []
        for source in sources:
            candidate = source / relative
            if (candidate / ".git").is_file() and not candidate.is_symlink():
                children.append(candidate)
            source_admin = Path(runner(
                source, "rev-parse", "--absolute-git-dir",
            ).stdout.strip())
            objects = source_admin / "modules" / module_name
            if objects.is_dir() and not objects.is_symlink():
                children.append(objects)
        yield relative, fields[2], children


def retain_dependency_root(repo, object_id, sources, *, runner, retained, origin=None):
    """Independent native object roots, without working copies or new authority."""
    if object_id in retained:
        return
    ref = f"refs/devlegate/dependencies/{object_id}"
    if runner(repo, "symbolic-ref", "-q", ref, check=False).returncode != 1:
        raise ApplicationHold(f"independent dependency root is not direct: {ref}")
    observed = runner(repo, "rev-parse", "--verify", ref, check=False)
    current = observed.stdout.strip() if observed.returncode == 0 else None
    if current is not None and current != object_id:
        raise ApplicationHold(f"independent dependency root differs: {ref}")
    if runner(repo, "cat-file", "-e", f"{object_id}^{{commit}}",
              check=False).returncode:
        source = next((source for source in sources if source.is_dir() and not runner(
            source, "cat-file", "-e", f"{object_id}^{{commit}}", check=False,
        ).returncode), None)
        if source is None:
            if origin is not None:
                result = runner(repo, "fetch", "--no-tags", "--no-write-fetch-head",
                                "--no-recurse-submodules", "--", origin, object_id,
                                check=False)
                if result.returncode:
                    raise ApplicationHold(
                        f"exact dependency object {object_id} unavailable from "
                        "immutable origin under current transport policy; "
                        "preserve checkout"
                    )
                source = repo
        if source is None:
            attempted = set()
            for candidate in sources:
                if not candidate.is_dir():
                    continue
                remote = runner(candidate, "remote", "get-url", "origin", check=False)
                if remote.returncode or remote.stdout.strip() in attempted:
                    continue
                attempted.add(remote.stdout.strip())
                fetched = runner(
                    candidate, "fetch", "--no-tags", "--no-write-fetch-head",
                    "--no-recurse-submodules", "origin", object_id, check=False,
                )
                if not fetched.returncode and not runner(
                    candidate, "cat-file", "-e", f"{object_id}^{{commit}}", check=False,
                ).returncode:
                    source = candidate
                    break
        if source is None:
            raise ApplicationHold(f"exact dependency object {object_id} unavailable; "
                                  "preserve checkout and supply the admitted object")
        if source != repo:
            runner(repo, "fetch", "--no-tags", "--no-write-fetch-head",
                   "--no-recurse-submodules", str(source), object_id)
    if current is None:
        runner(repo, "update-ref", "--no-deref", ref, object_id, "0" * 40)
    retained.add(object_id)
    for path, child, candidates in dependency_sources(
        repo, object_id, sources, runner=runner,
    ):
        child_origin = dependency_url(
            lambda *args, **kwargs: runner(repo, *args, **kwargs), object_id,
            path, child, parent_url=origin, runner=runner,
        ) if origin is not None else None
        retain_dependency_root(repo, child, candidates, runner=runner,
                               retained=retained, origin=child_origin)


def retain_workspace_dependencies(repo, path, head, *, runner):
    """Extend an existing independent source/START pin to its nested object roots."""
    retained = set()
    for _path, commit, sources in dependency_sources(
        repo, head, [path, repo], runner=runner,
    ):
        retain_dependency_root(repo, commit, sources, runner=runner, retained=retained)


class NativeApplication:
    def __init__(self, path: Path, admin: Path, before: str, after: str, *, runner,
                 retention: Path | None = None, product: Path | None = None,
                  retained: set[str] | None = None,
                  admitted: ApplicationIdentity | None = None,
                  origin: str | None = None, relocated_to=None):
        self.path, self.admin = path, admin
        self.before, self.after, self.runner = before, after, runner
        self.filemode = True
        self.symlinks = True
        self.retention = retention or path
        self.product = product or self.retention
        self.retained = set() if retained is None else retained
        self.origin = origin
        self.dependencies: dict[str, NativeApplication] = {}
        self.removals: set[str] = set()
        self.additions: set[str] = set()
        self.relocated: set[str] = set()
        self.mismatch = "index differs from both exact H/C trees"
        self.old: dict[str, Entry] = {}
        self.new: dict[str, Entry] = {}
        difference = self.git("diff-tree", "--no-commit-id", "--raw", "-r", "-z",
                              "--no-renames", "--ignore-submodules=none",
                              before, after, check=False)
        if difference.returncode:
            raise ApplicationHold("cannot observe exact H-to-C material: "
                                  + difference.stderr.strip())
        fields = difference.stdout.split("\0")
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
        if ".gitmodules" in self.names:
            old_links = {name: entry for name, entry in self._tree(before).items()
                         if entry.mode == "160000"}
            new_links = {name: entry for name, entry in self._tree(after).items()
                         if entry.mode == "160000"}
            for name in old_links.keys() & new_links.keys():
                if self._module_name(before, name) != self._module_name(after, name):
                    raise ApplicationHold(
                        f"dependency administrative-name transition at {name!r}; "
                        "preserve existing administration before explicit disposition"
                    )
        self.expanded: set[str] = set()
        self.attribute_trees: dict[str, dict[str, Entry]] = {}
        self._policy_storage: dict[str, tuple[Path, Path]] = {}
        if _EMPTY_TREE in {before, after}:
            # Added/removed dependencies may have no live attribute source.
            # Carry exact immutable policies instead of reading an absent slot.
            self.attribute_trees = {commit: self._tree(commit)
                                    for commit in (before, after)}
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
        # Retire old slots first when an immutable mapping moves a module while
        # retaining its administrative name. Both effects remain independently
        # represented; no raw directory is moved or copied.
        for name in sorted(self.names, key=lambda n: n not in self.old):
            old, new = self.old.get(name), self.new.get(name)
            if not any(e is not None and e.mode == "160000" for e in (old, new)):
                continue
            removing = new is None and old is not None and old.mode == "160000"
            if old is None:
                self.additions.add(name)
                module_name = self._module_name(after, name)
                reused = next((dependency for relative, dependency
                               in self.dependencies.items()
                               if relative in self.removals and
                               self._module_name(before, relative) == module_name),
                              None)
                if reused is None and _EMPTY_TREE == before and hasattr(self, "reused"):
                    reused = (self.reused.dependencies.get(name)
                              if self.reused else None)
                origin = self._dependency_url(after, name, new.object_id)
                self._retain_dependency(self.product / name, new.object_id, name,
                                        origin=origin)
                facts = () if admitted is None else tuple(DependencyIdentity(
                    fact.path.removeprefix(name + "/"), fact.before, fact.after,
                    fact.policy, fact.effect,
                ) for fact in admitted.dependencies if fact.path.startswith(name + "/"))
                policy = next((fact.policy for fact in admitted.dependencies
                               if fact.path == name), None) if admitted else None
                self.dependencies[name] = NativeAddition(
                    self.path / name, self.admin / "modules" / module_name,
                    new.object_id, runner=self.runner, retention=self.retention,
                    product=self.product / name, retained=self.retained,
                    admitted=ApplicationIdentity(policy, facts) if policy else None,
                    reused=reused,
                    origin=origin,
                )
                continue
            if not removing and old.mode != new.mode:
                raise ApplicationHold(
                    f"dependency type transition at {name!r} is not "
                    "admitted; preserving nested material and index"
                )
            if removing:
                self.removals.add(name)
                new = Entry("160000", _EMPTY_TREE)
            nested = self.path / name
            for component in (nested, *nested.parents):
                if component == self.path:
                    break
                if component.is_symlink():
                    raise ApplicationHold(f"unsafe dependency ancestor at {name!r}")
            old_name = self._module_name(before, name)
            if not (nested / ".git").is_file() and not removing:
                raise ApplicationHold(f"dependency {name!r} is not initialized")
            modules = self.admin / "modules"
            nested_admin = modules / old_name
            if (nested / ".git").exists() and Path(self.runner(
                nested, "rev-parse", "--absolute-git-dir",
            ).stdout.strip()) != nested_admin:
                raise ApplicationHold(f"foreign dependency administration at {name!r}")
            new_name = old_name if removing else self._module_name(after, name)
            if old_name != new_name:
                raise ApplicationHold(
                    f"dependency administrative-name transition at {name!r}; "
                    "preserve existing administration before explicit disposition"
                )
            for component in (nested_admin, *nested_admin.parents):
                if component == self.admin:
                    break
                if component.is_symlink():
                    raise ApplicationHold(
                        f"unsafe dependency administration at {name!r}",
                    )
            if any((nested_admin / name).exists()
                   for name in ("index.lock", "HEAD.lock", "config.lock")):
                raise ApplicationHold(f"dependency {name!r} administration is locked")
            nested_runner = self._dependency_runner(nested, nested_admin)
            destination = None
            if removing and not (nested / ".git").exists():
                destinations = [relative for relative, entry in self.new.items()
                                if relative not in self.old and entry.mode == "160000"
                                and self._module_name(after, relative) == old_name]
                destination = (self.path / destinations[0] if len(destinations) == 1
                               else relocated_to / name if relocated_to else None)
                if (admitted is not None and destination is not None
                        and (destination / ".git").is_file()):
                    if nested.exists() and any(nested.iterdir()):
                        raise ApplicationHold("relocated dependency source is occupied")
                    NativeAddition._require_attachment(
                        destination, nested_admin, self.runner,
                    )
                    self.relocated.add(name)
                else:
                    require_removed_dependency(
                        nested, nested_admin,
                        DependencyIdentity(
                            name, old.object_id, _EMPTY_TREE, "", "remove",
                        ),
                        runner=self.runner,
                    )
            if removing and nested_runner(
                nested, "cat-file", "-e", f"{_EMPTY_TREE}^{{tree}}", check=False,
            ).returncode:
                if nested_runner(nested, "hash-object", "-w", "-t", "tree", "--stdin",
                                 input_text="").stdout.strip() != _EMPTY_TREE:
                    raise ApplicationHold("cannot prepare exact empty dependency tree")
            root = nested_runner(nested, "rev-parse", "--show-toplevel").stdout.strip()
            if (nested / ".git").exists() and Path(root) != nested:
                raise ApplicationHold(f"foreign dependency checkout at {name!r}")
            if nested_runner(nested, "symbolic-ref", "-q", "HEAD",
                           check=False).returncode != 1:
                raise ApplicationHold(f"dependency {name!r} HEAD is not detached")
            for object_id in ((old.object_id,) if removing else
                              (old.object_id, new.object_id)):
                self._retain_dependency(nested, object_id, name)
            self.dependencies[name] = NativeApplication(
                nested, nested_admin, old.object_id, new.object_id,
                runner=nested_runner, retention=self.retention,
                product=self.product / name, retained=self.retained,
                origin=self._dependency_url(
                    before if removing else after, name,
                    old.object_id if removing else new.object_id,
                ),
                relocated_to=destination,
                admitted=(ApplicationIdentity(
                    next(fact.policy for fact in admitted.dependencies
                         if fact.path == name),
                    tuple(DependencyIdentity(
                        fact.path.removeprefix(name + "/"), fact.before, fact.after,
                        fact.policy, fact.effect,
                    ) for fact in admitted.dependencies
                          if fact.path.startswith(name + "/")),
                ) if admitted is not None else None),
            )

    def _dependency_runner(self, path: Path, admin: Path):
        def run(directory, *args, **kwargs):
            if directory == path and not (path / ".git").exists():
                return self.runner(
                    admin, f"--git-dir={admin}",
                    f"--work-tree={path if path.parent.is_dir() else admin}",
                    *args, **kwargs,
                )
            return self.runner(directory, *args, **kwargs)

        return run

    @staticmethod
    def _require_removable(dependency) -> None:
        if not dependency.path.exists():
            return
        for options in ((), ("--ignored",)):
            if dependency.git("ls-files", "--others", "--exclude-standard", "-z",
                              *options).stdout:
                raise ApplicationHold(
                    f"removed dependency {dependency.path.name!r} contains "
                    "untracked/ignored material; preserving nested tree"
                )

    @staticmethod
    def _remove_empty_dependency(dependency) -> None:
        if not dependency.path.exists():
            return
        remaining = list(dependency.path.iterdir())
        gitfile = dependency.path / ".git"
        if not remaining:
            if (dependency.git("rev-parse", "HEAD").stdout.strip() != dependency.before
                    or not dependency._index(dependency.after)):
                raise ApplicationHold("removed dependency's empty slot is unproved")
            dependency.path.rmdir()
            return
        if remaining != [gitfile] or not gitfile.is_file() or gitfile.is_symlink():
            raise ApplicationHold("removed dependency has surviving/unknown material; "
                                  "preserving nested administration and contents")
        if (Path(dependency.git("rev-parse", "--absolute-git-dir").stdout.strip())
                != dependency.admin
                or dependency.git("rev-parse", "HEAD").stdout.strip()
                != dependency.before):
            raise ApplicationHold("removed dependency attachment changed")
        # Native unpack already proved/removed only exact tracked preimages. The
        # remaining Gitfile is the independently verified module attachment, not
        # operator bytes. Keep its admin until actual cycle retirement.
        gitfile.unlink()
        dependency.path.rmdir()

    def _module_name(self, commit: str, path: str, *, git=None) -> str:
        return dependency_name(git or self.git, commit, path)

    def _dependency_url(self, commit, name, object_id):
        if self.origin is None:
            remote = self.runner(self.product, "remote", "get-url", "origin",
                                 check=False)
            self.origin = (remote.stdout.strip() if not remote.returncode
                           else str(self.product.resolve()))
        return dependency_url(self.git, commit, name, object_id,
                              parent_url=self.origin, runner=self.runner)

    def _retain_dependency(self, nested: Path, object_id: str, name: str, *,
                           origin=None) -> None:
        """Native independent object roots survive nested admin retirement.

        These refs grant no candidate, workspace or deletion authority. The outer
        object database can retain a nested commit/tree directly; a gitlink alone
        cannot. No working bytes, alternates or hardlink aliases are copied.
        """
        sources = [nested]
        product = self.product / name
        if product != nested and (product / ".git").is_file():
            sources.append(product)
        retain_dependency_root(self.retention, object_id, sources, runner=self.runner,
                               retained=self.retained,
                               origin=origin or self._dependency_url(
                                   self.before if name in self.removals else self.after,
                                   name, object_id))
        if nested.is_dir() and (nested / ".git").is_file() and self.runner(
            nested, "cat-file", "-e", f"{object_id}^{{commit}}",
                       check=False).returncode:
            self.runner(nested, "fetch", "--no-tags", "--no-write-fetch-head",
                        "--no-recurse-submodules", str(self.retention), object_id)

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
                for dependency in self.dependencies.values():
                    stack.enter_context(dependency.observe_policies())
                yield
            finally:
                self._policy_storage.clear()

    def _policy_runner(self, root: Path, tree: Path):
        admin = self.admin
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
                tree, "--no-optional-locks", f"--git-dir={admin}",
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
        if commit == _EMPTY_TREE and not (self.path / ".git").exists():
            # The exact removed slot/index was proved at construction. There is
            # no surviving raw material or live attribute source to convert.
            return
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
        dependencies = []
        for name, dependency in self.dependencies.items():
            identity = dependency.identity()
            dependencies.append(DependencyIdentity(
                name, dependency.before, dependency.after, identity.policy,
                "remove" if name in self.removals else
                "add" if name in self.additions else "change",
            ))
            dependencies.extend(DependencyIdentity(
                f"{name}/{fact.path}", fact.before, fact.after,
                fact.policy, fact.effect,
            ) for fact in identity.dependencies)
        return ApplicationIdentity(
            hashlib.sha256((repr(sorted(policy.items())) + "\0" + repr(attributes))
                            .encode()).hexdigest(),
            tuple(sorted(dependencies, key=lambda fact: fact.path)),
        )

    def require_identity(self, admitted: ApplicationIdentity) -> None:
        if self.identity() != admitted:
            raise ApplicationHold(
                "application materialization policy changed"
            )

    def _index(self, commit: str) -> bool:
        result = self.git("diff-index", "--ignore-submodules=none", "--cached",
                          "--quiet", commit, "--",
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
        if entry.mode == "160000":
            dependency = self.dependencies[name]
            head = dependency.git("rev-parse", "HEAD").stdout.strip()
            return (head == entry.object_id and dependency._index(entry.object_id)
                    and dependency.material(entry.object_id))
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
        if self.dependencies:
            for name, dependency in self.dependencies.items():
                if name in self.relocated:
                    continue
                head = dependency.git("rev-parse", "HEAD").stdout.strip()
                if head not in dependency.allowed_heads():
                    raise ApplicationHold(
                        "foreign dependency HEAD; preserving material",
                    )
                dependency.state()
            if self._index(self.after) and self._dependency_cut():
                return "dependency"
        raise ApplicationHold(
            "H-to-C application has overlapping raw/index material or a partial "
            f"native effect ({self.mismatch}); preserving files/index and "
            "independent roots; "
            "explicit disposition required"
        )

    def _dependency_cut(self) -> bool:
        # The outer C index is exact. Each affected dependency independently
        # proves an admitted H/C or resumable native cut, never status alone.
        # Check outer raw entries using the currently proved nested HEADs.
        with (self._conversion(self.after) as conversion,
              self._conversion(self.before) as old_conversion):
            # Nested partial cuts were proved above; _raw must not demand final
            # nested bytes against a still-old detached HEAD here.
            return self._material_without_dependencies(conversion, old_conversion)

    def _material_without_dependencies(self, conversion, old_conversion=None) -> bool:
        saved_old, saved_new, saved_names = self.old, self.new, self.names
        try:
            self.names = [n for n in self.names if n not in self.dependencies]
            self.old = {n: e for n, e in self.old.items() if n not in self.dependencies}
            self.new = {n: e for n, e in self.new.items() if n not in self.dependencies}
            return self._material(self.after, conversion, old_conversion)
        finally:
            self.old, self.new, self.names = saved_old, saved_new, saved_names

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
            for name in self.removals:
                self._require_removable(self.dependencies[name])
            result = self.git("read-tree", "--no-recurse-submodules", "-m", "-u",
                              self.before, self.after,
                              check=False)
            if result.returncode:
                raise ApplicationHold(
                    "native H-to-C application refused; preserve actual files/index: "
                    + result.stderr.strip()
                )
        for name, dependency in self.dependencies.items():
            if name in self.relocated:
                continue
            facts = tuple(DependencyIdentity(
                fact.path.removeprefix(name + "/"), fact.before, fact.after,
                fact.policy, fact.effect,
            ) for fact in admitted.dependencies if fact.path.startswith(name + "/"))
            policy = next(fact.policy for fact in admitted.dependencies
                          if fact.path == name)
            if name in self.removals:
                self._require_removable(dependency)
            dependency.apply(ApplicationIdentity(policy, facts))
            if name in self.removals:
                self._remove_empty_dependency(dependency)
                continue
            head = dependency.git("rev-parse", "HEAD").stdout.strip()
            if head != dependency.after:
                if head not in dependency.allowed_heads():
                    raise ApplicationHold(f"dependency {name!r} ref changed")
                dependency.git("update-ref", "--no-deref", "HEAD",
                               dependency.after, head)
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
                result = self.git("--literal-pathspecs", "restore",
                                  "--no-recurse-submodules", "--worktree",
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

    def allowed_heads(self):
        return {self.before, self.after}


class NativeAddition(NativeApplication):
    """An absent slot has no independent raw preimage to back up.

    A policy-only native repository models initialization before admission. It
    never materializes candidate files. The real slot is created exclusively,
    only after admission; incomplete/foreign initialization is held, not erased.
    Renames reuse only the exact independently emptied old administration.
    """

    def __init__(self, path, admin, after, *, runner, retention, product, retained,
                 admitted, reused=None, origin=None):
        self.destination = admin
        self.reused = reused
        self.original_runner = runner
        for component in (path, *path.parents, admin, *admin.parents):
            if component.is_symlink():
                raise ApplicationHold("unsafe added dependency slot/administration")
        if admin.exists() and reused is None and admitted is None:
            raise ApplicationHold("added dependency administration is already occupied")
        if (path / ".git").exists():
            if admitted is None:
                raise ApplicationHold("added dependency checkout is already occupied")
            self._require_attachment(path, admin, runner)
        elif path.exists() and (not path.is_dir() or any(path.iterdir())):
            raise ApplicationHold("added dependency has untracked/ignored occupants")
        scratch, template = retention, admin
        if not admin.exists():
            self._scratch = tempfile.TemporaryDirectory(prefix="dependency-policy-")
            scratch = Path(self._scratch.name)
            template = scratch / "admin"
            runner(scratch, "-c", "init.templateDir=", "init", "--bare", str(template))
            runner(scratch, f"--git-dir={template}", "config", "core.bare", "false")
            objects = Path(runner(
                retention, "rev-parse", "--git-path", "objects",
            ).stdout.strip())
            if not objects.is_absolute():
                objects = retention / objects
            # Observation-only borrowing. Independent outer roots remain the
            # authority; no surviving module DB receives an alternate.
            (template / "objects/info/alternates").write_text(
                str(objects.resolve()) + "\n",
            )
            runner(scratch, f"--git-dir={template}", "update-ref", "--no-deref",
                   "HEAD", after)
            runner(scratch, f"--git-dir={template}", "read-tree", "--empty")
            runner(scratch, f"--git-dir={template}", "hash-object", "-w", "-t", "tree",
                   "--stdin", input_text="")
        self.template = template
        if admin.exists() and runner(
            retention, f"--git-dir={admin}", f"--work-tree={retention}",
            "cat-file", "-e", f"{after}^{{commit}}",
            check=False,
        ).returncode:
            runner(retention, f"--git-dir={admin}", f"--work-tree={retention}",
                   "fetch", "--no-tags",
                   "--no-write-fetch-head", "--no-recurse-submodules",
                   str(retention), after)

        def route(directory, *args, **kwargs):
            if directory == path:
                backend = admin if admin.exists() else template
                # Git resolves ancestors of --work-tree even for immutable reads.
                # A nested addition's parent need not exist before admission.
                worktree = path if path.parent.is_dir() else scratch
                return runner(scratch, f"--git-dir={backend}",
                              f"--work-tree={worktree}",
                              *args, **kwargs)
            return runner(directory, *args, **kwargs)

        super().__init__(path, admin, _EMPTY_TREE, after, runner=route,
                         retention=retention, product=product, retained=retained,
                         admitted=admitted, origin=origin)

    @staticmethod
    def _require_attachment(path, admin, runner):
        gitfile = path / ".git"
        if (not gitfile.is_file() or gitfile.is_symlink()
                or Path(runner(path, "rev-parse", "--absolute-git-dir").stdout.strip())
                != admin
                or Path(runner(path, "rev-parse", "--show-toplevel").stdout.strip())
                != path
                or runner(path, "symbolic-ref", "-q", "HEAD",
                          check=False).returncode != 1):
            raise ApplicationHold("foreign added dependency attachment")

    def allowed_heads(self):
        return {self.after} | ({self.reused.before} if self.reused else set())

    @contextmanager
    def _policy_files(self, commit, names):
        admin = self.admin
        try:
            if not admin.exists():
                self.admin = self.template
            with super()._policy_files(commit, names) as files:
                yield files
        finally:
            self.admin = admin

    def _policy_runner(self, root, tree):
        admin = self.admin
        try:
            if not admin.exists():
                self.admin = self.template
            return super()._policy_runner(root, tree)
        finally:
            self.admin = admin

    def _index(self, commit):
        if not (self.path / ".git").exists():
            return commit == _EMPTY_TREE
        return super()._index(commit)

    def _require_live_attributes(self, commit):
        if commit == _EMPTY_TREE and not (self.path / ".git").exists():
            return
        super()._require_live_attributes(commit)

    def apply(self, admitted):
        self.require_identity(admitted)
        if not (self.path / ".git").exists():
            if self.state() != "before":
                raise ApplicationHold("added dependency slot changed")
            if self.reused:
                require_removed_dependency(
                    self.reused.path, self.destination,
                    DependencyIdentity(
                        "", self.reused.before, _EMPTY_TREE, "", "remove",
                    ),
                    runner=self.original_runner,
                )
                self.path.mkdir(parents=True, exist_ok=True)
                configured = Path(self.git(
                    "config", "--path", "--get", "core.worktree",
                ).stdout.strip())
                configured = (configured if configured.is_absolute() else
                              self.destination / configured).resolve()
                if configured not in {self.reused.path, self.path}:
                    raise ApplicationHold(
                        "relocated dependency has foreign worktree config",
                    )
                if configured != self.path:
                    self.git("config", "core.worktree", os.path.relpath(
                        self.path, self.destination,
                    ))
                # Exclusive Gitfile creation never replaces an operator file.
                with (self.path / ".git").open("x") as attachment:
                    attachment.write(
                        f"gitdir: {os.path.relpath(self.destination, self.path)}\n",
                    )
            else:
                if self.destination.exists():
                    raise ApplicationHold(
                        "incomplete added dependency initialization; "
                        "preserve administration and explicit disposition",
                    )
                self.destination.parent.mkdir(parents=True, exist_ok=True)
                self.original_runner(
                    self.retention, "-c", "init.templateDir=", "init",
                    "--separate-git-dir", str(self.destination), str(self.path),
                )
                # init writes an absolute Gitfile even with a relative argument.
                # Relativize only the exact attachment just created under this
                # admitted absent-slot effect, keeping stopped copies coherent.
                with (self.path / ".git").open("r+") as attachment:
                    if attachment.read() != f"gitdir: {self.destination}\n":
                        raise ApplicationHold("new dependency attachment changed")
                    attachment.seek(0)
                    attachment.write(
                        f"gitdir: {os.path.relpath(self.destination, self.path)}\n",
                    )
                    attachment.truncate()
                self.git("config", "core.worktree", os.path.relpath(
                    self.path, self.destination,
                ))
                self.git("config", "remote.origin.url", self.origin)
                self.git("fetch", "--no-tags", "--no-write-fetch-head",
                         "--no-recurse-submodules", str(self.retention), self.after)
                self.git("read-tree", "--empty")
                self.git("update-ref", "--no-deref", "HEAD", self.after)
            self._require_attachment(self.path, self.destination, self.original_runner)
        super().apply(admitted)
