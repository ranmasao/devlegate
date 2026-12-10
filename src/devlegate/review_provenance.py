# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Bind independent curator feedback to one reviewed execution generation."""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from devlegate.execution_result import ExecutionReport
from devlegate.git import (
    GitAncestryError,
    GitObservationError,
    commit_changes,
    file_history_commit,
    history_changes_paths,
    path_object,
    range_parents,
    read_object,
    read_path,
)
from devlegate.runtime_store import ReviewDisposition


class ReviewProvenanceError(ValueError):
    """Current control history cannot safely identify rework feedback."""


Runner = Callable[..., subprocess.CompletedProcess[str]]
MAX_REVIEW_BYTES = 256 * 1024
_HEADER = re.compile(
    r"\A<!-- devlegate-review-v1\n"
    r"ticket: (?P<ticket>[A-Za-z0-9][A-Za-z0-9._-]*)\n"
    r"execution: (?P<execution>[0-9a-f]{32})\n"
    r"checkpoint: (?P<checkpoint>[0-9a-f]{40})\n"
    r"control: (?P<control>[0-9a-f]{40})\n"
    r"disposition: (?P<disposition>rework|accept)\n-->\n",
)


def review_header(content: str) -> dict[str, str] | None:
    """Return the attributed review header fields, or ``None`` when absent."""
    match = _HEADER.match(content)
    return None if match is None else match.groupdict()


def review_change_is_annotation(admitted: str, current: str) -> bool:
    """Allow only the curator-note suffix on an unchanged specification."""
    if current == admitted:
        return True
    suffix = current[len(admitted):] if current.startswith(admitted) else ""
    if suffix.startswith("\n"):
        suffix = suffix[1:]
    return suffix.startswith("<!-- devlegate: curator-note -->\n") or suffix == (
        "<!-- devlegate: curator-note -->"
    )


def blob_change_is_annotation(
    repo: Path, admitted: str, current: str | None, *, runner: Runner,
) -> bool:
    if current is None:
        return False
    if admitted == current:
        return True
    before = read_object(repo, admitted, runner=runner)
    after = read_object(repo, current, runner=runner)
    return (
        before is not None and after is not None
        and before[0] == after[0] == "blob"
        and review_change_is_annotation(before[1], after[1])
    )


def validate_review_content(
    content: str, report: ExecutionReport, disposition: str,
) -> None:
    """Validate feedback contents and attribution, independent of discovery."""
    if disposition == "rework" and len(content.encode("utf-8")) > MAX_REVIEW_BYTES:
        raise ReviewProvenanceError(
            f"curator review exceeds the {MAX_REVIEW_BYTES}-byte prompt limit"
        )
    header = review_header(content)
    if header is None:
        if not content.startswith(f"# {disposition.upper()}\n"):
            raise ReviewProvenanceError(
                "curator review artifact has a malformed attribution header"
            )
    elif header != {
        "ticket": report.ticket_id,
        "execution": report.execution_id,
        "checkpoint": report.workspace_head,
        "control": report.control_head,
        "disposition": disposition,
    }:
        raise ReviewProvenanceError(
            "curator review attribution does not match the reviewed execution"
        )


def require_acceptance_binding(
    original: str | None, reviewed: str | None,
    *, annotation: bool,
    feedback: str | None, atomic_feedback: bool,
) -> None:
    """The same-spec/explicit-current-spec ACCEPT rule for all consumers.

    Historical discovery separately proves the feedback's publication identity;
    incremental acquisition already knows the exact added paths of this commit.
    """
    if original is None or reviewed is None:
        raise ReviewProvenanceError("accepted ticket specification is unavailable")
    if original != reviewed and (
        not atomic_feedback or feedback is None or not feedback.startswith("# ACCEPT\n")
    ):
        raise ReviewProvenanceError(
            "amended execution requires a trusted current-spec acceptance binding"
        )
    if not annotation:
        raise ReviewProvenanceError(
            "review content changed after admission; specification changes are "
            "not trusted"
        )


def disposition_paths(
    workflow_paths: Mapping[str, str], ticket_id: str, execution_id: str,
) -> tuple[str, ...]:
    return tuple(f"{path}/{ticket_id}.md" for path in workflow_paths.values()) + (
        f"reviews/{ticket_id}/{execution_id}.md",
        f"executions/{ticket_id}/{execution_id}.json",
        f"executions/{ticket_id}/{execution_id}.md",
    )


