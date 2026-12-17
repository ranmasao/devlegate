# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from devlegate.runtime_store import AdmissionRequest


def materialize_worktree(manager, base):
    """Create an unbound Git topology fixture; this grants no resource custody."""
    manager.path.parent.mkdir(parents=True, exist_ok=True)
    manager._runner(manager.repo, "worktree", "add", "-b", manager.branch,
                    str(manager.path), base)
    manager._prepare_submodules(manager.path)
    return manager._validate_existing(
        manager._registrations()[manager.path.resolve()], base,
    )


def commit_resource_plan(binding):
    """Use real admission for isolated Git/effect proof fixtures."""
    intent = binding.intent
    store = binding.store(binding.manager)
    cycle = store.open_cycle(intent["ticket_id"]) if store.path.exists() else None
    state, revision = store.observe()
    state.update(
        phase="agent_pending", execution_id=intent["execution_id"],
        execution_resource_generation=intent["generation"],
    )
    store.admit(
        state, AdmissionRequest(
            intent["execution_id"], intent["ticket_id"], intent["control"],
            intent["ticket_blob"], intent["base"],
            cycle_id=cycle.cycle_id if cycle else None,
        ), expected_revision=revision, resource=binding.authorization(),
    )


def continue_resource(binding):
    """Admit a separate retired-worker execution over the same native slot."""
    from devlegate.resource_binding import ResourceBinding

    intent = binding.intent
    successor = ResourceBinding.plan(
        binding.manager, execution_id=intent["execution_id"] + "-next",
        base=intent["base"], control=intent["control"],
        ticket_blob=intent["ticket_blob"], remote=intent["remote"],
    )
    commit_resource_plan(successor)
    workspace = successor.prepare_handoff(binding)
    successor.begin_operation("worker", {"start": workspace.head})
    successor.finish_operation("worker", {"group_retired": True})
    successor.record_worker_retirement()
    return successor


def form_checkpoint(binding, *, retain=False):
    """Use native aggregate formation for lower-boundary Git/source fixtures."""
    from devlegate.checkpoint_formation import form
    from devlegate.commit_messages import checkpoint_message

    store = binding.store(binding.manager)

    def record(formation):
        state, revision = store.observe()
        store.advance_formation(state, formation, expected_revision=revision)

    workspace = binding.require_local(clean=False)
    return form(
        binding, workspace,
        checkpoint_message(workspace.ticket_id, "fixture",
                           binding.intent["execution_id"], "fixture result"),
        retain=retain, record=record,
    )


@contextmanager
def owned_short_state_dir() -> Iterator[Path]:
    """Yield one short external state directory and always remove it."""
    path = Path(tempfile.mkdtemp(prefix="devlegate-test-state-", dir="/tmp"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
