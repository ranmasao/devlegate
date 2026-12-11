# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Test-only foreground service driver with deterministic crash points."""

import argparse
import os
import signal
import time
from pathlib import Path

import devlegate.execution_containment as containment
from devlegate.daemon import run_service
from devlegate.service import ServiceEngine


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", type=Path, required=True)
    args = parser.parse_args()
    provider_marker = os.environ.get("DEVLEGATE_TEST_PROVIDER_MARKER")
    if provider_marker is not None:
        Path(provider_marker).write_text(
            type(containment.default_containment_provider()).__name__
        )
    engine = ServiceEngine(args.env)
    resolution_gate = os.environ.get("DEVLEGATE_TEST_RESOLUTION_GATE")
    if resolution_gate:
        gate = Path(resolution_gate)
        original_remote = engine._execution_remote_head

        def remote(branch):
            progress = engine._state.get("transfer_progress") or {}
            if (engine._scheduler_active and progress.get("confirmation")
                    and not gate.exists()):
                gate.with_suffix(".waiting").touch()
                deadline = time.monotonic() + 15
                while not gate.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
            return original_remote(branch)

        engine._execution_remote_head = remote
    original_ready = engine.mark_service_ready

    def mark_ready():
        original_ready()
        if os.environ.get("DEVLEGATE_TEST_WAKE_AFTER_READY") == "1":
            engine.wake()

    engine.mark_service_ready = mark_ready
    point = os.environ.get("DEVLEGATE_TEST_CRASH_POINT")
    watchdog_fault = os.environ.get("DEVLEGATE_TEST_WATCHDOG_FAULT")
    marker_value = os.environ.get("DEVLEGATE_TEST_CRASH_MARKER")
    marker = Path(marker_value) if marker_value else None
    release_marker_value = os.environ.get("DEVLEGATE_TEST_OPERATOR_RELEASE_MARKER")
    release_marker = Path(release_marker_value) if release_marker_value else None
    product_target_value = os.environ.get("DEVLEGATE_TEST_POST_CHECKPOINT_PRODUCT")
    product_target = Path(product_target_value) if product_target_value else None

    def crash() -> None:
        if marker is not None:
            marker.write_text(point or "unknown")
        os.kill(os.getpid(), signal.SIGKILL)

    original_save = engine._save_state

    def save(phase: str, **fields: object) -> None:
        if (
            watchdog_fault == "persistence"
            and fields.get("execution_interruption_kind") == "worker_stalled"
        ):
            engine._state_write_uncertain = True
            raise OSError("test stall state write outcome uncertain")
        original_save(phase, **fields)
        if (
            fields.get("execution_stage") == "post-checkpoint"
            and product_target is not None
            and product_target.is_file()
        ):
            # Install the separately published product revision on the serialized
            # owner path, before the real post-checkpoint product observation.
            target = product_target.read_text().strip()
            git = engine._git_runtime
            git(engine.repo, "fetch", engine.remote_name, engine.remote_branch)
            assert git(engine.repo, "rev-parse", "FETCH_HEAD").stdout.strip() == target
            git(engine.repo, "reset", "--hard", target)
            product_target.unlink()
        if point == phase and point in {"agent_pending", "merge_pending"}:
            crash()
        if point is not None and point == fields.get("execution_stage"):
            crash()
        if (point == "same_base_resolving"
                and (fields.get("reconciliation") or {}).get("status") == "resolving"):
            crash()
        if (point == "resolved_transfer" and phase == "agent_pending"
                and (fields.get("reconciliation") or {}).get("externally_resolved")):
            crash()
        if point == "stall_classified" and fields.get(
            "execution_interruption_kind"
        ) == "worker_stalled":
            crash()

    engine._save_state = save

    if watchdog_fault in {"termination", "membership"}:
        def unavailable(*_args):
            if watchdog_fault == "termination":
                raise containment.ContainmentError("test stall termination unavailable")
            return None

        boundary = containment.DurableDeterministicContainmentProvider._Boundary
        if watchdog_fault == "termination":
            boundary.force_terminate = unavailable
        else:
            boundary.has_owned_descendants = unavailable

    if watchdog_fault == "changed-owner":
        original_require = engine._require_execution_generation

        def require(*, clean, remote):
            original_require(clean=clean, remote=remote)
            if engine._state.get("execution_stage") == "worker-running" and not remote:
                engine._owned_execution_id = "changed-execution"

        engine._require_execution_generation = require

    if watchdog_fault == "optional-tools":
        from devlegate import runtime

        def unavailable(*_args, **_kwargs):
            raise OSError("test optional endpoint unavailable")

        runtime.BlackboardChannel = unavailable
        runtime.RevisionChannel = unavailable

    if release_marker is not None:
        original_release = engine._release_operator_command

        def release() -> None:
            original_release()
            release_marker.touch()

        engine._release_operator_command = release

    if point == "merge_after_effect":
        original_git = engine._git_runtime

        def git(repo: Path, *git_args: str, check: bool = True):
            result = original_git(repo, *git_args, check=check)
            if (
                repo == engine.repo
                and git_args[:1] == ("merge",)
                and "--ff-only" in git_args
                and result.returncode == 0
            ):
                crash()
            return result

        engine._git_runtime = git
    elif point == "checkpoint_after_effect":
        from devlegate.execution_workspace import ExecutionWorkspaceManager

        original_checkpoint = ExecutionWorkspaceManager.checkpoint

        def checkpoint(manager, workspace, execution_id, **kwargs):
            result = original_checkpoint(manager, workspace, execution_id, **kwargs)
            crash()
            return result

        ExecutionWorkspaceManager.checkpoint = checkpoint
    elif point == "publication_ack_lost":
        original_git = engine._git_runtime

        def git(repo, *git_args, check=True):
            result = original_git(repo, *git_args, check=check)
            if git_args[:2] == ("push", "--atomic") and result.returncode == 0:
                crash()
            return result

        engine._git_runtime = git
    elif point == "transfer_candidate":
        from devlegate import implementation_transfer

        original_outcome = implementation_transfer._publish

        def outcome(path, value):
            original_outcome(path, value)
            if path.name.endswith(".outcome.json"):
                crash()

        implementation_transfer._publish = outcome
    elif point in {"transfer_install_intent", "transfer_custody"}:
        from devlegate.runtime_store import SQLiteRuntimeStore

        method = ("record_installation" if point == "transfer_install_intent"
                  else "settle_custody")
        original_settlement = getattr(SQLiteRuntimeStore, method)

        def settle(store, *effect_args, **effect_kwargs):
            result = original_settlement(store, *effect_args, **effect_kwargs)
            progress = engine._state.get("transfer_progress") or {}
            if progress.get("active_generation"):
                crash()
            return result

        setattr(SQLiteRuntimeStore, method, settle)
    elif point == "transfer_receipt":
        from devlegate import resource_binding

        filename = "predecessor-publication-receipt.json"
        original_record = resource_binding._publish_once

        def record(path, value):
            original_record(path, value)
            progress = engine._state.get("transfer_progress") or {}
            if path.name == filename and progress.get("active_generation"):
                crash()

        resource_binding._publish_once = record
    elif point == "publication_after_effect":
        original_publish = engine._publish_execution_branch

        def publish(*publish_args, **publish_kwargs):
            result = original_publish(*publish_args, **publish_kwargs)
            crash()
            return result

        engine._publish_execution_branch = publish
    elif point == "lifecycle_after_effect":
        original_lifecycle = engine._apply_execution_lifecycle

        def lifecycle(report):
            result = original_lifecycle(report)
            crash()
            return result

        engine._apply_execution_lifecycle = lifecycle
    elif point in {
        "integration_before_effect",
        "integration_merging_after_save",
        "integration_product_fast_forward_after_effect",
        "integration_merge_after_effect",
        "integration_product_after_effect",
        "integration_published_after_save",
        "integration_control_predecessor_after_save",
        "integration_control_commit_after_effect",
        "integration_control_push_after_effect",
    }:
        from devlegate import runtime

        if point == "integration_before_effect":
            original_integrate = engine._integrate_accepted

            def integrate(*integrate_args, **integrate_kwargs):
                crash()
                return original_integrate(*integrate_args, **integrate_kwargs)

            engine._integrate_accepted = integrate
        elif point == "integration_control_predecessor_after_save":
            integration_save = engine._save_state

            def save(phase, **updates):
                integration_save(phase, **updates)
                pending = updates.get("accepted_integration")
                if (
                    isinstance(pending, dict)
                    and pending.get("control_predecessor")
                    and pending.get("control_predecessor")
                    != pending.get("control_head")
                ):
                    crash()

            engine._save_state = save
        elif point in {
            "integration_merging_after_save",
            "integration_published_after_save",
        }:
            integration_save = engine._save_state

            def save(phase, **updates):
                integration_save(phase, **updates)
                pending = updates.get("accepted_integration")
                transition = (
                    pending.get("product_transition")
                    if isinstance(pending, dict)
                    else None
                )
                if isinstance(transition, dict) and transition.get("status") == (
                    "merging"
                    if point == "integration_merging_after_save"
                    else "published"
                ):
                    crash()

            engine._save_state = save
        elif point == "integration_product_fast_forward_after_effect":
            original_fast_forward = engine._merge_fast_forward_runtime

            def fast_forward(*fast_forward_args, **fast_forward_kwargs):
                result = original_fast_forward(
                    *fast_forward_args, **fast_forward_kwargs
                )
                if result.returncode == 0 and isinstance(
                    engine._state.get("accepted_integration"), dict
                ):
                    crash()
                return result

            engine._merge_fast_forward_runtime = fast_forward
        else:
            original_git = runtime._git

            def git(repo, *git_args, **git_kwargs):
                result = original_git(repo, *git_args, **git_kwargs)
                is_product_push = (
                    repo == engine.repo
                    and git_args[:1] == ("push",)
                    and any("refs/heads/main" in arg for arg in git_args)
                )
                is_product_merge = (
                    repo == engine.repo
                    and git_args[:1] == ("merge",)
                    and "--no-ff" in git_args
                )
                is_control_commit = (
                    repo == engine.control_worktree
                    and git_args[:1] == ("commit",)
                )
                is_control_push = (
                    repo == engine.control_worktree
                    and git_args[:1] == ("push",)
                    and any("refs/heads/devlegate/control" in arg for arg in git_args)
                )
                if (
                    point == "integration_merge_after_effect" and is_product_merge
                ) or (
                    point == "integration_product_after_effect" and is_product_push
                ) or (
                    point == "integration_control_commit_after_effect"
                    and is_control_commit
                ) or (
                    point == "integration_control_push_after_effect" and is_control_push
                ):
                    crash()
                return result

            runtime._git = git
    elif point == "receipt_after_save":
        original_record = engine._record_operator_admission

        def record(command):
            original_record(command)
            crash()

        engine._record_operator_admission = record

    return run_service(engine)


if __name__ == "__main__":
    raise SystemExit(main())