def decision_target(
    changes: set[str], review: str, artifact: str, destinations: tuple[str, ...],
) -> str | None:
    """An initial decision is an exact move, optionally adding its feedback."""
    for destination in destinations:
        move = {f"D\t{review}", f"A\t{destination}"}
        if changes in (move, move | {f"A\t{artifact}"}):
            return destination
    return None


def review_interval(
    repo: Path, boundary: str, head: str, paths: tuple[str, ...], *, runner: Runner,
) -> tuple[tuple[str, str, tuple[str, ...]], ...] | None:
    """Observe just the unseen interval; return relevant commits oldest first.

    Topology proves ancestry too: every commit has exactly the preceding commit
    as its sole parent, ending at the already established boundary.
    """
    if boundary == head:
        return ()
    entries = range_parents(repo, f"{boundary}..{head}", runner=runner)
    if not entries or entries[0][0] != head:
        return None
    for index, entry in enumerate(entries):
        expected = entries[index + 1][0] if index + 1 < len(entries) else boundary
        if len(entry) != 2 or entry[1] != expected:
            return None
    touched = dict(history_changes_paths(
        repo, f"{boundary}..{head}", paths, runner=runner,
    ))
    return tuple(
        (entry[0], entry[1], touched[entry[0]])
        for entry in reversed(entries) if entry[0] in touched
    )


def advance_disposition_change(
    repo: Path, progress: ReviewDisposition, ticket_id: str,
    commit: str, parent: str, changes: tuple[str, ...], *,
    workflow_paths: Mapping[str, str], runner: Runner,
) -> ReviewDisposition | None:
    """Apply a relevant commit to an exact, previously acquired decision."""
    paths = {state: f"{path}/{ticket_id}.md" for state, path in workflow_paths.items()}
    todo, backlog = paths["todo"], paths["backlog"]
    accepted, done = paths["accepted"], paths["done"]
    relevant = set(disposition_paths(workflow_paths, ticket_id, progress.execution_id))
    observed = {change for change in changes if change[2:] in relevant}
    if any(change[2:] not in paths.values() for change in observed):
        return None
    current = progress.current_spec_blob or progress.reviewed_spec_blob
    if progress.disposition == "rework":
        try:
            step = rework_continuation(
                repo, parent, commit, todo, backlog, current,
                progress.applicability, observed, runner=runner,
            )
        except ReviewProvenanceError:
            return None
        if step is None:
            return None
        if step == ("amended", current):
            return None
        return replace(
            progress, applicability=step[0], current_spec_blob=step[1],
            transitions=progress.transitions + (commit,),
        )
    if observed == {f"D\t{accepted}", f"A\t{done}"}:
        return progress
    if observed == {f"M\t{accepted}"}:
        amended = path_object(repo, commit, accepted, runner=runner)
        if (
            amended is None
            or path_object(repo, parent, accepted, runner=runner) != current
        ):
            return None
        if blob_change_is_annotation(repo, current, amended, runner=runner):
            return replace(progress, applicability="amended", current_spec_blob=amended)
    return None


def rework_continuation(
    repo: Path, parent: str, commit: str, todo: str, backlog: str,
    current: str, applicability: str, changes: set[str], *, runner: Runner,
) -> tuple[str, str] | None:
    """Preserve specification on scheduling moves; permit backlog amendments."""
    deferred = applicability in {"deferred", "amended"}
    if applicability not in {"applicable", "promoted", "deferred", "amended"}:
        return None
    source, target = (backlog, todo) if deferred else (todo, backlog)
    amendment = deferred and changes == {f"M\t{backlog}"}
    if not amendment and changes != {f"D\t{source}", f"A\t{target}"}:
        return None
    original = path_object(repo, parent, source, runner=runner)
    result = path_object(repo, commit, source if amendment else target, runner=runner)
    if original != current or result is None or (not amendment and result != current):
        timing = "after" if deferred else "during"
        raise ReviewProvenanceError(
            f"ticket specification changed {timing} rework deferral"
        )
    return ("amended" if amendment else "promoted" if deferred else "deferred", result)


