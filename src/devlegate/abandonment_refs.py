# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Narrow independent receipts for exclusive, immutable execution code pins.

Old pins without receipts remain blocked. This is not an adoption mechanism.
Remote authority assumes cooperating writers; a Git lease cannot detect ABA.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from devlegate.abandonment_evidence import EvidenceError
from devlegate.git import (
    GitObservationError,
    _is_object_id,
    push_refs,
    remote_ref,
    resolve_ref_commit,
)
from devlegate.resource_binding import (
    ResourceBinding,
    _identity,
    _publish_once,
    _read,
    _safe_path,
    _sync_directory,
    _write_once,
)


def prefixes(target: str) -> tuple[str, ...]:
    return tuple(f"refs/devlegate/{kind}/{target}/" for kind in (
        "executions", "reconciliation", "recovery/workspace",
        "recovery/force-retry", "recovery/operator", "publication",
    ))


def inventory(repo: Path, remote: str, target: str, runner) -> list[dict]:
    result = []
    local = runner(repo, "for-each-ref", "--format=%(objectname) %(refname)",
                   *prefixes(target), check=False)
    upstream = runner(repo, "ls-remote", remote,
                      *(prefix + "*" for prefix in prefixes(target)), check=False)
    for location, observation in (("local", local), ("remote", upstream)):
        if observation.returncode:
            raise EvidenceError(f"cannot observe {location} code pins")
        for line in observation.stdout.splitlines():
            head, ref = line.split()
            if not any(ref.startswith(prefix) for prefix in prefixes(target)):
                raise EvidenceError("code pin observation escaped target namespace")
            result.append({"location": location, "ref": ref, "head": head})
    return sorted(result, key=lambda item: (item["location"], item["ref"]))


def _directory(binding: ResourceBinding, ref: str) -> Path:
    owned_prefixes = prefixes(binding.manager.ticket_id)
    if not any(ref.startswith(prefix) for prefix in owned_prefixes):
        raise EvidenceError("pin is outside the exclusive target namespace")
    # Only a canonical execution-specific ref is eligible, never a namespace sweep.
    suffix = ref.rsplit("/", 1)[-1]
    if suffix not in {binding.intent["execution_id"],
                      str(binding.intent["execution_id"]) + "-rewritten"}:
        raise EvidenceError("pin is not exclusive to the receipted execution")
    if not any(ref == prefix + suffix for prefix in owned_prefixes):
        raise EvidenceError("pin path is not canonical")
    return binding.directory / "pins" / hashlib.sha256(ref.encode()).hexdigest()


def _log_digest(path: Path) -> str:
    _safe_path(path)
    with path.open("rb") as stream:
        content = stream.read(256 * 1024 + 1)
    if len(content) > 256 * 1024:
        raise EvidenceError("immutable pin reflog exceeds ownership proof limit")
    return hashlib.sha256(content).hexdigest()


def create_pin(binding: ResourceBinding, ref: str, head: str, *, replay=False) -> None:
    """Create once with a reflog witness. Never receipt an existing foreign pin."""
    binding._validate_intent()
    directory = _directory(binding, ref)
    _safe_path(directory)
    runner, repo = binding.manager._runner, binding.manager.repo
    if (directory / "local.json").exists():
        require_pin(binding, {"location": "local", "ref": ref, "head": head})
        return
    if replay:
        _create_replayable_pin(binding, ref, head, directory)
        return
    if directory.exists() or resolve_ref_commit(repo, ref, runner=runner) is not None:
        raise EvidenceError("existing pin has no independent creation receipt")
    directory.mkdir(parents=True, mode=0o700)
    _sync_directory(directory.parent)
    _write_once(directory / "intent.json", {
        "generation": binding.intent["generation"], "ref": ref, "head": head,
    })
    created = runner(repo, "update-ref", "--create-reflog", ref, head, "0" * len(head),
                     check=False)
    if created.returncode or resolve_ref_commit(repo, ref, runner=runner) != head:
        raise EvidenceError("pin creation did not complete exactly")
    log = Path(str(binding.intent["common"])) / "logs" / ref
    _safe_path(log)
    os.link(log, directory / "witness", follow_symlinks=False)
    _sync_directory(directory)
    _write_once(directory / "local.json", {
        "generation": binding.intent["generation"], "ref": ref, "head": head,
        "log_sha256": _log_digest(log),
    })


def _create_replayable_pin(binding, ref, head, directory):
    runner, repo = binding.manager._runner, binding.manager.repo
    path = directory / "intent.json"
    intent = {"generation": binding.intent["generation"], "ref": ref, "head": head}
    log = Path(str(binding.intent["common"])) / "logs" / ref
    _safe_path(log)
    current = resolve_ref_commit(repo, ref, runner=runner)
    if not path.exists():
        if current is not None or log.exists():
            raise EvidenceError("existing pin has no independent creation intent")
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        _sync_directory(directory.parent)
        _publish_once(path, intent)
    if _read(path) != intent:
        raise EvidenceError("pin creation intent differs")
    label = f"devlegate pin {binding.intent['generation']}"
    if current is None and not log.exists():
        runner(repo, "update-ref", "--no-deref", "--create-reflog", "-m", label,
               ref, head, "0" * len(head), check=False)
    if resolve_ref_commit(repo, ref, runner=runner) != head or not log.is_file():
        raise EvidenceError("pin creation is unproved")
    content = log.read_bytes()
    if (len(content.splitlines()) != 1
            or not content.startswith(f"{'0' * len(head)} {head} ".encode())
            or not content.endswith(f"\t{label}\n".encode())
            or runner(repo, "symbolic-ref", "-q", ref, check=False).returncode != 1):
        raise EvidenceError("pin creation reflog differs")
    witness = directory / "witness"
    if not witness.exists():
        os.link(log, witness, follow_symlinks=False)
    if _identity(log) != _identity(witness):
        raise EvidenceError("pin creation witness differs")
    _publish_once(directory / "local.json", {**intent, "log_sha256": _log_digest(log)})


