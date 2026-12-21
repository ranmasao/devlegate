# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Exclusive logical custody plus operation-specific native/effect observations.

See docs/resource-identity.md for the reserved-namespace contract. All Git IO
uses the supplied owner capability. SQLite custody effects are separate from
coordinator transitions and never pretend to be atomic with Git.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import TypedDict

from devlegate.checkpoint_formation import Formation
from devlegate.execution_workspace import (
    ExecutionWorkspace,
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
)
from devlegate.git import remote_ref, resolve_ref_commit
from devlegate.runtime_store import (
    ReservedResourceAssignment,
    ResourceAuthorization,
    ResourceSubject,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)
from devlegate.workspace_application import (
    NativeApplication,
    dependency_administrations,
    require_removed_dependency,
)

_OPERATIONS = ("worker",)


class UnprovenResource(ExecutionWorkspaceError):
    """Available independent evidence cannot prove an observation or effect."""

    def __init__(self, reason: str, *, local_proved: bool = False) -> None:
        super().__init__(reason)
        self.local_proved = local_proved


@dataclasses.dataclass(frozen=True)
class ResourceProof:
    ticket_id: str
    execution_id: str
    generation: str
    state: str
    reason: str
    local_state: str = "unproven"
    path: str = ""
    common_dir: str = ""
    local_ref: str = ""


class _ProofIdentity(TypedDict):
    ticket_id: str
    execution_id: str
    generation: str
    path: str
    common_dir: str
    local_ref: str