def advance_review_disposition(
    repo: Path, stored: ReviewDisposition, ticket_id: str, head: str, *,
    workflow_paths: Mapping[str, str], runner: Runner,
) -> ReviewDisposition | None:
    interval = review_interval(
        repo, stored.verified_through, head,
        disposition_paths(workflow_paths, ticket_id, stored.execution_id),
        runner=runner,
    )
    if interval is None:
        return None
    for commit, parent, changes in interval:
        stored = advance_disposition_change(
            repo, stored, ticket_id, commit, parent, changes,
            workflow_paths=workflow_paths, runner=runner,
        )
        if stored is None:
            return None
    return replace(stored, verified_through=head)


def acquire_review_decision(
    repo: Path, report: ExecutionReport, reviewed: str, review_blob: str,
    commit: str, parent: str, changes: tuple[str, ...], *, admitted_spec: str,
    workflow_paths: Mapping[str, str], runner: Runner,
) -> ReviewDisposition | None:
    """Bind an atomic external decision to an already established subject."""
    paths = {
        state: f"{path}/{report.ticket_id}.md" for state, path in workflow_paths.items()
    }
    review = paths["review"]
    artifact = f"reviews/{report.ticket_id}/{report.execution_id}.md"
    if path_object(repo, parent, review, runner=runner) != review_blob:
        return None
    observed = set(changes)
    for state, applicability in (
        ("todo", "applicable"), ("backlog", "deferred"), ("accepted", "applicable"),
    ):
        destination = paths[state]
        if decision_target(observed, review, artifact, (destination,)) is None:
            continue
        rework = state != "accepted"
        has_artifact = f"A\t{artifact}" in observed
        if rework and not has_artifact:
            if path_object(repo, parent, artifact, runner=runner) is None:
                raise ReviewProvenanceError(
                    "curator review feedback is missing; explicitly dispose of this "
                    "pre-protocol rework outside the runtime, or publish a valid "
                    "review artifact with a new review disposition"
                )
            return None
        current = path_object(repo, commit, destination, runner=runner)
        if current is None or (rework and current != reviewed):
            return None
        artifact_blob = None
        feedback = None
        if has_artifact:
            artifact_blob = path_object(repo, commit, artifact, runner=runner)
            content = (
                None if artifact_blob is None
                else read_object(repo, artifact_blob, runner=runner)
            )
            if content is None or content[0] != "blob":
                return None
            feedback = content[1]
            try:
                validate_review_content(
                    feedback, report, "rework" if rework else "accept",
                )
            except ReviewProvenanceError:
                if rework:
                    raise
                return None
        required_artifact = rework
        if not rework:
            required_artifact = admitted_spec != reviewed
            try:
                require_acceptance_binding(
                    admitted_spec, reviewed,
                    annotation=blob_change_is_annotation(
                        repo, review_blob, current, runner=runner,
                    ),
                    feedback=feedback, atomic_feedback=has_artifact,
                )
            except ReviewProvenanceError:
                return None
        return ReviewDisposition(
            execution_id=report.execution_id,
            disposition="rework" if rework else "accept", decision_commit=commit,
            reviewed_spec_blob=reviewed, current_spec_blob=current,
            artifact_publication=commit if required_artifact else None,
            artifact_blob=artifact_blob if required_artifact else None,
            transitions=(commit,) if rework else (), applicability=applicability,
            verified_through=commit,
        )
    return None


def acquire_review_interval(
    repo: Path, report: ExecutionReport, reviewed: str, current_review: str,
    interval: tuple[tuple[str, str, tuple[str, ...]], ...], head: str, *,
    admitted_spec: str,
    workflow_paths: Mapping[str, str], runner: Runner,
) -> tuple[ReviewDisposition | None, str]:
    """Consume observed commits before and after the first exact decision."""
    review = f"{workflow_paths['review']}/{report.ticket_id}.md"
    progress = None
    for commit, parent, relevant_changes in interval:
        if progress is not None:
            progress = advance_disposition_change(
                repo, progress, report.ticket_id, commit, parent, relevant_changes,
                workflow_paths=workflow_paths, runner=runner,
            )
            if progress is None:
                raise ReviewProvenanceError("review disposition history is conflicting")
            continue
        # The initial decision and pre-decision annotations have an exact full
        # commit contract. Later scheduling changes permit unrelated edits.
        changes = commit_changes(repo, commit, runner=runner)
        if set(changes) == {f"M\t{review}"}:
            current = path_object(repo, commit, review, runner=runner)
            if not blob_change_is_annotation(
                repo, current_review, current, runner=runner,
            ):
                raise ReviewProvenanceError(
                    "review content changed after admission; specification "
                    "changes before its decision are not trusted"
                )
            current_review = current
            continue
        else:
            progress = acquire_review_decision(
                repo, report, reviewed, current_review, commit, parent, changes,
                admitted_spec=admitted_spec, workflow_paths=workflow_paths,
                runner=runner,
            )
        if progress is None:
            raise ReviewProvenanceError("review disposition history is conflicting")
    return (
        None if progress is None else replace(progress, verified_through=head),
        current_review,
    )


