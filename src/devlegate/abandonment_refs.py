# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Exclusive immutable code pins: native intent plus independent Git observations.

Pins without native intent remain blocked. This is not an adoption mechanism.
Remote authority assumes cooperating writers; a Git lease cannot detect ABA.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from devlegate.abandonment_evidence import EvidenceError
from devlegate.git import (
    push_refs,
    remote_ref,
    resolve_ref_commit,
)
from devlegate.pin_identity import Pin
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime_store import RuntimeStoreError


def prefixes(target: str) -> tuple[str, ...]:
    return tuple(f"refs/devlegate/{kind}/{target}/" for kind in (
        "executions", "reconciliation", "recovery/workspace",
        "recovery/force-retry", "recovery/operator", "recovery/installation",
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


def _identity(binding: ResourceBinding, ref: str, head: str) -> Pin:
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
    installation = binding.intent.get("installation_attempt")
    return Pin(ref, None if installation else binding.intent["execution_id"],
               installation, head)


def _same_identity(actual: Pin | None, expected: Pin) -> None:
    if actual is None:
        raise MissingPin("pin has no native creation intent")
    if replace(actual, local_created=False, remote_stage=0) != expected:
        raise EvidenceError("pin has no exact native intent")


def _local(binding: ResourceBinding, ref: str) -> str | None:
    runner, repo = binding.manager._runner, binding.manager.repo
    # Check even absent refs: a dangling symbolic ref must never grant creation.
    if runner(repo, "symbolic-ref", "-q", ref, check=False).returncode != 1:
        raise EvidenceError("pin is not a direct ref")
    return resolve_ref_commit(repo, ref, runner=runner)


def _permission(binding, facts, *, retiring=False):
    facts.authorize(binding.intent["execution_id"], binding.intent["generation"],
                    retiring=retiring)


def _validate(binding, facts):
    binding._validate_intent(subject=facts.subject(
        binding.intent["execution_id"], binding.intent.get("installation_attempt"),
    ))


def _write(binding, facts, before, after, *, retiring=False):
    facts.write(before, after, execution=binding.intent["execution_id"],
                generation=binding.intent["generation"], retiring=retiring)


def create_pin(
    binding: ResourceBinding, ref: str, head: str, *, retiring=False,
) -> None:
    """Create once under an exact pin intent; never adopt a pre-intent pin."""
    expected = _identity(binding, ref, head)
    from devlegate.workspace_application import retain_workspace_dependencies

    runner, repo = binding.manager._runner, binding.manager.repo
    try:
        with binding.store(binding.manager).pin_facts() as facts:
            _validate(binding, facts)
            _permission(binding, facts, retiring=retiring)
            actual = facts.read(ref)
            current = _local(binding, ref)
            if actual is None:
                if current is not None:
                    raise EvidenceError(
                        "existing pin has no independent creation intent",
                    )
                _write(binding, facts, None, expected, retiring=retiring)
                actual = expected
            else:
                _same_identity(actual, expected)
                if actual.local_created:
                    if current != head:
                        raise EvidenceError("pin local direct ref differs")
                    if retiring:
                        # RESET/formation disposal can remove the last checkout
                        # after this repeat. Main-pin settlement is not current
                        # proof of the independent recursive dependency roots.
                        retain_workspace_dependencies(
                            repo, binding.manager.path, head, runner=runner,
                        )
                    return
            if current not in {None, head}:
                raise EvidenceError("pin creation is unproved")
            # Dependency object retention is a separate native effect. Perform it
            # only after admission, including before settling an interrupted cut.
            retain_workspace_dependencies(
                repo, binding.manager.path, head, runner=runner,
            )
            if current is None:
                _permission(binding, facts, retiring=retiring)
                runner(repo, "update-ref", "--no-deref", ref, head,
                       "0" * len(head), check=False)
            if _local(binding, ref) != head:
                raise EvidenceError("pin creation is unproved")
            _write(binding, facts, actual, replace(actual, local_created=True),
                   retiring=retiring)
    except RuntimeStoreError as error:
        raise EvidenceError(str(error)) from error


def publish_pin(binding: ResourceBinding, ref: str, head: str) -> None:
    expected = _identity(binding, ref, head)
    runner, repo, remote = (binding.manager._runner, binding.manager.repo,
                            str(binding.intent["remote"]))
    try:
        with binding.store(binding.manager).pin_facts() as facts:
            _validate(binding, facts)
            _permission(binding, facts)
            actual = facts.read(ref)
            _same_identity(actual, expected)
            if not actual.local_created or _local(binding, ref) != head:
                raise EvidenceError("pin local direct ref differs")
            observed = remote_ref(repo, remote, ref, runner=runner)
            if actual.remote_stage == 2:
                if observed != head:
                    raise EvidenceError("published pin changed")
                return
            if actual.remote_stage == 0:
                if observed is not None:
                    raise EvidenceError("remote pin creation is unowned or uncertain")
                admitted = replace(actual, remote_stage=1)
                _write(binding, facts, actual, admitted)
                actual = admitted
            elif observed not in {None, head}:
                raise EvidenceError("remote pin creation is unowned or uncertain")
            if observed is None:
                _permission(binding, facts)
                push_refs(repo, remote, f"{head}:{ref}",
                          options=(f"--force-with-lease={ref}:",), runner=runner)
                if remote_ref(repo, remote, ref, runner=runner) != head:
                    raise EvidenceError("remote pin publication is uncertain")
            _write(binding, facts, actual, replace(actual, remote_stage=2))
    except RuntimeStoreError as error:
        raise EvidenceError(str(error)) from error


def require_pin(binding: ResourceBinding, pin: dict) -> Pin:
    expected = _identity(binding, pin["ref"], pin["head"])
    try:
        with binding.store(binding.manager).pin_facts(read_only=True) as facts:
            _validate(binding, facts)
            actual = facts.read(pin["ref"])
            _same_identity(actual, expected)
            if not actual.local_created:
                raise MissingPin("pin local creation is not settled")
            if pin["location"] == "remote" and actual.remote_stage != 2:
                raise EvidenceError("remote pin has no native publication settlement")
    except RuntimeStoreError as error:
        raise EvidenceError(str(error)) from error
    if pin["location"] == "local" and _local(binding, pin["ref"]) != pin["head"]:
        raise EvidenceError("pin local direct ref differs")
    if pin["location"] not in {"local", "remote"}:
        raise EvidenceError("unknown pin location")
    return actual


class MissingPin(EvidenceError):
    """No settled native local creation; an exact pending operation may replay."""