def publish_pin(binding: ResourceBinding, ref: str, head: str, *, replay=False) -> None:
    pin = {"location": "local", "ref": ref, "head": head}
    require_pin(binding, pin)
    directory = _directory(binding, ref)
    runner, repo, remote = (binding.manager._runner, binding.manager.repo,
                            str(binding.intent["remote"]))
    if (directory / "remote.json").exists():
        require_pin(binding, {**pin, "location": "remote"})
        if remote_ref(repo, remote, ref, runner=runner) != head:
            raise EvidenceError("published pin changed")
        return
    intent = {"generation": binding.intent["generation"], "ref": ref,
              "before": None, "after": head}
    path = directory / "remote-intent.json"
    observed = remote_ref(repo, remote, ref, runner=runner)
    if path.exists():
        if not replay or _read(path) != intent or observed not in {None, head}:
            raise EvidenceError("remote pin creation is unowned or uncertain")
    else:
        if observed is not None:
            raise EvidenceError("remote pin creation is unowned or uncertain")
        _publish_once(path, intent)
    if observed is None:
        pushed = push_refs(repo, remote, f"{head}:{ref}",
                            options=(f"--force-with-lease={ref}:",), runner=runner)
        if pushed.returncode and not replay:
            raise EvidenceError("remote pin publication is uncertain")
    if remote_ref(repo, remote, ref, runner=runner) != head:
        raise EvidenceError("remote pin publication is uncertain")
    _publish_once(directory / "remote.json", intent)


def require_pin(binding: ResourceBinding, pin: dict) -> dict:
    binding._validate_intent()
    directory = _directory(binding, pin["ref"])
    receipt = _read(directory / "local.json")
    if any(receipt.get(key) != value for key, value in {
        "generation": binding.intent["generation"], "ref": pin["ref"],
        "head": pin["head"],
    }.items()):
        raise EvidenceError("pin generation receipt differs")
    if pin["location"] == "remote":
        expected = {"generation": binding.intent["generation"], "ref": pin["ref"],
                    "before": None, "after": pin["head"]}
        if _read(directory / "remote-intent.json") != expected or _read(
            directory / "remote.json"
        ) != expected:
            raise EvidenceError("remote pin has no independent publication receipt")
    else:
        log = Path(str(binding.intent["common"])) / "logs" / pin["ref"]
        if _identity(log) != _identity(directory / "witness") or (
            _log_digest(log) != receipt["log_sha256"]
        ):
            raise EvidenceError("pin local generation witness changed")
    return receipt


def publish_checkpoint(binding, head, predecessor):
    """Publish an owned checkpoint and its generation acknowledgement atomically."""
    binding.require_checkpoint_for_publication(head)
    intent = binding.intent
    ref = intent["remote_ref"]
    ticket = binding.manager.ticket_id
    marker = f"refs/devlegate/publication/{ticket}/{intent['execution_id']}"
    directory = _directory(binding, marker)
    runner, repo = binding.manager._runner, binding.manager.repo
    remote = intent["remote"]
    remote_intent = {"generation": intent["generation"], "ref": marker,
                     "before": None, "after": head}
    marker_intent = directory / "remote-intent.json"
    details = {"before": predecessor, "after": head, "acknowledgement": marker}

    def observe():
        result = runner(repo, "ls-remote", remote, ref, marker, check=False)
        if result.returncode:
            raise GitObservationError(
                "cannot observe remote refs for checkpoint publication: "
                f"{result.stderr.strip() or 'unknown Git error'}"
            )
        heads = {}
        for line in result.stdout.splitlines():
            oid, separator, name = line.partition("\t")
            if (not separator or name not in {ref, marker} or name in heads
                    or not _is_object_id(oid)):
                raise GitObservationError("malformed checkpoint publication refs")
            heads[name] = oid
        return heads.get(ref), heads.get(marker)

    current, ack = observe()
    if binding.operation_pending("publication"):
        binding.require_pending_operation("publication", details)
        binding.require_publication_predecessor(predecessor)
        if not marker_intent.is_file() or _read(marker_intent) != remote_intent:
            raise EvidenceError("checkpoint publication acknowledgement intent differs")
        if (current, ack) not in {(predecessor, None), (head, head)}:
            raise EvidenceError("pending publication remote state is contradictory")
    else:
        if (current, ack) != (predecessor, None):
            raise EvidenceError("execution remote changed before publication")
        if marker_intent.exists() and _read(marker_intent) != remote_intent:
            raise EvidenceError("checkpoint publication acknowledgement intent differs")
        binding.require_publication_predecessor(predecessor)
    create_pin(binding, marker, head, replay=True)
    if not binding.operation_pending("publication"):
        _publish_once(marker_intent, remote_intent)
        binding.begin_operation("publication", details)
    failure = None
    if ack is None and current == predecessor:
        binding.require_checkpoint_for_publication(head)
        result = push_refs(
            repo, remote, f"{head}:{ref}", f"{head}:{marker}",
            options=("--atomic", f"--force-with-lease={ref}:{predecessor or ''}",
                     f"--force-with-lease={marker}:"), runner=runner,
        )
        failure = result.stderr.strip()
        current, ack = observe()
    if (current, ack) != (head, head):
        if current not in {predecessor, head}:
            raise EvidenceError("execution branch remote changed during publication")
        raise EvidenceError(
            failure or "checkpoint publication acknowledgement is unproved"
        )
    _publish_once(directory / "remote.json", remote_intent)
    binding.finish_operation("publication", details)
