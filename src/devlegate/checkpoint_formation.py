# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""One native aggregate formation boundary for completion and observe-only replay."""

from __future__ import annotations

from dataclasses import dataclass, replace

from devlegate.execution_workspace import ExecutionCheckpoint, ExecutionWorkspaceError


@dataclass(frozen=True)
class Formation:
    execution_id: str
    start: str
    base: str
    index_before: str
    message: str
    purpose: str
    stage: str = "admitted"
    source_tree: str | None = None
    result_tree: str | None = None
    after: str | None = None
    returncode: int | None = None
    stderr: str | None = None
    target: str | None = None


def form(binding, workspace, message: str, *, retain: bool, record,
         purpose: str = "review") -> ExecutionCheckpoint:
    """Keep files/index in place; only the private cycle ref may be positioned.

    A returned native commit result is acknowledged before publication. An
    interrupted admission never runs hooks again, even if HEAD did not change.
    """
    manager = binding.manager
    git = manager._runner
    execution = str(binding.intent["execution_id"])
    prior = binding.store(manager).formation(execution)
    if prior is not None and prior.stage != "completed":
        raise ExecutionWorkspaceError(
            f"aggregate formation {prior.stage}; commit may have run; "
            "preserve workspace/index and inspect before explicit disposition"
        )
    # This immutable owner fact was just read on this uninterrupted path. Keep
    # native occupancy/endpoint/worker observations fresh at the effect boundary,
    # without querying the same formation again inside require_local.
    binding.require_worker_retirement()
    binding._require_operations_settled()
    current = binding._observe_local(clean=prior is not None)
    if current.head != binding._head_for_formation(prior):
        raise ExecutionWorkspaceError("cycle ref differs from formation source")
    if prior is not None:
        if (prior.start != workspace.head or prior.base != workspace.base_head
                or prior.message != message or prior.purpose != purpose
                or current.head != prior.after):
            raise ExecutionWorkspaceError("settled aggregate formation differs")
        _release_installation_start(binding, prior)
        return ExecutionCheckpoint(prior.start, prior.after,
                                   prior.returncode == 0)
    if current.head != workspace.head:
        raise ExecutionWorkspaceError("worker START differs from the cycle ref")
    # _observe_local already proved the native checkout and nested submodules.
    index = git(workspace.path, "write-tree").stdout.strip()
    intent = Formation(execution, current.head, workspace.base_head, index,
                       message, purpose)
    record(intent)
    if binding.intent.get("installation_attempt") and intent.start != intent.base:
        from devlegate.abandonment_refs import create_pin

        # Installation's released scratch workspace is no longer a root. Keep
        # its exact START until formation has its own settled native outcome.
        create_pin(binding, _installation_ref(binding), intent.start, replay=True)
    # Staging uses the real index and normal Git normalization and attributes.
    git(workspace.path, "add", "-A")
    source = git(workspace.path, "write-tree").stdout.strip()
    base_tree = git(
        workspace.path, "rev-parse", f"{intent.base}^{{tree}}",
    ).stdout.strip()
    start_tree = git(
        workspace.path, "rev-parse", f"{intent.start}^{{tree}}",
    ).stdout.strip()
    reuse = retain and source == start_tree and source != base_tree
    target = intent.start if reuse else intent.base
    intent = replace(intent, stage="staged", source_tree=source, target=target)
    record(intent)
    if target != intent.start:
        # No checkout/reset/read-tree: native files, ignored artifacts, submodules
        # and the existing index survive the expected-old ref transaction.
        git(workspace.path, "update-ref", "--no-deref", str(binding.intent["ref"]),
            target, intent.start)
    if source == base_tree or reuse:
        after = intent.base if source == base_tree else intent.start
        if target != after:
            git(workspace.path, "update-ref", "--no-deref", str(binding.intent["ref"]),
                after, target)
        settled = replace(intent, stage="completed", after=after, result_tree=source)
        record(settled)
        _release_installation_start(binding, settled)
        return ExecutionCheckpoint(intent.start, after, False)
    intent = replace(intent, stage="commit-admitted")
    record(intent)
    committed = git(workspace.path, "commit", "-m", message, check=False)
    # Keep actual native refusal/log evidence even if observing its source fails.
    intent = replace(intent, stage="returned", returncode=committed.returncode,
                     stderr=committed.stderr)
    record(intent)
    after = git(workspace.path, "rev-parse", "HEAD").stdout.strip()
    tree = git(workspace.path, "rev-parse", "HEAD^{tree}").stdout.strip()
    parents = git(
        workspace.path, "rev-list", "--parents", "-n", "1", "HEAD",
    ).stdout.split()
    settled_index = git(workspace.path, "write-tree").stdout.strip()
    status = git(workspace.path, "status", "--porcelain").stdout
    exact = (committed.returncode == 0 and parents == [after, intent.base]
             and tree == settled_index and not status and tree != base_tree)
    if exact:
        manager.verify_submodules(replace(workspace, head=after))
    settled = replace(intent, stage="completed" if exact else "held", after=after,
                      result_tree=tree, returncode=committed.returncode,
                      stderr=committed.stderr)
    record(settled)
    if not exact:
        raise ExecutionWorkspaceError(
            "aggregate commit refused or returned an inconsistent result; "
            f"preserving native HEAD, files and index: {committed.stderr.strip()}"
        )
    _release_installation_start(binding, settled)
    return ExecutionCheckpoint(intent.start, after, True)


def _installation_ref(binding):
    return (f"refs/devlegate/recovery/installation/{binding.manager.ticket_id}/"
            f"{binding.intent['execution_id']}")


def _release_installation_start(binding, formation):
    """Retire only after START's last native formation consumer is settled.

    Later publication and worker retirement consume immutable hashes/receipts,
    not installation objects. Held formations retain the root for disposition.
    Published H has independent candidate custody; it is never this pin.
    """
    if (not binding.intent.get("installation_attempt")
            or formation.start == formation.base):
        return
    from devlegate.abandonment_refs import create_pin, require_pin
    from devlegate.git import resolve_ref_commit

    ref = _installation_ref(binding)
    manager = binding.manager
    current = resolve_ref_commit(manager.repo, ref, runner=manager._runner)
    if current is None:
        return  # Completed-row permission also covers a lost deletion acknowledgement.
    try:
        require_pin(binding, {"location": "local", "ref": ref,
                              "head": formation.start})
    except FileNotFoundError:
        # Pin creation itself can lose its acknowledgement before formation
        # positions HEAD. Settle only its exact retained intent/native effect;
        # this grants no commit permission and never recreates an absent pin.
        create_pin(binding, ref, formation.start, replay=True)
    binding.require_current(retiring=True)
    manager._runner(manager.repo, "update-ref", "--no-deref", "-d", ref,
                    formation.start)
