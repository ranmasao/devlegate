# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real process observations for owner fixtures, with optional lost-effect cuts."""

import secrets
import sys

import devlegate.execution_containment as containment
from devlegate.worker_attempt import WorkerAttempt, WorkerAttemptState
from devlegate.worker_supervisor import _run_opencode


def native_admission(store, execution_id, *, revision=None):
    """Constraint-only admission; does not launch or claim process observations."""
    subject = store.resource_for_execution(execution_id)
    previous = store.worker_attempt(execution_id)
    key = secrets.token_hex(16)
    return WorkerAttempt(
        execution_id, 1 if previous is None else previous.attempt + 1, key,
        subject.authorization.generation, subject.admission.admitted_base,
        revision or store.observe()[1], WorkerAttemptState.ADMITTED,
        f"test-only:{key}", "/test-only", 1, 2, "test-boot",
    )


def admit_native(store, worker):
    """Build a launch projection for isolated SQL constraint tests.

    Real-process fixtures use admit_bound_worker's current-owner checks first.
    These lower-level tests may deliberately submit mismatched authority.
    """
    state, revision = store.observe()
    state.update(
        phase="agent_running", execution_stage="worker-launch",
        execution_id=worker.execution_id,
        execution_resource_generation=worker.generation,
        execution_start_head=worker.start, transfer_progress=None,
        worker_identity=None, worker_prompt_sha256="a" * 64,
        worker_prompt_directive="fresh",
    )
    store.admit_worker_attempt(state, worker, expected_revision=revision)


def admit_bound_worker(binding, start, launch_id, launch):
    from devlegate.resource_binding import UnprovenResource
    from devlegate.runtime_store import RuntimeStoreError

    worker = binding.prepare_worker_admission(start, launch_id, launch)
    try:
        store = binding.store(binding.manager)
        state = store.load()
        if (state.get("phase") not in {"agent_pending", "agent_running"}
                or state.get("execution_id") != worker.execution_id
                or state.get("execution_resource_generation") != worker.generation):
            raise UnprovenResource(
                "invalid worker attempt admission: fixture is not the current owner",
            )
        admit_native(store, worker)
    except RuntimeStoreError as error:
        raise UnprovenResource(str(error)) from error
    return worker


def run_native_worker(binding, start=None, *, retire=True, identify=True,
                      provider=None, admitted=False, identity_handler=None):
    provider = provider or containment.default_containment_provider()
    launch_id = (binding.worker_attempt().launch_id if admitted
                 else secrets.token_hex(16))
    if not admitted:
        admit_bound_worker(binding, start or binding._expected_head(), launch_id,
                           provider.launch_evidence(launch_id))
    result = _run_opencode(
        [sys.executable, "-c", "import sys,time; sys.stdin.read(); time.sleep(.1)"],
        "", execution_id=binding.intent["execution_id"],
        worker_identity_handler=(identity_handler or binding.identify_worker)
        if identify else None,
        containment=provider.create(launch_id), show_worker_output=False,
    )
    assert result.process_started and result.worker_group_retired
    assert result.process_returncode == 0
    worker = binding.worker_attempt()
    if identify:
        assert worker.identity is not None
    if retire:
        binding.settle_worker(
            launch_id, WorkerAttemptState.RETIRED if worker.identity is not None
            else WorkerAttemptState.FAST_EXIT, result.process_returncode,
        )
    return binding.worker_attempt()
