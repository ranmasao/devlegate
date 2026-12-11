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
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import TypedDict

from devlegate.execution_workspace import (
    ExecutionWorkspace,
    ExecutionWorkspaceError,
    ExecutionWorkspaceManager,
)
from devlegate.git import GitObservationError, GitRunner, remote_ref, resolve_ref_commit
from devlegate.runtime_store import (
    ReservedResourceAssignment,
    ResourceAuthorization,
    ResourceSubject,
    RuntimeStoreError,
    SQLiteRuntimeStore,
)

_OPERATIONS = (
    "worker", "checkpoint", "publication",
    "predecessor-publication",
    "force-checkpoint",
)
_HISTORICAL_OPERATIONS = (
    "rewrite", "rollback", "rewrite-publication",
)
_JOURNAL_OPERATIONS = _OPERATIONS + _HISTORICAL_OPERATIONS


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
    upstream_state: str = "unproven"
    upstream_observed: str | None = None
    upstream_exact: bool = False
    path: str = ""
    common_dir: str = ""
    local_ref: str = ""
    upstream_ref: str = ""


class _ProofIdentity(TypedDict):
    ticket_id: str
    execution_id: str
    generation: str
    path: str
    common_dir: str
    local_ref: str
    upstream_ref: str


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
    """One logical authorization and independent effect evidence per generation."""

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
            "path", "ref", "remote", "remote_ref",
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
        for key in ("base", "control", "ticket_blob", "prior_local", "prior_remote"):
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
        self.directory = manager.root / "bindings" / token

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
            remote_endpoint=intent["remote_urls"][0], upstream_ref=intent["remote_ref"],
            prior_local=intent["prior_local"], prior_upstream=intent["prior_remote"],
            prior_path_exists=intent["prior_path_exists"],
            prior_registration=(tuple(registration.items())
                                if registration is not None else None),
            predecessor_generation=intent.get("predecessor_generation"),
            transfer_origin=intent.get("transfer_origin"),
            reservation=(ReservedResourceAssignment(
                intent["control"], intent["ticket_blob"], intent["base"],
            ) if reserved else None),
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
            "remote_ref": resource.upstream_ref,
            "prior_local": resource.prior_local,
            "prior_remote": resource.prior_upstream,
            "prior_path_exists": resource.prior_path_exists,
            "prior_registration": (
                dict(resource.prior_registration)
                if resource.prior_registration is not None else None
            ),
        }
        if resource.predecessor_generation is not None:
            predecessor = cls.store(manager).resource_for_generation(
                resource.predecessor_generation,
            ).authorization
            intent["predecessor_generation"] = predecessor.generation
            if resource.transfer_origin is None:
                intent["predecessor_execution"] = predecessor.execution_id
        if resource.transfer_origin is not None:
            intent["transfer_origin"] = resource.transfer_origin
        if resource.ticket_id != manager.ticket_id:
            raise ExecutionWorkspaceError("resource authorization ticket mismatch")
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
            subject = cls.store(manager).resource_for_generation(generation)
            if subject.authorization.execution_id != execution_id:
                raise ExecutionWorkspaceError("generation execution identity mismatch")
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
        remote_head: str | None,
    ) -> ResourceBinding:
        """Read preconditions only; caller must commit intent before materialize."""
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
        # Exact prior state is recorded, but it is not permission to adopt it.
        return cls(manager, {
            "version": 1,
            "generation": secrets.token_hex(32),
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
            "remote_ref": f"refs/heads/{manager.branch}",
            "prior_local": local,
            "prior_remote": remote_head,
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
        self.directory.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        _sync_directory(self.directory.parent.parent)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        _sync_directory(self.directory.parent)

    def _validate_intent(self) -> None:
        committed = self.for_generation(
            self.manager, self.intent["execution_id"], self.intent["generation"],
        )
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
        if role not in {"preparing", "pending"}:
            raise UnprovenResource(
                "resource generation is no longer current or preparing"
            )
        if not self.intent.get("predecessor_generation") and (
            self.intent["prior_local"] is not None
            or self.intent["prior_remote"] is not None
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
        if not self.intent.get("predecessor_generation"):
            return self._classify_preparation()
        return {}, None

    def _classify_preparation(self):
        """Observe sufficient native fresh cuts, shared by planning and effects."""
        manager = self.manager
        _safe_path(manager.path)
        upstream = remote_ref(
            manager.repo, str(self.intent["remote"]), str(self.intent["remote_ref"]),
            runner=manager._runner,
        )
        if upstream != self.intent["prior_remote"]:
            raise UnprovenResource("upstream ref changed before resource creation")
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
        if manager.path in registrations:
            if local is None:
                raise UnprovenResource("creation has conflicting path or registration")
            workspace = self._observe_local(clean=True, preparing=True)
            if workspace.head != self.intent["base"]:
                raise UnprovenResource("materialized execution differs from admitted base")
        elif manager.path.exists():
            raise UnprovenResource(
                "creation is ambiguous: execution path is not a registered "
                "execution worktree; preserve surviving files"
            )
        return registrations, local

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
                                 expected_revision=store.observe()[1])
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def _settle_custody(self, head: str, revision: str) -> None:
        try:
            self.store(self.manager).settle_custody(
                str(self.intent["generation"]), head,
                predecessor=self.intent.get("predecessor_generation"),
                expected_revision=revision,
            )
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def installation(self) -> tuple[str | None, bool]:
        return self.store(self.manager).installation(str(self.intent["generation"]))

    def _record_installation(self, candidate: str, *, retired: bool) -> None:
        store = self.store(self.manager)
        try:
            store.record_installation(
                str(self.intent["generation"]), candidate, retired=retired,
                expected_revision=store.observe()[1],
            )
        except RuntimeStoreError as error:
            raise UnprovenResource(str(error)) from error

    def _attempts(self) -> list[tuple[int, str, Path]]:
        """Read the immutable, globally ordered operation journal."""
        attempts = []
        for path in self.directory.glob("*-intent.json"):
            operation = path.name.removesuffix("-intent.json").split(".")[0]
            if operation not in _JOURNAL_OPERATIONS:
                continue
            intent = _read(path)
            sequence = intent.get("sequence")
            if (
                type(sequence) is not int or sequence < 1
                or intent.get("generation") != self.intent["generation"]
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
            if operation in _JOURNAL_OPERATIONS and not path.with_name(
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

    def _require_settled(self) -> None:
        for _sequence, operation, path in self._attempts():
            try:
                self._receipt(path)
            except FileNotFoundError as error:
                raise UnprovenResource(
                    f"{operation} effect is uncertain: independent receipt missing",
                    local_proved=True,
                ) from error

    def begin_operation(self, operation: str, details: dict[str, object]) -> None:
        """Reserve a unique stage; never reuse or overwrite an uncertain attempt."""
        self.require_current()
        if operation not in _OPERATIONS:
            raise ValueError("invalid resource operation")
        if operation != "predecessor-publication":
            try:
                subject = self.store(self.manager).resource_for_execution(
                    self.intent["execution_id"],
                )
            except RuntimeStoreError as error:
                raise ExecutionWorkspaceError(str(error)) from error
            if subject.admission is None:
                raise UnprovenResource(
                    "implementation operation requires actual execution admission"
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
                    str(self.intent["generation"]),
                    expected_revision=store.observe()[1],
                )
            except RuntimeStoreError as error:
                raise UnprovenResource(str(error)) from error
        writer = (_publish_once if operation == "predecessor-publication"
                  else _write_once)
        writer(self.directory / f"{name}-intent.json", {
            **details, "generation": self.intent["generation"],
            "sequence": sequence, "operation": operation,
        })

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
        if operation in {"checkpoint", "force-checkpoint"}:
            workspace = self._observe_local(clean=True)
            if workspace.head != details.get("after"):
                raise ExecutionWorkspaceError(
                    "local ref changed before operation receipt"
                )
        if any(details[key] != intent[key] for key in details.keys() & intent.keys()):
            raise ExecutionWorkspaceError("operation result differs from its intent")
        writer = (_publish_once if operation == "predecessor-publication"
                  else _write_once)
        writer(path.with_name(path.name.replace("-intent", "-receipt")), {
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
        }:
            raise ExecutionWorkspaceError(f"{operation} pending intent differs")
        for _, _, prior in attempts[:-1]:
            self._receipt(prior)

    def require_checkpoint_for_publication(self, head):
        """A pending upstream effect does not relax the independent local proof."""
        self.require_current()
        if self.operation_pending("publication"):
            workspace = self._observe_local(clean=True)
            if workspace.head != head or self._expected_head() != head:
                raise ExecutionWorkspaceError("checkpoint changed during publication")
            return workspace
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
                str(self.intent["generation"]),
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

        role, installed = self.custody()
        head, retired = self.installation()
        predecessor = self.intent.get("predecessor_generation")
        if not isinstance(predecessor, str) or not re.fullmatch(
            r"[0-9a-f]{64}", predecessor,
        ) or predecessor != self.intent.get("predecessor_generation"):
            raise UnprovenResource("installed transfer predecessor is unproved")
        prior = self.from_subject(
            self.manager, self.store(self.manager).resource_for_generation(predecessor),
        )
        prior._validate_intent()
        prior_remote = prior.latest_remote(prior.intent["prior_remote"])
        claim = evidence(self.manager.root / "transfers" / (
            f"{self.intent['generation']}.released.json"
        )).get("claim")
        identity = claim.get("identity") if isinstance(claim, dict) else None
        if (
            not isinstance(identity, dict)
            or prior.intent["generation"] != predecessor
            or not retired
            or self.intent["prior_local"] not in {None, prior._expected_head()}
            or (self.intent["prior_local"] is None
                and prior._expected_head() != prior.intent["base"])
            or self.intent["prior_remote"] != prior_remote
            or not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head)
            or (checkpoint is not None and head != checkpoint)
            or self._expected_head() != head
            or role not in {"current", "retiring", "released"}
            or installed != head
            or claim.get("head") != head
            or any(identity.get(key) != value for key, value in {
                "ticket": self.intent["ticket_id"],
                "attempt": self.intent["generation"],
                "source_generation": predecessor, "original_base": prior.intent["base"],
                "checkpoint": prior._expected_head(), "target": self.intent["base"],
            }.items())
        ):
            raise UnprovenResource("installed transfer custody or lineage differs")

    def require_checkpoint_result(
        self, head: str, *, before: str | None = None
    ) -> dict[str, object]:
        """Prove the settled checkpoint outcome instead of inferring it from HEAD."""
        attempts = self._attempts()
        if self.operation_pending("publication"):
            for _sequence, _operation, path in attempts[:-1]:
                self._receipt(path)
        else:
            self._require_settled()
        results = [
            self._receipt(path)
            for _sequence, operation, path in attempts
            if operation in {"checkpoint", "force-checkpoint", "rewrite", "rollback"}
        ]
        if not results:
            raise UnprovenResource(
                "checkpoint outcome is unproven: independent receipt missing",
                local_proved=True,
            )
        receipt = results[-1]
        if receipt.get("after") != head or (
            before is not None and receipt.get("before") != before
        ):
            raise ExecutionWorkspaceError(
                "checkpoint receipt differs from the reported result"
            )
        return receipt

    def latest_remote(self, initial: str | None) -> str | None:
        self._require_settled()
        for _sequence, operation, path in reversed(self._attempts()):
            if operation in {
                "publication", "predecessor-publication", "rewrite-publication",
            }:
                value = self._receipt(path).get("after")
                if not isinstance(value, str):
                    raise ExecutionWorkspaceError(
                        "invalid independent publication receipt"
                    )
                return value
        return initial

    def abandonment_remote_authority(self) -> str | None:
        """Current operational authority, not absolute historical ABA continuity."""
        return self._remote_authority(allow_pending_publication=False)

    def require_publication_predecessor(self, predecessor: str | None) -> None:
        """Prove the admitted remote position before any publication effect."""
        self.require_current()
        self.require_worker_retirement()
        if self._remote_authority(allow_pending_publication=True) != predecessor:
            raise ExecutionWorkspaceError("publication predecessor is unproven")

    def _remote_authority(
        self, *, allow_pending_publication: bool
    ) -> str | None:
        self._validate_intent()
        self.require_current(retiring=True)
        attempts = self._attempts()
        if self.is_unlaunched_transfer():
            self.require_unlaunched_install()
        else:
            self.require_worker_retirement()
            if self.operation_pending("publication"):
                for _sequence, _operation, path in attempts[:-1]:
                    self._receipt(path)
            else:
                self._require_settled()
        current = self.intent["prior_remote"]
        attempts = self._attempts()
        for index, (_sequence, operation, path) in enumerate(attempts):
            receipt_path = path.with_name(path.name.replace("-intent", "-receipt"))
            if not receipt_path.exists():
                if (
                    allow_pending_publication
                    and operation == "publication"
                    and index == len(attempts) - 1
                ):
                    pending = _read(path)
                    if pending.get("before") != current:
                        raise ExecutionWorkspaceError(
                            "pending publication predecessor differs"
                        )
                    break
                raise UnprovenResource(
                    f"{operation} outcome is unknown: independent receipt missing",
                    local_proved=True,
                )
            if operation in {
                "publication", "predecessor-publication", "rewrite-publication",
            }:
                receipt = self._receipt(path)
                if receipt.get("before") != current or not isinstance(
                    receipt.get("after"), str
                ):
                    raise ExecutionWorkspaceError("remote publication chain differs")
                current = receipt["after"]
        return current

    def prepare(self, *, remote_head: str | None) -> ExecutionWorkspace:
        """Settle only effects covered by the committed exclusive fresh claim."""
        preparation = self._pending_preparation()
        if preparation is None:
            return self.require_local(clean=True)
        if self.custody()[0] != "preparing":
            raise UnprovenResource("fresh preparation requires its exclusive claim")
        revision = self.store(self.manager).observe()[1]
        manager = self.manager
        if remote_head != self.intent.get("prior_remote"):
            raise ExecutionWorkspaceError(
                "upstream ref changed before resource creation"
            )
        registrations, local = preparation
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
        workspace = self._observe_local(clean=True, preparing=True)
        if workspace.head != self.intent["base"]:
            raise UnprovenResource("materialized execution differs from admitted base")
        self._settle_custody(workspace.head, revision)
        return workspace

    def install_transfer(
        self, predecessor: ResourceBinding, previous_base: str, checkpoint: str,
        candidate: str, *, require_current, require_source_retirement=None,
    ) -> ExecutionWorkspace:
        """Install an exact candidate under an independently journaled handoff."""
        if self.intent.get("predecessor_generation") != (
            predecessor.intent["generation"]
        ):
            raise ExecutionWorkspaceError("transfer resource predecessor differs")
        self._validate_intent()
        (require_source_retirement or predecessor.require_worker_retirement)()
        manager = self.manager
        ref = str(self.intent["ref"])
        before = self.intent["prior_local"]
        if self.custody()[0] == "current":
            workspace = self._observe_local(clean=True)
            if (self.custody()[1] != candidate or workspace.head != candidate
                    or self._expected_head() != candidate):
                raise UnprovenResource("installed transfer candidate differs")
            return workspace
        if self.custody()[0] != "pending":
            raise UnprovenResource("transfer has no exact pending custody claim")
        revision = self.store(manager).observe()[1]
        admitted_candidate, retired = self.installation()
        if admitted_candidate is None:
            absent = predecessor.transfer_source_absent(previous_base, checkpoint)
            if before != (None if absent else checkpoint) or (
                self.intent["prior_registration"]
                != manager._registrations().get(manager.path)
            ):
                raise ExecutionWorkspaceError("reviewed source changed before install")
            require_current()
            self._record_installation(candidate, retired=False)
        elif admitted_candidate != candidate:
            raise ExecutionWorkspaceError("candidate installation identity differs")
        registrations = manager._registrations()
        if any(p != manager.path and item.get("branch") == manager.branch
               for p, item in registrations.items()):
            raise ExecutionWorkspaceError("rework branch registered elsewhere")
        current = resolve_ref_commit(manager.repo, ref, runner=manager._runner)
        if manager._runner(manager.repo, "symbolic-ref", "-q", ref,
                           check=False).returncode != 1:
            raise ExecutionWorkspaceError("rework branch is not a direct ref")
        # An explicit source-removal observation disambiguates same-head installs.
        if not retired:
            if manager.path in registrations:
                source = predecessor.require_local(clean=True)
                if source.head != checkpoint:
                    raise ExecutionWorkspaceError("reviewed source changed")
                require_current()
                manager.retire(source, checkpoint)
            if manager.path.exists() or manager.path in manager._registrations():
                raise UnprovenResource("transfer source retirement is ambiguous")
            if current != before:
                raise UnprovenResource("transfer source ref changed before retirement")
            self._record_installation(candidate, retired=True)
        if current == before and current != candidate:
            require_current()
            manager._runner(manager.repo, "update-ref", "--no-deref", ref,
                            candidate, before or "")
            current = resolve_ref_commit(manager.repo, ref, runner=manager._runner)
        if current != candidate:
            raise UnprovenResource("transfer conditional ref effect differs")
        if manager.path not in manager._registrations():
            if manager.path.exists():
                raise UnprovenResource("transfer checkout is ambiguous; preserve files")
            require_current()
            manager.path.parent.mkdir(parents=True, exist_ok=True)
            manager._runner(manager.repo, "worktree", "add", str(manager.path),
                            manager.branch)
            manager._prepare_submodules(manager.path)
        workspace = self._observe_local(clean=True, preparing=True)
        if workspace.head != candidate:
            raise UnprovenResource("installed transfer checkpoint differs")
        require_current()
        self._settle_custody(candidate, revision)
        return workspace

    def transfer_source_absent(self, previous_base: str, checkpoint: str) -> bool:
        """Recognize only a proven, ordinarily retired zero-delta predecessor."""
        self._validate_intent()
        self._require_settled()
        role, installed = self.custody()
        if role not in {"current", "released"} or installed is None:
            raise UnprovenResource("transfer predecessor has no settled custody effect")
        if checkpoint != self._expected_head():
            raise ExecutionWorkspaceError("predecessor checkpoint receipt differs")
        absent = (
            checkpoint == previous_base
            and not self.manager.path.exists()
            and not self.manager._branch_exists()
            and self.manager.path.resolve() not in self.manager._registrations()
            and not any(
                item.get("branch") == self.manager.branch
                for item in self.manager._registrations().values()
            )
        )
        if not absent:
            self.require_local(clean=True)
        return absent

    def prepare_handoff(
        self, predecessor: ResourceBinding, *, remote_head: str | None
    ) -> ExecutionWorkspace:
        """Rebind proven resources only after the owner admits an explicit retry."""
        self._validate_intent()
        self._validate_handoff_predecessor(predecessor)
        if remote_head != self.latest_remote(self.intent["prior_remote"]):
            raise ExecutionWorkspaceError("retry upstream differs from admission")
        if self.custody()[0] == "current":
            return self.require_local(clean=False)
        if self.custody()[0] != "pending":
            raise UnprovenResource("retry has no exact pending custody claim")
        revision = self.store(self.manager).observe()[1]
        predecessor.require_worker_retirement()
        workspace = predecessor.require_local(clean=False)
        if (workspace.head != self.intent["prior_local"]
                or remote_head != self.intent["prior_remote"]):
            raise ExecutionWorkspaceError(
                "explicit retry generation precondition differs"
            )
        self._settle_custody(workspace.head, revision)
        return dataclasses.replace(workspace, base_head=str(self.intent["base"]))

    def _validate_handoff_predecessor(self, predecessor: ResourceBinding) -> None:
        predecessor._validate_intent()
        if (
            self.intent.get("predecessor_execution")
            != predecessor.intent["execution_id"]
            or self.intent.get("predecessor_generation")
            != predecessor.intent["generation"]
            or self.intent["execution_id"] == predecessor.intent["execution_id"]
            or self.intent["generation"] == predecessor.intent["generation"]
            or any(
                self.intent[key] != predecessor.intent[key]
                for key in (
                    "ticket_id", "common", "path", "ref", "remote",
                    "remote_ref", "remote_urls", "push_urls",
                )
            )
        ):
            raise ExecutionWorkspaceError("explicit retry predecessor identity differs")
        if self.intent["prior_remote"] != predecessor.latest_remote(
            predecessor.intent["prior_remote"]
        ):
            raise ExecutionWorkspaceError("retry predecessor upstream receipt differs")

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
        self._require_settled()
        expected = self._expected_head()
        if workspace.head != expected:
            raise ExecutionWorkspaceError(
                "local execution ref differs from independent generation receipt"
            )
        return workspace

    def _expected_head(self) -> object:
        expected = self.custody()[1]
        if expected is None:
            raise UnprovenResource("resource materialization has not settled")
        for _sequence, operation, path in self._attempts():
            if operation in {"checkpoint", "force-checkpoint", "rewrite", "rollback"}:
                expected = self._receipt(path).get("after")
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
            if self.custody()[0] not in {"preparing", "pending"}:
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
        preparing: bool = False,
    ) -> ExecutionWorkspace:
        """Identity gate in addition to existing operation-specific authority."""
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
        if dirty_submodules:
            manager.verify_submodules(workspace, clean=False)
        else:
            manager.verify_submodules(workspace)
        if clean and workspace.dirty:
            raise ExecutionWorkspaceError("execution worktree is dirty")
        return workspace

    def prove(
        self, *, runner: GitRunner, expected_remote: str | None, clean: bool = True,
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
            "upstream_ref": f"{self.intent['remote']}:{self.intent['remote_ref']}",
        }
        try:
            self.require_local(clean=clean, read_only=read_only)
            if worker_retired:
                self.require_worker_retirement()
            expected_remote = self.latest_remote(expected_remote)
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
        try:
            observed = remote_ref(
                self.manager.repo, str(self.intent["remote"]),
                str(self.intent["remote_ref"]), runner=runner,
            )
        except (GitObservationError, OSError, subprocess.SubprocessError) as error:
            return ResourceProof(
                **values, state="unproven", local_state="proved",
                reason=f"upstream observation unavailable: {error}",
            )
        if observed != expected_remote:
            return ResourceProof(
                **values, state="conflict", local_state="proved",
                upstream_observed=observed,
                reason=(
                    "upstream remote changed: ref differs from exact "
                    "expected observation"
                ),
            )
        return ResourceProof(
            **values, state="proved", local_state="proved", upstream_state="proved",
            upstream_observed=observed, upstream_exact=True,
            reason="current logical custody and exact upstream effect observed",
        )
