# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Read-only Git provenance for binding accepted tickets to executions."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from devlegate.execution_result import ExecutionReport, ExecutionReportError
from devlegate.git import (
    GitAncestryError,
    GitObservationError,
    commit_changes,
    commit_parents,
    commit_range,
    file_history_commit,
    history_changes,
    is_ancestor,
    path_object,
    read_object,
    read_path,
)
from devlegate.review_provenance import (
    ReviewProvenanceError,
    require_acceptance_binding,
    review_change_is_annotation,
)
from devlegate.runtime_store import ExecutionAdmission, ReportPublication


class ExecutionProvenanceError(ValueError):
    """The control history cannot safely identify an accepted execution."""


Runner = Callable[..., subprocess.CompletedProcess[str]]


def retained_report(
    repo: Path, publication: ReportPublication, admission: ExecutionAdmission, *,
    runner: Runner,
) -> ExecutionReport:
    """Read content only when needed, using the retained immutable blob identity."""
    observed = read_object(repo, publication.report_blob, runner=runner)
    if observed is None or observed[0] != "blob":
        raise ExecutionProvenanceError("retained execution report is unavailable")
    try:
        report = ExecutionReport.from_dict(json.loads(observed[1]))
    except (ExecutionReportError, json.JSONDecodeError) as error:
        raise ExecutionProvenanceError(
            f"retained execution report is malformed: {error}"
        ) from error
    if (
        report.execution_id != publication.execution_id
        or report.ticket_id != admission.ticket_id
        or report.workspace_head != publication.checkpoint
        or report.control_head != publication.control_head
        or report.code_base_head != publication.code_base_head
    ):
        raise ExecutionProvenanceError(
            "retained report publication differs from its report"
        )
    return report


def report_publication_facts(
    repo: Path, report: ExecutionReport, commit: str, *,
    apply_conclusion: bool, review_path: str, runner: Runner,
) -> ReportPublication:
    """Materialize identities after the exact lifecycle-effect proof.

    The caller has proved this commit's complete changes and exact report and
    artifact bytes. Reading and parsing those same bytes again adds no proof.
    """
    report_blob = path_object(
        repo, commit, f"executions/{report.ticket_id}/{report.execution_id}.json",
        runner=runner,
    )
    if report_blob is None:
        raise ExecutionProvenanceError("published execution report is missing")
    kind = (
        "review" if apply_conclusion and report.result.conclusion != "failed"
        else "report-only"
    )
    reviewed = None
    if kind == "review":
        reviewed = path_object(
            repo, commit, f"{review_path}/{report.ticket_id}.md", runner=runner,
        )
        if reviewed is None:
            raise ExecutionProvenanceError(
                "review publication has no reviewed specification"
            )
    artifact = None
    if report.report_artifact is not None:
        artifact = path_object(repo, commit, report.report_artifact, runner=runner)
        if artifact is None:
            raise ExecutionProvenanceError(
                "published execution report artifact is missing"
            )
    return ReportPublication(
        execution_id=report.execution_id, publication_commit=commit,
        report_blob=report_blob, report_artifact=report.report_artifact,
        artifact_blob=artifact, publication_kind=kind, reviewed_spec_blob=reviewed,
        checkpoint=report.workspace_head, code_base_head=report.code_base_head,
        control_head=report.control_head, conclusion=report.result.conclusion,
    )


def lifecycle_commit_is_exact(
    repo: Path,
    commit: str,
    report: ExecutionReport,
    *,
    todo_path: str,
    review_path: str,
    runner: Runner,
    apply_conclusion: bool = True,
) -> bool:
    """Prove one commit is the atomic report and review admission."""
    parents = commit_parents(repo, commit, runner=runner)
    if parents is None or len(parents) != 1:
        return False
    parent = parents[0]
    try:
        if commit_range(repo, f"{parent}..{commit}", reverse=True, runner=runner) != (
            commit,
        ):
            return False
        if not is_ancestor(repo, report.control_head, parent, runner=runner):
            return False
    except (GitAncestryError, GitObservationError):
        return False
    report_path = f"executions/{report.ticket_id}/{report.execution_id}.json"
    expected = {f"A\t{report_path}"}
    if report.report_artifact is not None:
        expected.add(f"A\t{report.report_artifact}")
    if apply_conclusion and report.result.conclusion != "failed":
        expected.update(
            {
                f"D\t{todo_path}/{report.ticket_id}.md",
                f"A\t{review_path}/{report.ticket_id}.md",
            }
        )
    if set(commit_changes(repo, commit, runner=runner)) != expected:
        return False
    if read_path(repo, commit, report_path, runner=runner) != report.to_json():
        return False
    if report.report_artifact is not None:
        if (
            report.result.claim is None
            or read_path(repo, commit, report.report_artifact, runner=runner)
            != report.result.claim.report
        ):
            return False
    if apply_conclusion and report.result.conclusion != "failed":
        original = path_object(
            repo, parent, f"{todo_path}/{report.ticket_id}.md", runner=runner
        )
        admitted = path_object(
            repo, commit, f"{review_path}/{report.ticket_id}.md", runner=runner
        )
        return original is not None and original == admitted
    return True