@dataclass(frozen=True)
class ReviewBinding:
    content: str
    path: str
    publication: str
    transition: tuple[str, ...]
    sha256: str

    def as_dict(self) -> dict[str, object]:
        return {
            "content": self.content,
            "path": self.path,
            "publication": self.publication,
            "transition": list(self.transition),
            "sha256": self.sha256,
        }


def restore_review_binding(
    value: object,
    *,
    ticket_id: str,
    execution_id: str,
    checkpoint: str,
    control_head: str,
    disposition: str = "rework",
) -> ReviewBinding:
    """Validate a persisted immutable binding before reusing its prompt data."""
    if disposition not in {"rework", "accept"}:
        raise ReviewProvenanceError("unsupported curator review disposition")
    required = {
        "content",
        "path",
        "publication",
        "transition",
        "sha256",
    }
    # Early v1 writers included these two explicit compatibility markers.  They
    # do not weaken the immutable review binding, but rejecting their known
    # inert values makes an otherwise valid interrupted execution unrecoverable.
    legacy = {"legacy", "legacy_boundary"}
    if not isinstance(value, dict) or not required.issubset(value) or set(value) - (
        required | legacy
    ):
        raise ReviewProvenanceError("persisted curator review binding is malformed")
    if (
        "legacy" in value
        and value["legacy"] is not False
        or "legacy_boundary" in value
        and value["legacy_boundary"] is not None
    ):
        raise ReviewProvenanceError(
            "persisted curator review compatibility fields are invalid"
        )
    content = value["content"]
    path = value["path"]
    publication = value["publication"]
    digest = value["sha256"]
    transition = value["transition"]
    if (
        not isinstance(transition, list) or not transition
        or (disposition == "accept" and len(transition) > 3)
    ):
        raise ReviewProvenanceError("persisted curator review provenance is invalid")
    if not all(
        isinstance(item, str) and re.fullmatch(r"[0-9a-f]{40}", item)
        for item in transition
    ):
        raise ReviewProvenanceError("persisted curator review transition is invalid")
    if not all(isinstance(item, str) for item in (content, path, publication, digest)):
        raise ReviewProvenanceError("persisted curator review content is invalid")
    encoded = content.encode("utf-8")
    expected_path = f"reviews/{ticket_id}/{execution_id}.md"
    if len(encoded) > MAX_REVIEW_BYTES:
        raise ReviewProvenanceError("persisted curator review exceeds the prompt limit")
    if path != expected_path or hashlib.sha256(encoded).hexdigest() != digest:
        raise ReviewProvenanceError("persisted curator review integrity check failed")
    if not re.fullmatch(r"[0-9a-f]{40}", publication):
        raise ReviewProvenanceError("persisted curator review publication is invalid")
    if disposition == "rework" and (
        transition[0] != publication or len(set(transition)) != len(transition)
    ):
        raise ReviewProvenanceError("persisted curator review transition is invalid")
    match = _HEADER.match(content)
    if match is None:
        if not content.startswith(f"# {disposition.upper()}\n"):
            raise ReviewProvenanceError(
                "persisted curator review attribution is invalid"
            )
    elif match.groupdict() != {
        "ticket": ticket_id,
        "execution": execution_id,
        "checkpoint": checkpoint,
        "control": control_head,
        "disposition": disposition,
    }:
        raise ReviewProvenanceError("persisted curator review attribution is invalid")
    return ReviewBinding(content, path, publication, tuple(transition), digest)


