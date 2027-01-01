# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Test-only foreground service driver with deterministic crash points."""

import argparse
import json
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
    recovery_witness = os.environ.get("DEVLEGATE_TEST_DELIVERY_WITNESS")
    if recovery_witness:
        original_integrate = engine._integrate_accepted

        def witnessed_integrate(*integrate_args, **integrate_kwargs):
            before = dict(engine._state["delivery"])
            defect = os.environ.get("DEVLEGATE_TEST_DELIVERY_DEFECT")
            try:
                result = ((engine._state.get("handled_control_head", ""),
                           engine._state.get("handled_todo_fingerprint", ""))
                          if defect == "skip-recovery" else
                          original_integrate(*integrate_args, **integrate_kwargs))
            except Exception as error:
                with Path(recovery_witness).open("a") as stream:
                    stream.write(json.dumps({
                        "pid": os.getpid(), "error": str(error),
                    }) + "\n")
                if (os.environ.get("DEVLEGATE_TEST_CRASH_POINT")
                        == "integration_unknown_observation"):
                    crash()
                raise
            if defect == "redundant-push":
                # Deliberately issue a successful up-to-date control request.
                head = engine._git_runtime(
                    engine.control_worktree, "rev-parse", "HEAD",
                ).stdout.strip()
                engine._git_runtime(
                    engine.control_worktree, "push", "origin",
                    f"{head}:refs/heads/{engine.control_branch}",
                )
            with Path(recovery_witness).open("a") as stream:
                stream.write(json.dumps({
                    "pid": os.getpid(), "before": before,
                    "done": before.get("done_commit"), "processed": result,
                    "after": engine._state.get("delivery"),
                }) + "\n")
            return result

        engine._integrate_accepted = witnessed_integrate
    resolution_gate = os.environ.get("DEVLEGATE_TEST_RESOLUTION_GATE")
    if resolution_gate:
        gate = Path(resolution_gate)
        original_remote = engine._observe_remote_head

        def remote(branch):
            progress = engine._state.get("transfer_progress") or {}
            if (engine._scheduler_active and progress.get("confirmation")
                    and not gate.exists()):
                gate.with_suffix(".waiting").touch()
                deadline = time.monotonic() + 15
                while not gate.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
            return original_remote(branch)

        engine._observe_remote_head = remote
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

    return_witness = os.environ.get("DEVLEGATE_TEST_RETURN_WITNESS")
    if return_witness:
        from devlegate.runtime_store import SQLiteRuntimeStore

        def witness(event):
            with Path(return_witness).open("a") as stream:
                stream.write(json.dumps({"pid": os.getpid(), "event": event}) + "\n")

        commit = SQLiteRuntimeStore._commit

        def commit_return(store, connection):
            commit(store, connection)
            witness("commit")
            row = connection.execute(
                "SELECT state, returncode FROM worker_attempt "
                "ORDER BY rowid DESC LIMIT 1",
            ).fetchone()
            if row is not None and row[1] is not None:
                if point == "worker-return" and row[0] in {"admitted", "identified"}:
                    crash()
                if point == "worker-settlement" and row[0] in {"retired", "fast-exit"}:
                    crash()

        SQLiteRuntimeStore._commit = commit_return
        run_worker = engine._workers.run

        def supervise(*run_args, **run_kwargs):
            witness("worker")
            return run_worker(*run_args, **run_kwargs)

        engine._workers.run = supervise

    if point == "integration_before_settlement":
        original_acknowledge = engine._acknowledge_done

        def acknowledge(*ack_args):
            crash()
            return original_acknowledge(*ack_args)

        engine._acknowledge_done = acknowledge
    settlement = os.environ.get("DEVLEGATE_TEST_RECOVERY_SETTLEMENT")
    if settlement:
        def settled():
            # Observe the final recovery save before status or idle can repair it.
            Path(settlement).write_text(json.dumps(engine._state))
            crash()

        engine.recovery_publish_ready = settled

    original_save = engine._save_state

    def save(phase: str, **fields: object) -> None:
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

    engine._save_state = save

    from devlegate.resource_binding import ResourceBinding

    record_stall = ResourceBinding.record_worker_stall

    def stall(binding, worker, idle, stamp):
        if watchdog_fault == "persistence":
            raise OSError("test native stall write outcome uncertain")
        record_stall(binding, worker, idle, stamp)
        if point == "stall_classified":
            crash()

    ResourceBinding.record_worker_stall = stall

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

        def require(*, clean):
            original_require(clean=clean)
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
        from devlegate import runtime

        original_git = runtime._git

        def git(repo, *git_args, **kwargs):
            result = original_git(repo, *git_args, **kwargs)
            if (engine._state.get("execution_stage") == "checkpointing"
                    and git_args[:1] == ("commit",)
                    and result.returncode == 0):
                crash()
            return result

        runtime._git = git
    elif point == "publication_ack_lost":
        original_git = engine._git_runtime

        def git(repo, *git_args, check=True):
            result = original_git(repo, *git_args, check=check)
            if (git_args[:1] == ("push",) and result.returncode == 0
                    and any(":refs/heads/devlegate/candidate/" in word
                            and not word.startswith("--") for word in git_args)):
                crash()
            return result

        engine._git_runtime = git
    elif point == "transfer_candidate":
        from devlegate.runtime_store import SQLiteRuntimeStore

        original_outcome = SQLiteRuntimeStore.record_transfer_fact

        def outcome(store, attempt, kind, value, **kwargs):
            original_outcome(store, attempt, kind, value, **kwargs)
            if kind == "outcome":
                crash()

        SQLiteRuntimeStore.record_transfer_fact = outcome
    elif point in {"transfer_install_intent", "transfer_custody"}:
        from devlegate.runtime_store import SQLiteRuntimeStore

        method = "record_installation"
        original_settlement = getattr(SQLiteRuntimeStore, method)

        def settle(store, *effect_args, **effect_kwargs):
            result = original_settlement(store, *effect_args, **effect_kwargs)
            progress = engine._state.get("transfer_progress") or {}
            if (progress.get("active_installation")
                    and (point == "transfer_install_intent"
                         or effect_kwargs.get("settled"))):
                crash()
            return result

        setattr(SQLiteRuntimeStore, method, settle)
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
        "integration_intent_after_save",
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
                update = updates.get("delivery_update")
                if (
                    update is not None
                    and update.control_parent is not None
                ):
                    crash()

            engine._save_state = save
        elif point in {
            "integration_intent_after_save", "integration_published_after_save",
        }:
            integration_save = engine._save_state

            def save(phase, **updates):
                integration_save(phase, **updates)
                update = updates.get("delivery_update")
                if update is not None and (
                    (point == "integration_intent_after_save"
                     and update.product_expected_old is not None)
                    or (point == "integration_published_after_save"
                        and update.product_settled_tip is not None)
                ):
                    crash()

            engine._save_state = save
        else:
            original_git = runtime._git

            def git(repo, *git_args, **git_kwargs):
                result = original_git(repo, *git_args, **git_kwargs)
                is_product_push = (
                    repo == engine.repo
                    and git_args[:1] == ("push",)
                    and any("refs/heads/main" in arg for arg in git_args)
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

    return run_service(
        engine, host_mode=os.environ.get("DEVLEGATE_TEST_HOST_MODE", "direct"),
    )


if __name__ == "__main__":
    raise SystemExit(main())