def resolve_accepted_execution_report(
    repo: Path,
    accepted_revision: str,
    accepted_parent: str,
    reports: Sequence[ExecutionReport],
    *,
    todo_path: str,
    review_path: str,
    accepted_path: str,
    expected_branch: str,
    remote_head: str | None,
    runner: Runner,
) -> ExecutionReport:
    """Resolve the accepted worker despite the 2026-10-16 TASK-071 failure mode.

    A curator edited ``review/TASK.md`` after the worker's atomic report and
    ``todo -> review`` lifecycle publication. The review file's most recent
    Git modification is therefore not the worker admission identity; the
    verified lifecycle event and immutable execution evidence are. This rule
    bridges the current Kanban-in-Git representation and is a candidate for
    simplification/removal if annotations are stored separately and a stable
    explicit admission identifier replaces history inference. Safe removal
    must retain immutable report binding, exact admission proof,
    revision/retry disambiguation, and protection against post-execution
    specification changes.
    """
    try:
        accepted = (
            read_path(
                repo,
                accepted_revision,
                f"{accepted_path}/{reports[0].ticket_id}.md",
                runner=runner,
            )
            if reports
            else None
        )
    except GitObservationError as error:
        raise ExecutionProvenanceError(
            "accepted ticket content is unavailable"
        ) from error
    if accepted is None:
        raise ExecutionProvenanceError("accepted ticket transition is unavailable")
    by_path = {
        f"executions/{report.ticket_id}/{report.execution_id}.json": report
        for report in reports
    }
    try:
        history = history_changes(
            repo, accepted_parent, f"executions/{reports[0].ticket_id}", runner=runner
        ) if reports else ()
    except GitObservationError as error:
        raise ExecutionProvenanceError(
            "execution admission history is unavailable"
        ) from error
    # `history` is newest-first and already contains name-status data.  The
    # single history observation keeps candidate discovery bounded in Git
    # processes as old retries accumulate.  The first touched report is the
    # only admission generation considered for this accepted transition.
    candidates: list[tuple[str, ExecutionReport]] = []
    for commit, changes in history:
        touched = [
            by_path[path]
            for change in changes
            if len(change) > 2
            and change[1] == "\t"
            and (path := change[2:]) in by_path
        ]
        if len(touched) > 1:
            raise ExecutionProvenanceError(
                "accepted ticket has ambiguous execution admission history"
            )
        if touched:
            candidates.append((commit, touched[0]))

    if not candidates:
        raise ExecutionProvenanceError(
            "accepted ticket has ambiguous or missing completed execution evidence"
        )

    # The newest report publication is the current review generation.  Do not
    # fall back to an older retry when this generation fails any proof.
    commit, report = candidates[0]
    try:
        exact = lifecycle_commit_is_exact(
            repo,
            commit,
            report,
            todo_path=todo_path,
            review_path=review_path,
            runner=runner,
        )
        admitted = read_path(
            repo,
            commit,
            f"{review_path}/{report.ticket_id}.md",
            runner=runner,
        )
    except GitObservationError as error:
        raise ExecutionProvenanceError(
            "execution admission history is unavailable"
        ) from error
    if not exact:
        raise ExecutionProvenanceError(
            "accepted ticket has ambiguous or missing completed execution evidence"
        )
    try:
        original_blob = path_object(
            repo, report.control_head, f"{todo_path}/{report.ticket_id}.md",
            runner=runner,
        )
        reviewed_blob = path_object(
            repo, commit, f"{review_path}/{report.ticket_id}.md", runner=runner,
        )
    except GitObservationError as error:
        raise ExecutionProvenanceError(
            "cannot verify the specification covered by accepted review"
        ) from error
    feedback = None
    atomic_feedback = False
    if original_blob != reviewed_blob:
        artifact = f"reviews/{report.ticket_id}/{report.execution_id}.md"
        try:
            feedback = read_path(repo, accepted_revision, artifact, runner=runner)
            publication = file_history_commit(
                repo, accepted_revision, artifact, runner=runner
            )
            changes = set(commit_changes(repo, accepted_revision, runner=runner))
        except GitObservationError as error:
            raise ExecutionProvenanceError(
                "cannot verify current-spec acceptance publication"
            ) from error
        atomic_feedback = (
            publication == accepted_revision
            and changes == {
                f"A\t{artifact}",
                f"D\t{review_path}/{report.ticket_id}.md",
                f"A\t{accepted_path}/{report.ticket_id}.md",
            }
        )
    try:
        require_acceptance_binding(
            original_blob, reviewed_blob,
            annotation=(
                admitted is not None and review_change_is_annotation(admitted, accepted)
            ),
            feedback=feedback, atomic_feedback=atomic_feedback,
        )
    except ReviewProvenanceError as error:
        raise ExecutionProvenanceError(str(error)) from error
    if not (
        report.execution_branch == expected_branch
        and isinstance(report.workspace_head, str)
        and (
            report.workspace_head == remote_head
            or (remote_head is None and report.workspace_head == report.code_base_head)
        )
    ):
        raise ExecutionProvenanceError(
            "accepted ticket has ambiguous or missing completed execution evidence"
        )
    return report
