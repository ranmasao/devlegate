# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Reviewed same-base policy over the existing logical resource handoff.

Review origin and resource predecessor are separate identities. No effect journal
is needed here: immutable admission, review and custody already select the route.
"""

from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.resource_binding import ResourceBinding


def applies(owner, binding, provenance):
    if not isinstance(provenance, dict) or binding.intent.get("transfer_origin"):
        return False
    failure = (owner._state.get("failed_executions") or {}).get(
        binding.manager.ticket_id,
    )
    return not (isinstance(failure, dict) and failure.get("execution_id")
                == binding.intent.get("predecessor_execution"))


def reviewed_source(owner, manager, provenance, *, retirement=True):
    source = ResourceBinding.for_execution(
        manager, provenance["previous_execution_id"],
    )
    _publication, report = owner._published_report(source.intent["execution_id"])
    if any((
        source.intent["generation"] != provenance["previous_generation"],
        source.intent["base"] != provenance["previous_base_head"],
        source.intent["control"] != provenance["previous_control_head"],
        report.resource_generation != source.intent["generation"],
        report.workspace_head != provenance["previous_report_checkpoint"],
        report.code_base_head != source.intent["base"],
        report.control_head != source.intent["control"],
    )):
        raise ExecutionWorkspaceError("reviewed source differs from admission")
    owner._require_report_source(report, available=True)
    if retirement:
        source.require_worker_retirement()
    return source


def select(owner, binding, provenance):
    """Select before admission, without modifying files or inventing custody."""
    source = reviewed_source(owner, binding.manager, provenance)
    cycle = owner._runtime_store.open_cycle(binding.manager.ticket_id)
    original = owner._execution_admission(source.intent["execution_id"])
    if cycle is None or cycle.cycle_id != original.cycle_id:
        raise ExecutionWorkspaceError("reviewed continuation cycle is not open")
    predecessor = source
    if cycle.execution_id != source.intent["execution_id"]:
        predecessor = ResourceBinding.for_execution(binding.manager, cycle.execution_id)
        predecessor.require_worker_retirement()
    if predecessor.intent["base"] != binding.intent["base"]:
        raise ExecutionWorkspaceError("same-base resource predecessor differs")
    checkpoint = provenance["previous_report_checkpoint"]
    if predecessor.transfer_source_absent(binding.intent["base"], checkpoint):
        if predecessor.custody()[0] != "released":
            raise ExecutionWorkspaceError("absent reviewed source is not retired")
        # Exclusive fresh preparation records the actual absent topology. The
        # retained review still names the source; no local custody is fabricated.
        return
    if predecessor._expected_head() != checkpoint:
        raise ExecutionWorkspaceError("reviewed resource checkpoint differs")
    binding.intent.update({
        "predecessor_execution": predecessor.intent["execution_id"],
        "predecessor_generation": predecessor.intent["generation"],
    })


def require_assignment(owner, binding, provenance, *, validated_control=None,
                       source_retirement=True):
    require_control(owner, binding, provenance, validated_control=validated_control,
                    source_retirement=source_retirement)
    product = owner._observe_product_generation(binding.intent["base"])
    if not product["stable"]:
        raise ExecutionWorkspaceError(f"stale REWORK target: {product['reason']}")


def require_control(owner, binding, provenance, *, validated_control=None,
                    source_retirement=True):
    owner._assert_repository_owner()
    if owner._stop_before_admission():
        raise ExecutionWorkspaceError("reviewed continuation paused for shutdown")
    current = owner._resolve_commit_runtime(owner.control_worktree, "HEAD")
    if current is None or owner._observe_remote_head(owner.control_branch) != current:
        raise ExecutionWorkspaceError("stale REWORK control; workspace retained")
    if current != validated_control:
        owner._require_retained_rework_disposition(current)
        owner._adopt_validated_control_descendant(
            current, binding.manager.ticket_id, binding.intent["control"],
        )
    reviewed_source(owner, binding.manager, provenance, retirement=source_retirement)


def advance_stale(owner, binding, provenance, product):
    """Use the existing advanced-base transaction only after forward drift proof."""
    from devlegate.execution_result import new_execution_id
    from devlegate.transfer_transaction import (
        automatic_target,
        origin_digest,
        synchronize_target,
    )

    require_control(owner, binding, provenance)
    target = automatic_target(owner, binding.intent["base"], product)
    previous = binding.intent.get("predecessor_execution")
    if binding.custody()[0] == "current" or previous is None:
        # A partial exclusive fresh preparation is observed/settled as admitted;
        # never discard it or re-adopt a matching foreign path.
        if binding.custody()[0] != "current":
            binding.prepare()
        source = binding
        source.require_unlaunched_handoff(provenance["previous_report_checkpoint"])
        source.require_local(clean=True)
    else:
        source = ResourceBinding.for_execution(binding.manager, previous)
        source.require_worker_retirement()
        workspace = source.require_local(clean=True)
        if workspace.head != provenance["previous_report_checkpoint"]:
            raise ExecutionWorkspaceError("reviewed resource checkpoint differs")
    synchronize_target(owner, product, target)
    provenance = {**provenance, "admitted_base_head": target}
    successor = ResourceBinding.plan(
        binding.manager, execution_id=new_execution_id(), base=target,
        control=binding.intent["control"], ticket_blob=binding.intent["ticket_blob"],
        remote=owner.remote_name,
    )
    successor.intent.update({
        "transfer_origin": origin_digest(provenance),
        "predecessor_generation": source.intent["generation"],
    })
    owner._save_state(
        "agent_pending", clear_pre_worker_generation=True, transfer_progress=None,
        admission=owner._admission_request(
            successor, preceding_execution=binding.intent["execution_id"],
        ),
        resource=successor, local_head=target, remote_head=target,
        rework_provenance=provenance, execution_id=successor.intent["execution_id"],
        execution_base_head=target,
        execution_resource_generation=successor.intent["generation"],
        worker_identity=None,
    )


def prepare(owner, binding, provenance, predecessor, *, validated_control):
    require_assignment(
        owner, binding, provenance, validated_control=validated_control,
        source_retirement=(predecessor is None or predecessor.intent["execution_id"]
                           != provenance["previous_execution_id"]),
    )
    if predecessor is not None:
        # Settlement owns the retirement and clean local proof; retry uses the
        # same boundary with its deliberately more permissive WIP policy.
        return binding.prepare_handoff(
            predecessor, clean=True,
            require_retirement=owner._require_handoff_worker_retirement,
            checkpoint=provenance["previous_report_checkpoint"],
        )
    if binding.custody()[0] != "current" and not binding.creation_pending():
        raise ExecutionWorkspaceError("reviewed fresh preparation is not exclusive")
    return binding.prepare()