def retained_rework_binding(
    repo: Path, disposition: ReviewDisposition, ticket_id: str, *, runner: Runner,
) -> ReviewBinding | None:
    """Materialize prompt contents from an already verified immutable decision."""
    if disposition.artifact_blob is None or disposition.artifact_publication is None:
        return None
    observed = read_object(repo, disposition.artifact_blob, runner=runner)
    if observed is None or observed[0] != "blob":
        return None
    content = observed[1]
    return ReviewBinding(
        content, f"reviews/{ticket_id}/{disposition.execution_id}.md",
        disposition.artifact_publication, disposition.transitions,
        hashlib.sha256(content.encode("utf-8")).hexdigest(),
    )


def require_consumed_review(
    repo: Path, disposition: ReviewDisposition, serialized: object, *,
    ticket_id: str, checkpoint: str, control_head: str, current_spec: str,
    runner: Runner,
) -> None:
    """Prove pending prompt/transfer input is the exact retained decision."""
    consumed = restore_review_binding(
        serialized, ticket_id=ticket_id, execution_id=disposition.execution_id,
        checkpoint=checkpoint, control_head=control_head,
    )
    if (
        disposition.artifact_blob is None
        or disposition.artifact_publication != consumed.publication
        or disposition.transitions[:len(consumed.transition)] != consumed.transition
        or disposition.current_spec_blob != current_spec
    ):
        raise ReviewProvenanceError("pending rework differs from retained decision")
    observed = read_object(repo, disposition.artifact_blob, runner=runner)
    if observed != ("blob", consumed.content):
        raise ReviewProvenanceError("pending rework input differs from its artifact")


def _same_blob(
    repo: Path, older: str, older_path: str, newer: str, newer_path: str, runner: Runner
) -> bool:
    original = path_object(repo, older, older_path, runner=runner)
    current = path_object(repo, newer, newer_path, runner=runner)
    return original is not None and original == current


def _transition(
    repo: Path,
    head: str,
    lifecycle: str,
    ticket_id: str,
    *,
    workflow_paths: Mapping[str, str],
    artifact_path: str,
    runner: Runner,
) -> tuple[tuple[str, ...], str | None]:
    paths = {state: f"{path}/{ticket_id}.md" for state, path in workflow_paths.items()}
    review, todo, backlog = paths["review"], paths["todo"], paths["backlog"]
    canonical_paths = set(paths.values())
    try:
        if any(
            path_object(repo, lifecycle, path, runner=runner) is not None
            for path in canonical_paths - {review}
        ):
            raise ReviewProvenanceError("review disposition history is conflicting")
        interval = review_interval(
            repo, lifecycle, head, tuple(paths.values()) + (artifact_path,),
            runner=runner,
        )
        if interval is None:
            raise ReviewProvenanceError(
                "review disposition history is not a linear first-parent chain"
            )
        transitions: list[str] = []
        deferred = False
        current_spec = path_object(repo, lifecycle, review, runner=runner)
        artifact_commit: str | None = None
        for commit, previous, relevant in interval:
            changes = set(
                commit_changes(repo, commit, runner=runner)
                if not transitions else relevant
            )
            if f"A\t{artifact_path}" in changes:
                if artifact_commit is not None:
                    raise ReviewProvenanceError(
                        "review artifact publication is ambiguous"
                    )
                artifact_commit = commit
            workflow = {
                item for item in changes if item.partition("\t")[2] in canonical_paths
            }
            # Only the initial review disposition must occupy its own commit.
            # Later scheduling moves are checked against the target's paths.
            destination = decision_target(
                changes, review, artifact_path, (todo, backlog),
            )
            if destination is not None:
                if transitions:
                    raise ReviewProvenanceError(
                        "review disposition history is conflicting"
                    )
                if (
                    current_spec is None
                    or path_object(repo, commit, destination, runner=runner)
                    != current_spec
                ):
                    kind = "deferral" if destination == backlog else "disposition"
                    raise ReviewProvenanceError(
                        f"ticket specification changed during rework {kind}"
                    )
                transitions.append(commit)
                deferred = destination == backlog
            elif workflow:
                step = None
                if transitions and current_spec is not None:
                    step = rework_continuation(
                        repo, previous, commit, todo, backlog, current_spec,
                        "deferred" if deferred else "applicable", workflow,
                        runner=runner,
                    )
                if step is None:
                    raise ReviewProvenanceError(
                        "review disposition history is conflicting"
                    )
                applicability, current_spec = step
                deferred = applicability != "promoted"
                # Historical bindings record moves, not backlog amendments.
                if applicability != "amended":
                    transitions.append(commit)
        if not transitions or deferred:
            raise ReviewProvenanceError(
                "reviewed execution has no proven rework transition"
            )
        return tuple(transitions), artifact_commit
    except (GitObservationError, GitAncestryError) as error:
        raise ReviewProvenanceError(
            "cannot inspect curator review disposition history"
        ) from error