def _safe_path(path: Path) -> None:
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ExecutionWorkspaceError(f"symlink in resource evidence path: {path}")


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _write_once(path: Path, value: dict[str, object]) -> None:
    """An interrupted exclusive write remains evidence, never a retry target."""
    _safe_path(path)
    descriptor = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
    )
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as stream:
            json.dump(value, stream, sort_keys=True, ensure_ascii=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        _sync_directory(path.parent)


def _read(path: Path, *, max_bytes: int | None = None) -> dict[str, object]:
    _safe_path(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, encoding="ascii") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ExecutionWorkspaceError(f"not a regular evidence file: {path}")
        try:
            if max_bytes is None:
                value = json.load(stream)
            else:
                raw = stream.buffer.read(max_bytes + 1)
                after = os.fstat(stream.fileno())
                if (len(raw) > max_bytes or before.st_size != after.st_size
                        or before.st_mtime_ns != after.st_mtime_ns
                        or before.st_ctime_ns != after.st_ctime_ns):
                    raise ExecutionWorkspaceError(
                        "resource evidence changed or exceeds read limit"
                    )
                value = json.loads(raw.decode("ascii"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ExecutionWorkspaceError(
                f"invalid independent resource evidence at {path}: {error}"
            ) from error
    if not isinstance(value, dict):
        raise ExecutionWorkspaceError(f"invalid resource evidence: {path}")
    return value


def _publish_once(path: Path, value: dict) -> None:
    """Atomically publish complete, exclusive evidence."""
    _safe_path(path)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".pending-") as temp:
        pending = Path(temp) / "record"
        _write_once(pending, value)
        os.link(pending, path, follow_symlinks=False)
        _sync_directory(path.parent)


def _identity(path: Path) -> list[int]:
    _safe_path(path)
    metadata = path.stat()
    return [metadata.st_dev, metadata.st_ino]


def read_only_status_runner(runner):
    """Share the effective-filter gate without requiring generation authority."""
    def conversion_config(repo):
        result = runner(repo, "--no-optional-locks", "config", "--includes",
                        "--null", "--list", check=False)
        if result.returncode:
            raise UnprovenResource("cannot observe Git conversion configuration")
        return result.stdout

    def require_safe_filters(repo, config):
        drivers = set()
        for entry in config.split("\0"):
            key, _, _value = entry.partition("\n")
            if key.startswith("filter.") and key.endswith((".clean", ".process")):
                drivers.add(key[len("filter."):key.rfind(".")])
        if not drivers:
            return
        paths = runner(repo, "--no-optional-locks", "ls-files", "--cached", "-z",
                       check=False)
        if paths.returncode or (paths.stdout and not paths.stdout.endswith("\0")):
            raise UnprovenResource("cannot enumerate Git conversion paths")
        attributes = runner(
            repo, "--no-optional-locks", "check-attr", "-z", "--stdin", "filter",
            input_text=paths.stdout, check=False,
        )
        fields = attributes.stdout.split("\0")
        expected = paths.stdout.split("\0")[:-1]
        if (attributes.returncode or fields[-1] != ""
                or len(fields) != 3 * len(expected) + 1
                or fields[:-1:3] != expected
                or any(name != "filter" for name in fields[1::3])):
            raise UnprovenResource("cannot prove effective Git filter attributes")
        for path, value in zip(expected, fields[2::3], strict=True):
            if value in drivers:
                raise UnprovenResource(
                    "read-only cleanliness proof unsupported with active Git "
                    f"clean/process filter {value!r} on {path!r} in {repo}"
                )

    def observe(repo, *args, **kwargs):
        config = None
        if args[0] == "status":
            config = conversion_config(repo)
            require_safe_filters(repo, config)
            if conversion_config(repo) != config:
                raise UnprovenResource(
                    "Git configuration changed during filter preflight"
                )
            args = (*args, "--ignore-submodules=all")
        result = runner(
            repo, "--no-optional-locks", "-c", "core.fsmonitor=false",
            "-c", "core.untrackedCache=false", *args, **kwargs,
        )
        if config is not None and conversion_config(repo) != config:
            raise UnprovenResource("Git configuration changed during observation")
        if result.returncode and args[0] in {
            "worktree", "rev-parse", "status", "ls-tree", "submodule",
        }:
            raise UnprovenResource(
                f"Git observation unavailable ({args[0]}): {result.stderr.strip()}"
            )
        return result

    return observe


class ResourceBinding:
    """One execution's evidence and permission over its cycle workspace."""

    def __init__(
        self, manager: ExecutionWorkspaceManager, intent: dict[str, object]
    ) -> None:
        self.manager = manager
        self.intent = intent
        token = intent.get("generation")
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token):
            raise ExecutionWorkspaceError("invalid resource generation token")
        strings = (
            "ticket_id", "execution_id", "base", "control", "ticket_blob", "common",
            "path", "ref", "remote",
        )
        if (
            type(intent.get("version")) is not int
            or intent["version"] != 1
            or any(
                not isinstance(intent.get(key), str) or not intent[key]
                for key in strings
            )
            or not isinstance(intent.get("prior_path_exists"), bool)
            or "prior_registration" not in intent
            or not isinstance(intent["prior_registration"], (dict, type(None)))
        ):
            raise ExecutionWorkspaceError(
                "resource creation intent is incomplete or invalid"
            )
        for key in ("base", "control", "ticket_blob", "prior_local"):
            value = intent.get(key)
            if key not in intent or (
                value is not None and (
                    not isinstance(value, str)
                    or not re.fullmatch(r"[0-9a-f]{40}", value)
                )
            ):
                raise ExecutionWorkspaceError(f"resource intent has invalid {key}")
        for key in ("remote_urls", "push_urls"):
            urls = intent.get(key)
            if (
                not isinstance(urls, list) or len(urls) != 1
                or not isinstance(urls[0], str) or not urls[0]
            ):
                raise ExecutionWorkspaceError(
                    "resource intent lacks an exact upstream endpoint"
                )
        if intent["remote_urls"] != intent["push_urls"]:
            raise ExecutionWorkspaceError(
                "resource intent has different upstream endpoints"
            )
        if not all(Path(str(intent[key])).is_absolute() for key in ("path", "common")):
            raise ExecutionWorkspaceError("resource intent paths must be absolute")
        expected_path = manager.root / "work" / manager.ticket_id / token
        expected_ref = f"refs/heads/devlegate/work/{manager.ticket_id}/{token}"
        if intent["path"] != str(expected_path) or intent["ref"] != expected_ref:
            raise ExecutionWorkspaceError("workspace slot is not cycle-unique")
        manager.path = expected_path
        manager.branch = expected_ref.removeprefix("refs/heads/")
        execution_key = hashlib.sha256(intent["execution_id"].encode()).hexdigest()
        self.directory = manager.root / "bindings" / token / execution_key

    @staticmethod
    def store(manager: ExecutionWorkspaceManager) -> SQLiteRuntimeStore:
        """The existing project database beside worktrees/<state-key>."""
        return SQLiteRuntimeStore(manager.root.parent.parent, manager.root.name)

    def authorization(self, *, reserved: bool = False) -> ResourceAuthorization:
        """Project a new plan into resource facts; never persist assignment copies."""
        intent = self.intent
        registration = intent["prior_registration"]
        return ResourceAuthorization(
            generation=intent["generation"], execution_id=intent["execution_id"],
            ticket_id=intent["ticket_id"], effective_base=intent["base"],
            common_dir=intent["common"], worktree_path=intent["path"],
            local_ref=intent["ref"], remote_name=intent["remote"],
            remote_endpoint=intent["remote_urls"][0],
            prior_local=intent["prior_local"],
            prior_path_exists=intent["prior_path_exists"],
            prior_registration=(tuple(registration.items())
                                if registration is not None else None),
            transfer_origin=intent.get("transfer_origin"),
            reservation=(ReservedResourceAssignment(
                intent["control"], intent["ticket_blob"], intent["base"],
            ) if reserved else None),
            installation_attempt=intent.get("installation_attempt"),
            source_execution=intent.get("source_execution"),
            source_checkpoint=intent.get("source_checkpoint"),
        )

    @classmethod
    def from_subject(cls, manager, subject: ResourceSubject) -> ResourceBinding:
        """Ephemeral projection of the single committed authorization."""
        resource, admission = subject.authorization, subject.admission
        assignment = admission or resource.reservation
        if assignment is None:
            raise ExecutionWorkspaceError("resource has no assignment subject")
        intent = {
            "version": 1, "generation": resource.generation,
            "execution_id": resource.execution_id, "ticket_id": resource.ticket_id,
            "base": resource.effective_base,
            "control": (admission.admitted_control if admission
                        else assignment.control),
            "ticket_blob": (admission.admitted_spec_blob if admission
                            else assignment.spec_blob),
            "common": resource.common_dir, "path": resource.worktree_path,
            "ref": resource.local_ref, "remote": resource.remote_name,
            "remote_urls": [resource.remote_endpoint],
            "push_urls": [resource.remote_endpoint],
            "prior_local": resource.prior_local,
            "prior_path_exists": resource.prior_path_exists,
            "prior_registration": (
                dict(resource.prior_registration)
                if resource.prior_registration is not None else None
            ),
        }
        if subject.cycle_id is not None:
            intent["cycle_id"] = subject.cycle_id
        if admission is not None:
            intent["cycle_id"] = admission.cycle_id
            if admission.predecessor_id is not None:
                intent["predecessor_execution"] = admission.predecessor_id
        if resource.transfer_origin is not None:
            intent["transfer_origin"] = resource.transfer_origin
        if resource.installation_attempt is not None:
            intent.update(
                installation_attempt=resource.installation_attempt,
                source_execution=resource.source_execution,
                source_checkpoint=resource.source_checkpoint,
            )
            intent["predecessor_execution"] = resource.source_execution
        if resource.ticket_id != manager.ticket_id:
            raise ExecutionWorkspaceError("resource authorization ticket mismatch")
        manager.path = Path(resource.worktree_path)
        manager.branch = resource.local_ref.removeprefix("refs/heads/")
        return cls(manager, intent)

    @classmethod
    def for_generation(
        cls, manager: ExecutionWorkspaceManager, execution_id: str, generation: str,
    ) -> ResourceBinding:
        """Read one exact authorization without scanning unrelated generations."""
        if (not isinstance(generation, str)
                or not re.fullmatch(r"[0-9a-f]{64}", generation)):
            raise ExecutionWorkspaceError("invalid resource generation token")
        try:
            subject = cls.store(manager).resource_for_execution(execution_id)
            if subject.authorization.generation != generation:
                raise ExecutionWorkspaceError("workspace cycle identity mismatch")
            return cls.from_subject(manager, subject)
        except RuntimeStoreError as error:
            raise ExecutionWorkspaceError(str(error)) from error

    @classmethod
    def for_execution(
        cls, manager: ExecutionWorkspaceManager, execution_id: str
    ) -> ResourceBinding:
        """Locate independently recorded evidence, without inventing old bindings."""
        try:
            return cls.from_subject(
                manager, cls.store(manager).resource_for_execution(execution_id),
            )
        except RuntimeStoreError as error:
            raise ExecutionWorkspaceError(str(error)) from error

    @classmethod
    def plan(
        cls,
        manager: ExecutionWorkspaceManager,
        *,
        execution_id: str,
        base: str,
        control: str,
        ticket_blob: str,
        remote: str,
    ) -> ResourceBinding:
        """Read preconditions only; caller must commit intent before materialize."""
        store = cls.store(manager)
        cycle = store.open_cycle(manager.ticket_id) if store.path.exists() else None
        if cycle is not None:
            subject = store.resource_for_execution(cycle.execution_id)
            binding = cls.from_subject(manager, subject)
            source_head = (binding._expected_head()
                           if subject.authorization.effective_base != base else None)
            # A new execution does not inherit the source's installation identity.
            for key in ("transfer_origin", "installation_attempt", "source_execution",
                        "source_checkpoint"):
                binding.intent.pop(key, None)
            binding.intent.update(
                execution_id=execution_id, base=base, control=control,
                ticket_blob=ticket_blob, predecessor_execution=cycle.execution_id,
            )
            if subject.authorization.effective_base != base:
                binding.intent.update(
                    installation_attempt=secrets.token_hex(32),
                    source_execution=cycle.execution_id,
                    source_checkpoint=source_head,
                )
            return cls(manager, binding.intent)
        token = secrets.token_hex(32)
        manager.branch = f"devlegate/work/{manager.ticket_id}/{token}"
        manager.path = manager.root / "work" / manager.ticket_id / token
        _safe_path(manager.path)
        common = manager._runner(
            manager.repo, "rev-parse", "--path-format=absolute", "--git-common-dir"
        ).stdout.strip()
        local = resolve_ref_commit(
            manager.repo, f"refs/heads/{manager.branch}", runner=manager._runner
        )
        registrations = manager._registrations()
        prior_registration = registrations.get(manager.path.resolve())
        remote_urls = manager._runner(
            manager.repo, "remote", "get-url", "--all", remote
        ).stdout.splitlines()
        push_urls = manager._runner(
            manager.repo, "remote", "get-url", "--push", "--all", remote
        ).stdout.splitlines()
        if len(remote_urls) != 1 or push_urls != remote_urls:
            raise ExecutionWorkspaceError(
                "resource identity requires one exactly observed fetch/push endpoint"
            )
        if remote_ref(manager.repo, remote, f"refs/heads/{manager.branch}",
                      runner=manager._runner) is not None:
            raise UnprovenResource("foreign remote work branch; preserve occupant")
        # Exact prior state is recorded, but it is not permission to adopt it.
        return cls(manager, {
            "version": 1,
            "generation": token,
            "cycle_id": execution_id,
            "ticket_id": manager.ticket_id,
            "execution_id": execution_id,
            "base": base,
            "control": control,
            "ticket_blob": ticket_blob,
            "common": common,
            "path": str(manager.path),
            "ref": f"refs/heads/{manager.branch}",
            "remote": remote,
            "remote_urls": remote_urls,
            "push_urls": push_urls,
            "prior_local": local,
            "prior_path_exists": manager.path.exists(),
            "prior_registration": prior_registration,
        })

    def _effect_directory(self) -> None:
        """Allocate receipt storage only; directory existence grants no authority."""
        self._validate_intent()
        if self.custody()[0] == "released":
            raise UnprovenResource("released generation cannot allocate effect storage")
        _safe_path(self.directory)
        if self.directory.is_dir():
            return
        for parent in (self.manager.root / "bindings", self.directory.parent):
            try:
                parent.mkdir(mode=0o700)
            except FileExistsError:
                if not parent.is_dir():
                    raise ExecutionWorkspaceError(
                        "operation evidence parent is not a directory"
                    )
            else:
                _sync_directory(parent.parent)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        _sync_directory(self.directory.parent)

    def _validate_intent(self) -> None:
        committed = (self.from_subject(self.manager, self.store(self.manager).
                     resource_for_operation(self.intent["installation_attempt"]))
                     if self.intent.get("installation_attempt") else
                     self.for_generation(self.manager, self.intent["execution_id"],
                                         self.intent["generation"]))
        if committed.intent != self.intent:
            raise ExecutionWorkspaceError(
                "resource projection differs from committed authorization"
            )
        manager = self.manager
        if (
            self.intent.get("ticket_id") != manager.ticket_id
            or self.intent.get("path") != str(manager.path)
            or self.intent.get("ref") != f"refs/heads/{manager.branch}"
        ):
            raise ExecutionWorkspaceError(
                "resource intent has mismatched ticket/path/ref"
            )
        common = manager._runner(
            manager.repo, "rev-parse", "--path-format=absolute", "--git-common-dir"
        ).stdout.strip()
        if common != self.intent.get("common"):
            raise ExecutionWorkspaceError(
                "resource intent has mismatched Git common directory"
            )
        for field, options in (
            ("remote_urls", ("--all",)), ("push_urls", ("--push", "--all")),
        ):
            result = manager._runner(
                manager.repo, "remote", "get-url", *options,
                str(self.intent["remote"]), check=False,
            )
            if (
                result.returncode
                or result.stdout.splitlines() != self.intent.get(field)
            ):
                raise ExecutionWorkspaceError(
                    "bound upstream endpoint changed or is missing"
                )

    def creation_pending(self) -> bool:
        """An exact pre-effect claim may settle native preparation effects."""
        return self._pending_preparation() is not None

    def _pending_preparation(self):
        self._validate_intent()
        role, _head = self.custody()
        if role == "current":
            return None
        if role != "preparing":
            raise UnprovenResource(
                "resource generation is no longer current or preparing"
            )
        if (
            self.intent["prior_local"] is not None
            or self.intent["prior_path_exists"]
            or self.intent["prior_registration"] is not None
        ):
            # Observing an existing resource at admission does not authorize
            # adopting it. Fresh preparation requires exclusive creation;
            # predecessor handoff has its own identity and retirement proofs.
            raise ExecutionWorkspaceError(
                "creation is ambiguous or resources are foreign; "
                "exclusive fresh claim required, matching SHA is insufficient"
            )
        return self._classify_preparation()

    def _classify_preparation(self):
        """Observe sufficient native fresh cuts, shared by planning and effects."""
        manager = self.manager
        _safe_path(manager.path)
        if remote_ref(manager.repo, str(self.intent["remote"]),
                      f"refs/heads/{manager.branch}",
                      runner=manager._runner) is not None:
            raise UnprovenResource("foreign remote work branch; preserve occupant")
        registrations = manager._registrations()
        if any(p != manager.path and r.get("branch") == manager.branch
               for p, r in registrations.items()):
            raise UnprovenResource("execution branch is registered elsewhere")
        local = resolve_ref_commit(manager.repo, str(self.intent["ref"]),
                                   runner=manager._runner)
        if manager._runner(manager.repo, "symbolic-ref", "-q", str(self.intent["ref"]),
                           check=False).returncode != 1:
            raise UnprovenResource("preparing execution ref is not direct")
        if local not in {None, self.intent["base"]}:
            raise UnprovenResource("preparing execution ref differs from admitted base")
        workspace = None
        if manager.path in registrations:
            if local is None:
                raise UnprovenResource("creation has conflicting path or registration")
            workspace = self._observe_local(clean=True, preparing=True)
            if workspace.head != self.intent["base"]:
                raise UnprovenResource(
                    "materialized execution differs from admitted base"
                )
        elif manager.path.exists():
            raise UnprovenResource(
                "creation is ambiguous: execution path is not a registered "
                "execution worktree; preserve surviving files"
            )
        return registrations, local, workspace

    def custody(self) -> tuple[str, str | None]:
        try:
            return self.store(self.manager).custody(str(self.intent["generation"]))
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def require_current(self, *, retiring: bool = False) -> None:
        allowed = {"current", "retiring"} if retiring else {"current"}
        if self.custody()[0] not in allowed:
            raise UnprovenResource(
                "resource generation is not the current logical custodian"
            )

    def retire_custody(self, *, settled: bool = False) -> None:
        store = self.store(self.manager)
        try:
            store.retire_custody(str(self.intent["generation"]), settled=settled,
                                 execution_id=self.intent["execution_id"],
                                 expected_revision=store.observe()[1])
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def _settle_custody(self, head: str, revision: str) -> None:
        try:
            self.store(self.manager).settle_custody(
                str(self.intent["generation"]), head,
                expected_revision=revision,
            )
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def installation(self, *, current: bool = False) -> tuple[str | None, bool, bool]:
        try:
            return self.store(self.manager).installation(
                self.intent["installation_attempt"], current=current,
            )
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def _record_installation(self, candidate: str, *, applied: bool,
                             settled: bool = False, application=None) -> None:
        store = self.store(self.manager)
        try:
            store.record_installation(
                self.intent["installation_attempt"], candidate, applied=applied,
                settled=settled, application=application,
                expected_revision=store.observe()[1],
            )
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def _attempts(self) -> list[tuple[int, str, Path]]:
        """Read the immutable, globally ordered operation journal."""
        attempts = []
        for path in self.directory.glob("*-intent.json"):
            operation = path.name.removesuffix("-intent.json").split(".")[0]
            if operation not in _OPERATIONS:
                continue
            intent = _read(path)
            sequence = intent.get("sequence")
            if (
                type(sequence) is not int or sequence < 1
                or intent.get("generation") != self.intent["generation"]
                or intent.get("execution_id") != self.intent["execution_id"]
                or intent.get("operation") != operation
            ):
                raise ExecutionWorkspaceError("invalid operation journal identity")
            attempts.append((sequence, operation, path))
        attempts.sort()
        if [item[0] for item in attempts] != list(range(1, len(attempts) + 1)):
            raise ExecutionWorkspaceError("operation journal has a gap or duplicate")
        seen = set()
        for sequence, operation, path in attempts:
            name = operation if operation not in seen else f"{operation}.{sequence:08d}"
            if path.name != f"{name}-intent.json":
                raise ExecutionWorkspaceError(
                    "operation journal path differs from stage"
                )
            seen.add(operation)
        for path in self.directory.glob("*-receipt.json"):
            operation = path.name.removesuffix("-receipt.json").split(".")[0]
            if operation in _OPERATIONS and not path.with_name(
                path.name.replace("-receipt", "-intent")
            ).exists():
                raise UnprovenResource(
                    f"{operation} outcome is unknown: independent intent missing"
                )
        return attempts

    def _receipt(self, path: Path) -> dict[str, object]:
        intent = _read(path)
        receipt = _read(path.with_name(path.name.replace("-intent", "-receipt")))
        if (
            receipt.get("generation") != self.intent["generation"]
            or any(intent[key] != receipt.get(key) for key in intent)
        ):
            raise ExecutionWorkspaceError("operation evidence has mismatched identity")
        return receipt

    def _require_settled(self) -> Formation | None:
        formation = self.store(self.manager).formation(self.intent["execution_id"])
        if formation is not None and formation.stage != "completed":
            raise UnprovenResource(
                f"aggregate formation {formation.stage}; preserve native files/index; "
                "explicit disposition required", local_proved=True,
            )
        self._require_operations_settled()
        return formation

    def _require_operations_settled(self) -> None:
        for _sequence, operation, path in self._attempts():
            try:
                self._receipt(path)
            except FileNotFoundError as error:
                raise UnprovenResource(
                    f"{operation} effect is uncertain: independent receipt missing",
                    local_proved=True,
                ) from error

    def begin_operation(self, operation: str, details: dict[str, object]) -> str:
        """Reserve a unique stage; never reuse or overwrite an uncertain attempt."""
        self.require_current()
        if operation not in _OPERATIONS:
            raise ValueError("invalid resource operation")
        try:
            latest = self.store(self.manager).open_cycle(self.manager.ticket_id)
        except RuntimeStoreError as error:
            raise ExecutionWorkspaceError(str(error)) from error
        if latest is None or latest.execution_id != self.intent["execution_id"]:
            raise UnprovenResource(
                "implementation operation requires exact latest execution permission"
            )
        self._effect_directory()
        self._require_settled()
        attempts = self._attempts()
        sequence = len(attempts) + 1
        name = operation if not any(item[1] == operation for item in attempts) else (
            f"{operation}.{sequence:08d}"
        )
        if operation == "worker":
            store = self.store(self.manager)
            try:
                store.admit_worker_operation(
                    str(self.intent["execution_id"]),
                    expected_revision=store.observe()[1],
                )
            except RuntimeStoreError as error:
                raise UnprovenResource(str(error)) from error
        _write_once(self.directory / f"{name}-intent.json", {
            **details, "generation": self.intent["generation"],
            "execution_id": self.intent["execution_id"],
            "sequence": sequence, "operation": operation,
        })
        return self.worker_launch_key({
            "execution_id": self.intent["execution_id"],
            "generation": self.intent["generation"], "sequence": sequence,
        })

    def worker_launch_key(self, worker: dict[str, object]) -> str:
        """Name this exact launch, independently of its execution's other tries.

        TODO: use the native attempt's immutable launch_id when the coherent
        owner/reader switch retires this journal; do not retain this derivation.
        """
        if (
            worker.get("execution_id") != self.intent["execution_id"]
            or worker.get("generation") != self.intent["generation"]
            or type(worker.get("sequence")) is not int
            or worker["sequence"] < 1
        ):
            raise ExecutionWorkspaceError("worker launch subject differs from binding")
        return hashlib.sha256(
            f"{worker['execution_id']}:{worker['sequence']}".encode("ascii")
        ).hexdigest()[:32]

    def finish_operation(self, operation: str, details: dict[str, object]) -> None:
        self.require_current()
        if operation not in _OPERATIONS:
            raise ValueError("invalid resource operation")
        try:
            path = [item[2] for item in self._attempts() if item[1] == operation][-1]
            intent = _read(path)
        except IndexError as error:
            raise UnprovenResource(
                f"{operation} outcome is unknown: independent intent missing"
            ) from error
        identity = details.get("identity")
        if operation == "worker" and isinstance(identity, dict):
            if identity.get("execution_id") != self.intent["execution_id"]:
                raise ExecutionWorkspaceError(
                    "worker receipt has wrong execution identity"
                )
        if any(details[key] != intent[key] for key in details.keys() & intent.keys()):
            raise ExecutionWorkspaceError("operation result differs from its intent")
        _write_once(path.with_name(path.name.replace("-intent", "-receipt")), {
            **intent, **details,
        })

    def operation_receipt(self, operation: str) -> dict[str, object]:
        if operation not in _OPERATIONS:
            raise ValueError("invalid resource operation")
        try:
            path = [item[2] for item in self._attempts() if item[1] == operation][-1]
            return self._receipt(path)
        except (FileNotFoundError, IndexError) as error:
            raise UnprovenResource(
                f"{operation} outcome is unknown: independent intent or receipt missing"
            ) from error

    def operation_pending(self, operation: str) -> bool:
        attempts = [item[2] for item in self._attempts() if item[1] == operation]
        return bool(attempts) and not attempts[-1].with_name(
            attempts[-1].name.replace("-intent", "-receipt")
        ).exists()

    def require_pending_operation(self, operation, details):
        self.require_current()
        if not self.operation_pending(operation):
            raise ExecutionWorkspaceError(f"{operation} has no pending intent")
        attempts = self._attempts()
        sequence, name, path = attempts[-1]
        if name != operation or _read(path) != {
            **details, "operation": name, "sequence": sequence,
            "generation": self.intent["generation"],
            "execution_id": self.intent["execution_id"],
        }:
            raise ExecutionWorkspaceError(f"{operation} pending intent differs")
        for _, _, prior in attempts[:-1]:
            self._receipt(prior)

    def require_checkpoint_for_publication(self, head):
        """Candidate creation requires the independently proved clean local root."""
        self.require_current()
        workspace = self.require_local(clean=True)
        if workspace.head != head:
            raise ExecutionWorkspaceError("checkpoint changed before publication")
        return workspace

    def record_worker_retirement(self) -> None:
        """Record the supervisor's observed group retirement before post-worker."""
        self.require_current()
        receipt = self.operation_receipt("worker")
        _write_once(
            self.directory / f"worker-retired.{receipt['sequence']:08d}.json",
            {"generation": self.intent["generation"], "worker": receipt},
        )

    def record_worker_stall(self, evidence: dict) -> None:
        self.require_current()
        receipt = self.operation_receipt("worker")
        _write_once(
            self.directory / f"worker-stall.{receipt['sequence']:08d}.json",
            {"worker": receipt, "evidence": evidence},
        )

    def worker_stall_evidence(self, receipt: dict[str, object]) -> dict:
        try:
            observed = _read(
                self.directory / f"worker-stall.{receipt['sequence']:08d}.json"
            )
        except FileNotFoundError as error:
            raise UnprovenResource("worker stall evidence is missing") from error
        evidence = observed.get("evidence")
        if (
            observed.get("worker") != receipt
            or not isinstance(evidence, dict)
            or evidence.get("reason") != "worker_stalled"
        ):
            raise UnprovenResource("worker stall evidence differs from handoff")
        return evidence

    def require_worker_retirement(self) -> None:
        receipt = self.operation_receipt("worker")
        try:
            observed = _read(
                self.directory / f"worker-retired.{receipt['sequence']:08d}.json"
            )
        except FileNotFoundError as error:
            raise UnprovenResource(
                "worker group retirement is unproven: independent receipt missing",
                local_proved=True,
            ) from error
        if observed != {"generation": self.intent["generation"], "worker": receipt}:
            raise ExecutionWorkspaceError(
                "worker retirement receipt differs from handoff"
            )

    def is_unlaunched_transfer(self) -> bool:
        # Classification only. Callers must also prove the completed install.
        return (
            bool(self.intent.get("transfer_origin"))
            and not self.store(self.manager).worker_admitted(
                str(self.intent["execution_id"]),
            )
            and not any(operation == "worker" for _, operation, _ in self._attempts())
        )

    def require_unlaunched_install(self, checkpoint: str | None = None) -> None:
        """Prove an installed generation never entered the worker launch WAL.

        Historical installations have relinquished the checkout. Use independent
        custody, creation and handoff receipts, not today's mutable branch tip.
        Live callers separately prove the current checkout and ref.
        """
        self._validate_intent()
        self._require_settled()
        if (not self.is_unlaunched_transfer()
                or any(self.directory.glob("worker-retired.*.json"))):
            raise UnprovenResource("installed transfer launch absence is unproved")
        def evidence(path):
            try:
                return _read(path)
            except FileNotFoundError as error:
                raise UnprovenResource(
                    f"installed transfer evidence missing: {path.name}"
                ) from error

        head, applied, settled = self.installation()
        claim = evidence(self.manager.root / "transfers" / (
            f"{self.intent['installation_attempt']}.released.json"
        )).get("claim")
        identity = claim.get("identity") if isinstance(claim, dict) else None
        if (
            not isinstance(identity, dict)
            or not applied
            or not settled
            or not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head)
            or (checkpoint is not None and head != checkpoint)
            or self._expected_head() != head
            or claim.get("head") != head
            or any(identity.get(key) != value for key, value in {
                "ticket": self.intent["ticket_id"],
                "attempt": self.intent["installation_attempt"],
                "source_generation": self.intent["generation"],
                "checkpoint": self.intent["source_checkpoint"],
                "target": self.intent["base"],
            }.items())
        ):
            raise UnprovenResource("installed transfer custody or lineage differs")

    def require_checkpoint_result(
        self, head: str, *, before: str | None = None
    ) -> dict[str, object]:
        """Prove the settled checkpoint outcome instead of inferring it from HEAD."""
        formation = self._require_settled()
        if formation is None:
            raise UnprovenResource(
                "checkpoint outcome is unproven: independent receipt missing",
                local_proved=True,
            )
        if formation.purpose != "review":
            raise UnprovenResource("forced preservation is not a reviewed checkpoint")
        receipt = {"before": formation.start, "after": formation.after}
        if receipt.get("after") != head or (
            before is not None and receipt.get("before") != before
        ):
            raise ExecutionWorkspaceError(
                "checkpoint receipt differs from the reported result"
            )
        return receipt

    def prepare(self) -> ExecutionWorkspace:
        """Settle only effects covered by the committed exclusive fresh claim."""
        preparation = self._pending_preparation()
        if preparation is None:
            return self.require_local(clean=True)
        if self.custody()[0] != "preparing":
            raise UnprovenResource("fresh preparation requires its exclusive claim")
        revision = self.store(self.manager).observe()[1]
        manager = self.manager
        registrations, local, workspace = preparation
        if local is None:
            created = manager._runner(
                manager.repo, "update-ref", "--no-deref",
                str(self.intent["ref"]), str(self.intent["base"]), "", check=False,
            )
            if created.returncode:
                raise ExecutionWorkspaceError(
                    "execution branch creation CAS failed; no existing ref is adopted"
                )
        if manager.path not in registrations:
            manager.path.parent.mkdir(parents=True, exist_ok=True)
            manager._runner(manager.repo, "worktree", "add", str(manager.path),
                            manager.branch)
            manager._prepare_submodules(manager.path)
        # A restarted partial checkout is observed, never reset or rematerialized.
        if workspace is None:
            workspace = self._observe_local(clean=True, preparing=True)
        if workspace.head != self.intent["base"]:
            raise UnprovenResource("materialized execution differs from admitted base")
        self._settle_custody(workspace.head, revision)
        return workspace

    def install_transfer(
        self, predecessor: ResourceBinding, previous_base: str, checkpoint: str,
        candidate: str, *, require_current, require_source_retirement=None,
    ) -> ExecutionWorkspace:
        """Conditionally apply exact C in the already-owned cycle checkout.

        Admission binds materialization policy under logical cycle custody.
        Current native registration is reobserved; a partial effect holds in place.
        """
        if (self.intent.get("source_execution") != predecessor.intent["execution_id"]
                or self.intent["generation"] != predecessor.intent["generation"]):
            raise ExecutionWorkspaceError("transfer resource predecessor differs")
        self._validate_intent()
        (require_source_retirement or predecessor.require_worker_retirement)()
        manager = self.manager
        ref = str(self.intent["ref"])
        self.require_current()
        admitted_candidate, applied, settled = self.installation(current=True)
        if settled:
            workspace = self.require_local(clean=True)
            if workspace.head != candidate or admitted_candidate != candidate:
                raise UnprovenResource("installed transfer candidate differs")
            return workspace
        if admitted_candidate is not None and admitted_candidate != candidate:
            raise ExecutionWorkspaceError("candidate installation identity differs")
        # On reopen HEAD may still be H while the real index/files are already C.
        # Validate custody/topology/dependencies without interpreting status as
        # proof of either native application cut.
        if admitted_candidate is None:
            workspace = predecessor.require_local(clean=True)
        else:
            self._validate_local_identity()
        application = NativeApplication(manager.path, self._admin(), checkpoint,
                                        candidate, runner=manager._runner,
                                        retention=manager.repo,
                                        origin=self.intent["remote_urls"][0],
                                        admitted=(self.store(manager).installation_application(
                                            self.intent["installation_attempt"],
                                        ) if admitted_candidate is not None else None))
        if admitted_candidate is not None:
            workspace = self._observe_local(clean=False, application=application,
                                             identity_checked=True)
        current = resolve_ref_commit(manager.repo, ref, runner=manager._runner)
        if manager._runner(manager.repo, "symbolic-ref", "-q", ref,
                           check=False).returncode != 1:
            raise ExecutionWorkspaceError("rework branch is not a direct ref")
        if current not in {checkpoint, candidate} or workspace.head != current:
            raise UnprovenResource("transfer conditional ref has foreign/unknown value")
        with application.observe_policies():
            return self._apply_transfer(
                application, candidate, checkpoint, current, admitted_candidate,
                applied, require_current,
            )

    def _apply_transfer(
        self, application, candidate, checkpoint, current, admitted_candidate,
        applied, require_current,
    ) -> ExecutionWorkspace:
        """Apply under the caller's uninterrupted owner/policy observation scope."""
        manager = self.manager
        ref = str(self.intent["ref"])
        if admitted_candidate is None:
            admitted = application.identity()
            if current != checkpoint or application.state() not in {"before", "after"}:
                raise UnprovenResource("reviewed source changed before install")
            require_current()
            self._record_installation(candidate, applied=False, application=admitted)
        else:
            admitted = self.store(manager).installation_application(
                self.intent["installation_attempt"],
            )
        application.require_identity(admitted)
        state = application.state()
        if state != "after":
            if applied or current != checkpoint:
                raise UnprovenResource(
                    "admitted native result changed; preserve actual files/index"
                )
            if admitted_candidate is not None:
                require_current()
            application.apply(admitted)
        # Complete native index/raw material is independently observable even
        # when the read-tree acknowledgement or this SQL acknowledgement is lost.
        if not applied:
            self._record_installation(candidate, applied=True)
        if current != candidate:
            require_current()
            manager._runner(manager.repo, "update-ref", "--no-deref", ref,
                            candidate, checkpoint)
        application.require_identity(admitted)
        if application.state() != "after":
            raise UnprovenResource("native installation postcondition changed")
        workspace = self._observe_local(clean=True)
        if workspace.head != candidate:
            raise UnprovenResource("installed transfer checkpoint differs")
        self._record_installation(candidate, applied=True, settled=True)
        return workspace

    def prepare_handoff(
        self, predecessor: ResourceBinding, *, clean: bool = False,
        require_retirement=None, checkpoint: str | None = None,
    ) -> ExecutionWorkspace:
        """Validate continuation policy without changing workspace authority."""
        self._validate_intent()
        self._validate_handoff_predecessor(predecessor)
        if checkpoint is not None and predecessor._expected_head() != checkpoint:
            raise ExecutionWorkspaceError("reviewed resource checkpoint differs")
        self.require_current()
        if require_retirement is None:
            predecessor.require_worker_retirement()
        else:
            require_retirement(predecessor)
        workspace = predecessor.require_local(clean=clean)
        return dataclasses.replace(workspace, base_head=str(self.intent["base"]))

    def is_unlaunched_handoff(self) -> bool:
        # Classification only; require_unlaunched_handoff proves the lineage.
        return (
            not self.intent.get("transfer_origin")
            and self.custody()[0] in {"current", "retiring", "released"}
            and self.custody()[1] is not None
            and not self.store(self.manager).worker_admitted(
                self.intent["execution_id"],
            )
            and not any(name == "worker" for _, name, _ in self._attempts())
        )

    def require_unlaunched_handoff(self, checkpoint: str) -> None:
        """Prove logical/fresh materialization never admitted a worker launch.

        This is for forward-drift supersession, not a worker retirement receipt.
        Physical installations keep their independent installation proof.
        """
        self._validate_intent()
        self._require_settled()
        if (not self.is_unlaunched_handoff()
                or self._expected_head() != checkpoint):
            raise UnprovenResource("unlaunched logical handoff is unproven")
        previous = self.intent.get("predecessor_execution")
        if previous is not None:
            source = self.for_execution(self.manager, previous)
            self._validate_handoff_predecessor(source)
            source.require_worker_retirement()
            if (source._expected_head() != checkpoint
                    or source.intent["base"] != self.intent["base"]):
                raise UnprovenResource("logical handoff source differs")
        elif (checkpoint != self.intent["base"]
                or self.intent["prior_local"] is not None
                or self.intent["prior_path_exists"]
                or self.intent["prior_registration"] is not None):
            raise UnprovenResource("unlaunched fresh materialization differs")

    def _validate_handoff_predecessor(self, predecessor: ResourceBinding) -> None:
        predecessor._validate_intent()
        if (
            self.intent.get("predecessor_execution")
            != predecessor.intent["execution_id"]
            or self.intent["execution_id"] == predecessor.intent["execution_id"]
            or self.intent["generation"] != predecessor.intent["generation"]
            or any(
                self.intent[key] != predecessor.intent[key]
                for key in (
                    "ticket_id", "common", "path", "ref", "remote",
                    "remote_urls", "push_urls",
                )
            )
        ):
            raise ExecutionWorkspaceError(
                "logical handoff predecessor identity differs"
            )

    def _admin(self) -> Path:
        result = self.manager._runner(
            self.manager.path, "rev-parse", "--absolute-git-dir", check=False
        )
        if result.returncode or not result.stdout.strip():
            raise UnprovenResource(
                "cannot observe execution Git administrative directory"
            )
        admin = Path(result.stdout.strip())
        _safe_path(admin)
        return admin

    def require_local(
        self, *, clean: bool, read_only: bool = False, dirty_submodules: bool = False
    ) -> ExecutionWorkspace:
        workspace = self._observe_local(
            clean=clean, read_only=read_only, dirty_submodules=dirty_submodules,
        )
        formation = self._require_settled()
        expected = self._head_for_formation(formation)
        if workspace.head != expected:
            raise ExecutionWorkspaceError(
                "local execution ref differs from independent generation receipt"
            )
        return workspace

    def observe_disposition(self, *, application_attempt: str | None = None
                            ) -> ExecutionWorkspace:
        """Observe an exact retired native cut for explicit RESET only.

        This grants no formation/retry/publication permission. The reset owner
        journals the observed head before removal; uncertain commit admission is
        never cleared or reused by a successor execution.
        """
        formation = self.store(self.manager).formation(self.intent["execution_id"])
        if formation is not None:
            self.require_worker_retirement()
        self._require_operations_settled()
        dependencies = ()
        pending = None
        if application_attempt is not None:
            pending = self.store(self.manager).pending_application(
                self.intent["generation"],
            )
            if (pending is None or pending.attempt != application_attempt
                    or pending.source_execution != self.intent["execution_id"]
                    or pending.checkpoint != self._head_for_formation(formation)):
                raise UnprovenResource("reset application slot/source/ref changed")
            dependencies = self.store(self.manager).installation_application(
                application_attempt,
            ).dependencies
        workspace = self._observe_local(
            clean=False, read_only=True, dirty_submodules=True,
            dependency_paths=tuple(fact.path for fact in dependencies),
        )
        if application_attempt is not None:
            if workspace.head not in {pending.checkpoint, pending.candidate}:
                raise UnprovenResource("reset application slot/source/ref changed")
            observe = read_only_status_runner(self.manager._runner)
            verifier = ExecutionWorkspaceManager(
                self.manager.repo, self.manager.root, self.manager.ticket_id,
                runner=observe,
            )
            administrations = dependency_administrations(
                self.manager.path, self._admin(), pending.checkpoint, dependencies,
                runner=observe, target=pending.candidate,
            )
            for fact in dependencies:
                nested = self.manager.path / fact.path
                _safe_path(nested / ".git")
                peers = [other for other in dependencies if other.path != fact.path
                         and administrations[other.path] == administrations[fact.path]]
                occupied = (nested.exists()
                            and (not nested.is_dir() or any(nested.iterdir())))
                if fact.effect == "add" and not (nested / ".git").exists():
                    if occupied or administrations[fact.path].exists() and not peers:
                        raise UnprovenResource(
                            "reset added dependency slot is occupied",
                        )
                    continue
                if fact.effect == "remove" and not (nested / ".git").exists():
                    relocated = next((other for other in peers
                                      if other.effect == "add" and (
                                          self.manager.path / other.path / ".git"
                                      ).is_file()), None)
                    if relocated is not None:
                        if occupied:
                            raise UnprovenResource("reset relocated source is occupied")
                        continue  # The added slot independently proves this same admin.
                    require_removed_dependency(nested, administrations[fact.path],
                                               fact, runner=observe)
                    continue
                root = observe(
                    nested, "rev-parse", "--show-toplevel",
                ).stdout.strip()
                head = observe(
                    nested, "rev-parse", "HEAD",
                ).stdout.strip()
                actual_admin = Path(observe(
                    nested, "rev-parse", "--absolute-git-dir",
                ).stdout.strip())
                allowed_heads = {fact.before, fact.after} | {
                    other.before for other in peers if other.effect == "remove"
                }
                if (Path(root) != nested or head not in allowed_heads
                        or actual_admin != administrations[fact.path]
                        or observe(nested, "symbolic-ref", "-q", "HEAD",
                                   check=False).returncode != 1):
                    raise UnprovenResource("reset dependency slot/ref changed")
                verifier._verify_submodules(
                    nested, clean=False,
                    exclude=tuple(other.path.removeprefix(fact.path + "/")
                                  for other in dependencies
                                  if other.path.startswith(fact.path + "/")),
                )
            store = self.store(self.manager)
            target = self.from_subject(
                self.manager, store.resource_for_operation(application_attempt),
            )
            if ((store.find_execution(pending.execution_id) is not None
                 and store.worker_admitted(pending.execution_id))
                    or any(name == "worker" for _, name, _ in target._attempts())):
                raise UnprovenResource(
                    "reset application target worker absence is unproved"
                )
            if self.is_unlaunched_transfer():
                self.require_unlaunched_install(pending.checkpoint)
            else:
                self.require_worker_retirement()
            # Explicit RESET may discard the sampled H/C native cut, including
            # partial index/files. It does not settle it or permit another launch.
            return workspace
        if formation is None or formation.stage == "completed":
            if workspace.head != self._head_for_formation(formation):
                raise UnprovenResource(
                    "disposition source differs from settled evidence"
                )
            return workspace
        start = self.operation_receipt("worker").get("start")
        if formation.start != start or formation.base != self.intent["base"]:
            raise UnprovenResource(
                "disposition formation differs from worker admission"
            )
        allowed = {formation.start}
        if formation.target is not None:
            allowed.add(formation.target)
        if formation.after is not None:
            allowed = {formation.after}
        if workspace.head not in allowed:
            # A commit whose return or final observation was lost can be disposed
            # only if the exact admitted source, message and single parent identify
            # its native cut. A durable return alone grants no extra authority.
            git = self.manager._runner
            if (formation.stage not in {"commit-admitted", "returned"}
                    or git(workspace.path, "show", "-s", "--format=%P",
                           workspace.head).stdout.strip() != formation.base
                    or git(workspace.path, "show", "-s", "--format=%B",
                           workspace.head).stdout.rstrip("\n")
                    != formation.message.rstrip("\n")
                    or git(workspace.path, "rev-parse", "HEAD^{tree}").stdout.strip()
                    != formation.source_tree):
                raise UnprovenResource(
                    "uncertain formation has foreign or unattributable HEAD; "
                    "preserve source"
                )
        return workspace

    def _expected_head(self) -> object:
        formation = self.store(self.manager).formation(self.intent["execution_id"])
        return self._head_for_formation(formation)

    def _head_for_formation(self, formation: Formation | None) -> object:
        if formation is not None:
            if formation.stage != "completed":
                raise UnprovenResource("aggregate formation is unsettled")
            return formation.after
        if self.intent.get("installation_attempt"):
            candidate, _applied, settled = self.installation()
            if candidate is not None and settled:
                return candidate
            return self.intent["source_checkpoint"]
        sources = self.store(self.manager).workspace_head_sources(
            self.intent["execution_id"],
        )
        for execution, installed_head in sources:
            formation = self.store(self.manager).formation(execution)
            if formation is not None:
                if formation.stage != "completed":
                    raise UnprovenResource("prior aggregate formation is unsettled")
                return formation.after
            if installed_head is not None:
                return installed_head
        expected = self.custody()[1]
        if expected is None:
            raise UnprovenResource("resource materialization has not settled")
        return expected

    def require_ref(self, expected: str) -> None:
        """Reobserve the local ref independently when ordinary cleanup lost a path."""
        self._validate_intent()
        self.require_current(retiring=True)
        self._require_settled()
        if expected != self._expected_head():
            raise ExecutionWorkspaceError(
                "retirement checkpoint differs from custody effect"
            )
        current = resolve_ref_commit(
            self.manager.repo, str(self.intent["ref"]), runner=self.manager._runner
        )
        if current is None:
            return
        if current != expected:
            raise ExecutionWorkspaceError(
                "local execution ref differs from independent generation receipt"
            )
        symbolic = self.manager._runner(
            self.manager.repo, "symbolic-ref", "--quiet", str(self.intent["ref"]),
            check=False,
        )
        if symbolic.returncode != 1:
            raise ExecutionWorkspaceError(
                "bound local execution ref is not a direct ref"
            )

    def _validate_local_identity(self, *, preparing: bool = False) -> Path:
        """Validate current logical custody and native administration/locks."""
        self._validate_intent()
        if preparing:
            if self.custody()[0] != "preparing":
                raise UnprovenResource(
                    "resource preparation claim is no longer pending"
                )
        else:
            self.require_current(retiring=True)
        admin = self._admin()
        _safe_path(admin / "gitdir")
        if Path((admin / "gitdir").read_text().strip()) != self.manager.path / ".git":
            raise UnprovenResource("worktree reverse registration differs")
        common_target = Path((admin / "commondir").read_text().strip())
        if not common_target.is_absolute():
            common_target = admin / common_target
        _safe_path(common_target)
        if common_target.resolve() != Path(str(self.intent["common"])):
            raise ExecutionWorkspaceError("worktree Git common directory differs")
        common = Path(str(self.intent["common"]))
        for lock in (
            admin / "index.lock", admin / "HEAD.lock", common / "packed-refs.lock",
            common / "config.lock", common / f"{self.intent['ref']}.lock",
        ):
            _safe_path(lock)
            if lock.exists():
                raise ExecutionWorkspaceError(
                    f"execution Git resource is locked: {lock}"
                )
        return admin

    def _observe_local(
        self, *, clean: bool, read_only: bool = False, dirty_submodules: bool = False,
        preparing: bool = False, application=None, dependency_paths=(),
        identity_checked: bool = False,
    ) -> ExecutionWorkspace:
        """Identity gate in addition to existing operation-specific authority."""
        if not identity_checked:
            self._validate_local_identity(preparing=preparing)

        def observe(repo: Path, *args: str, **kwargs):
            result = self.manager._runner(
                repo, "--no-optional-locks", "-c", "core.fsmonitor=false",
                "-c", "core.untrackedCache=false", *args, **kwargs,
            )
            if result.returncode and args[0] in {
                "worktree", "rev-parse", "status", "ls-tree", "submodule",
            }:
                raise UnprovenResource(
                    f"Git observation unavailable ({args[0]}): {result.stderr.strip()}"
                )
            return result

        if read_only:
            observe = read_only_status_runner(self.manager._runner)
        manager = ExecutionWorkspaceManager(
            self.manager.repo, self.manager.root, self.manager.ticket_id,
            runner=observe,
        )
        manager.path = self.manager.path
        manager.branch = self.manager.branch
        _safe_path(manager.path)
        registrations = manager._registrations()
        if any(p != manager.path and r.get("branch") == manager.branch
               for p, r in registrations.items()):
            raise UnprovenResource("execution branch is registered elsewhere")
        registration = registrations.get(manager.path.resolve())
        if (
            registration is None
            or "locked" in registration
            or "prunable" in registration
        ):
            raise ExecutionWorkspaceError(
                "execution registration is missing, locked or prunable"
            )
        if registration.get("path") != str(manager.path):
            raise ExecutionWorkspaceError(
                "registered worktree path differs from binding"
            )
        workspace = manager._validate_existing(registration, str(self.intent["base"]))
        # Native checkout validation just completed under the same owner, with
        # no intervening effect or returned worker authority. The independent
        # verify_submodules entry point would repeat that superproject proof.
        manager._verify_submodules(
            workspace.path, clean=not dirty_submodules,
            exclude=(dependency_paths if application is None
                     else application.dependencies),
        )
        if clean and workspace.dirty:
            raise ExecutionWorkspaceError("execution worktree is dirty")
        return workspace

    def prove(
        self, *, clean: bool = True,
        read_only: bool = True, worker_retired: bool = False,
    ) -> ResourceProof:
        """Strictly read-only snapshot for reset previews; no fetch or state writes."""
        values: _ProofIdentity = {
            "ticket_id": str(self.intent.get("ticket_id", "")),
            "execution_id": str(self.intent.get("execution_id", "")),
            "generation": str(self.intent["generation"]),
            "path": str(self.intent["path"]),
            "common_dir": str(self.intent["common"]),
            "local_ref": str(self.intent["ref"]),
        }
        try:
            self.require_local(clean=clean, read_only=read_only)
            if worker_retired:
                self.require_worker_retirement()
        except UnprovenResource as error:
            return ResourceProof(
                **values, state="unproven",
                local_state="proved" if error.local_proved else "unproven",
                reason=str(error),
            )
        except FileNotFoundError as error:
            return ResourceProof(
                **values, state="unproven",
                reason=f"missing evidence: {error.filename}",
            )
        except (OSError, subprocess.SubprocessError) as error:
            return ResourceProof(
                **values, state="unproven",
                reason=f"local observation unavailable: {error}",
            )
        except (ExecutionWorkspaceError, ValueError) as error:
            return ResourceProof(
                **values, state="conflict", local_state="conflict", reason=str(error),
            )
        return ResourceProof(
            **values, state="proved", local_state="proved",
            reason="current logical custody and exact local effect observed",
        )
