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


@contextmanager
def owned_short_state_dir() -> Iterator[Path]:
    """Yield one short external state directory and always remove it."""
    path = Path(tempfile.mkdtemp(prefix="devlegate-test-state-", dir="/tmp"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