def resolve_rework_review(
    repo: Path,
    head: str,
    lifecycle: str,
    report: ExecutionReport,
    *,
    workflow_paths: Mapping[str, str],
    runner: Runner,
) -> ReviewBinding:
    """Resolve the immutable review bound to one rejected execution."""
    return _resolve_rework_review(
        repo, head, lifecycle, report, workflow_paths=workflow_paths,
        runner=runner, amended=False,
    )


def resolve_amended_rework_review(
    repo: Path, head: str, lifecycle: str, report: ExecutionReport, *,
    workflow_paths: Mapping[str, str], runner: Runner,
) -> ReviewBinding:
    """Resolve historical feedback for a separately deferred amendment."""
    return _resolve_rework_review(
        repo, head, lifecycle, report, workflow_paths=workflow_paths,
        runner=runner, amended=True,
    )


def _resolve_rework_review(
    repo: Path, head: str, lifecycle: str, report: ExecutionReport, *,
    workflow_paths: Mapping[str, str], runner: Runner,
    amended: bool,
) -> ReviewBinding:
    if report.result.transport_error is not None or not report.result.egress_ok:
        raise ReviewProvenanceError(
            "failed worker execution cannot be attributed curator feedback"
        )
    artifact = f"reviews/{report.ticket_id}/{report.execution_id}.md"
    transitions, transition_publication = _transition(
        repo,
        head,
        lifecycle,
        report.ticket_id,
        workflow_paths=workflow_paths,
        artifact_path=artifact,
        runner=runner,
    )
    # A review published with the disposition describes the specification in
    # review at that boundary.  A later backlog amendment is a valid Git
    # transition, but it does not retroactively make that review a decision on
    # the amended specification.  Until current-spec review is bound by the
    # owner, do not admit it as ordinary rework.
    try:
        same_specification = _same_blob(
            repo, lifecycle, f"{workflow_paths['review']}/{report.ticket_id}.md",
            head, f"{workflow_paths['todo']}/{report.ticket_id}.md", runner,
        )
    except GitObservationError as error:
        raise ReviewProvenanceError(
            "cannot verify the specification covered by curator review"
        ) from error
    if not same_specification and not amended:
        raise ReviewProvenanceError(
            "ticket specification changed after curator review; current-spec "
            "review binding is required before rework admission"
        )
    if amended and (same_specification or len(transitions) < 2):
        raise ReviewProvenanceError(
            "amended continuation requires a separate backlog deferral and amendment"
        )
    try:
        content = read_path(repo, head, artifact, runner=runner)
        publication = file_history_commit(repo, head, artifact, runner=runner)
    except GitObservationError as error:
        raise ReviewProvenanceError(
            "cannot read current curator review artifact"
        ) from error
    if content is None:
        if publication is not None or transition_publication is not None:
            raise ReviewProvenanceError("curator review artifact is missing or deleted")
        raise ReviewProvenanceError(
            "curator review feedback is missing; explicitly dispose of this "
            "pre-protocol rework outside the runtime, or publish a valid review "
            "artifact with a new review disposition"
        )
    validate_review_content(content, report, "rework")
    encoded = content.encode("utf-8")
    if publication is None:
        raise ReviewProvenanceError(
            "curator review publication is ambiguous or mutable"
        )
    if publication != transition_publication or publication != transitions[0]:
        raise ReviewProvenanceError(
            "curator review was not published with its review disposition"
        )
    return ReviewBinding(
        content,
        artifact,
        publication,
        transitions,
        hashlib.sha256(encoded).hexdigest(),
    )


__all__ = [
    "MAX_REVIEW_BYTES",
    "ReviewBinding",
    "ReviewProvenanceError",
    "restore_review_binding",
    "resolve_rework_review",
    "resolve_amended_rework_review",
    "review_header",
]
