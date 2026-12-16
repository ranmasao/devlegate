# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Shared review rules, historical discovery and retained binding integrity."""

import hashlib
import json
import subprocess
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from devlegate import runtime
from devlegate.execution_result import ExecutionReport, build_execution_report
from devlegate.git import run_git
from devlegate.review_provenance import (
    ReviewProvenanceError,
    _transition,
    advance_review_disposition,
    resolve_rework_review,
    restore_review_binding,
)
from devlegate.worker_egress import WorkerClaim, WorkerRunResult

WORKFLOW = {state: state for state in (
    "review", "todo", "backlog", "accepted", "done", "abandoned",
)}


def _binding():
    ticket_id = "TASK-088"
    execution_id = "a" * 32
    checkpoint = "b" * 40
    control = "c" * 40
    content = (
        "<!-- devlegate-review-v1\n"
        f"ticket: {ticket_id}\n"
        f"execution: {execution_id}\n"
        f"checkpoint: {checkpoint}\n"
        f"control: {control}\n"
        "disposition: rework\n"
        "-->\n"
        "Preserve the worker changes.\n"
    )
    return {
        "content": content,
        "path": f"reviews/{ticket_id}/{execution_id}.md",
        "publication": "d" * 40,
        "transition": ["d" * 40],
        "sha256": hashlib.sha256(content.encode()).hexdigest(),
    }, ticket_id, execution_id, checkpoint, control


def test_acceptance_binding_is_opt_in_and_cannot_authorize_ordinary_rework():
    binding, ticket_id, execution_id, checkpoint, control = _binding()
    binding["content"] = binding["content"].replace("disposition: rework",
                                                "disposition: accept")
    binding["sha256"] = hashlib.sha256(binding["content"].encode()).hexdigest()
    arguments = dict(ticket_id=ticket_id, execution_id=execution_id,
                     checkpoint=checkpoint, control_head=control)
    with pytest.raises(ReviewProvenanceError, match="attribution"):
        restore_review_binding(binding, **arguments)
    assert restore_review_binding(binding, **arguments, disposition="accept").content


@pytest.mark.parametrize("damage", ["unknown", "missing", "transition", "digest"])
def test_restore_review_binding_rejects_malformed_evidence(damage):
    binding, ticket_id, execution_id, checkpoint, control = _binding()
    if damage == "unknown":
        binding["unexpected"] = None
    elif damage == "missing":
        del binding["path"]
    elif damage == "transition":
        binding["transition"] = ["not-a-commit"]
    else:
        binding["sha256"] = "0" * 64

    with pytest.raises(ReviewProvenanceError):
        restore_review_binding(
            binding,
            ticket_id=ticket_id,
            execution_id=execution_id,
            checkpoint=checkpoint,
            control_head=control,
        )


@pytest.mark.parametrize(
    "route", [("todo",), ("backlog", "todo"), ("todo", "backlog", "todo")]
)
def test_real_git_rework_transitions(tmp_path, route):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True, capture_output=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    for name in ("review", "todo", "backlog", "reviews/TASK-1"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "review/TASK-1.md").write_text("ticket\n")
    git("add", ".")
    git("commit", "-qm", "lifecycle")
    lifecycle = git("rev-parse", "HEAD")
    source = "review"
    commits = []
    for index, target in enumerate(route):
        git("mv", f"{source}/TASK-1.md", f"{target}/TASK-1.md")
        if index == 0:
            (tmp_path / "reviews/TASK-1/review.md").write_text("feedback\n")
            git("add", ".")
        git("commit", "-qm", f"move to {target}")
        commits.append(git("rev-parse", "HEAD"))
        if index == 0 and len(route) == 3:
            (tmp_path / "failed-report.json").write_text("failed\n")
            git("add", ".")
            git("commit", "-qm", "failed attempt")
        source = target
    transition, publication = _transition(
        tmp_path, git("rev-parse", "HEAD"), lifecycle, "TASK-1",
        workflow_paths=WORKFLOW,
        artifact_path="reviews/TASK-1/review.md", runner=run_git,
    )
    assert transition == tuple(commits)
    assert publication == commits[0]


def test_real_git_deferred_rework_allows_separate_backlog_amendment(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True, capture_output=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    for name in ("review", "todo", "backlog", "reviews/TASK-1"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "review/TASK-1.md").write_text("reviewed specification\n")
    git("add", ".")
    git("commit", "-qm", "lifecycle")
    lifecycle = git("rev-parse", "HEAD")
    git("mv", "review/TASK-1.md", "backlog/TASK-1.md")
    (tmp_path / "reviews/TASK-1/review.md").write_text("rework\n")
    git("add", ".")
    git("commit", "-qm", "defer review")
    deferral = git("rev-parse", "HEAD")
    (tmp_path / "backlog/TASK-1.md").write_text("amended specification\n")
    git("add", ".")
    git("commit", "-qm", "amend backlog")
    git("mv", "backlog/TASK-1.md", "todo/TASK-1.md")
    git("commit", "-qm", "schedule")
    scheduled = git("rev-parse", "HEAD")

    transition, publication = _transition(
        tmp_path, scheduled, lifecycle, "TASK-1", workflow_paths=WORKFLOW,
        artifact_path="reviews/TASK-1/review.md", runner=run_git,
    )
    assert transition == (deferral, scheduled)
    assert publication == deferral


def test_real_git_amended_rework_does_not_rebind_historical_review(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True, capture_output=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    for name in ("review", "todo", "backlog", "reviews/TASK-1"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "review/TASK-1.md").write_text("B0\n")
    git("add", ".")
    git("commit", "-qm", "lifecycle")
    lifecycle = git("rev-parse", "HEAD")
    report = SimpleNamespace(
        ticket_id="TASK-1", execution_id="a" * 32,
        workspace_head="b" * 40, control_head="c" * 40,
        result=SimpleNamespace(egress_ok=True, transport_error=None),
    )
    artifact = tmp_path / f"reviews/TASK-1/{report.execution_id}.md"
    artifact.write_text(
        "<!-- devlegate-review-v1\n"
        f"ticket: {report.ticket_id}\n"
        f"execution: {report.execution_id}\n"
        f"checkpoint: {report.workspace_head}\n"
        f"control: {report.control_head}\n"
        "disposition: rework\n-->\nReview of B0.\n"
    )
    git("mv", "review/TASK-1.md", "backlog/TASK-1.md")
    git("add", ".")
    git("commit", "-qm", "publish B0 review and defer")
    (tmp_path / "backlog/TASK-1.md").write_text("B1\n")
    git("add", ".")
    git("commit", "-qm", "amend")
    git("mv", "backlog/TASK-1.md", "todo/TASK-1.md")
    git("commit", "-qm", "schedule")

    with pytest.raises(ReviewProvenanceError, match="current-spec review binding"):
        resolve_rework_review(
            tmp_path, git("rev-parse", "HEAD"), lifecycle, report,
            workflow_paths=WORKFLOW,
            runner=run_git,
        )
    assert artifact.read_text().endswith("Review of B0.\n")
    assert (tmp_path / "todo/TASK-1.md").read_text() == "B1\n"


class _PublicationStore:
    def __init__(self, pairs):
        self._pairs = pairs

    def live_publications(self, ticket_id):
        return tuple(publication for publication, _ in self._pairs)


def _publication_engine(pairs):
    by_execution = {report.execution_id: (publication, report)
                    for publication, report in pairs}
    return SimpleNamespace(
        control_worktree=Path("."), _git_runtime=run_git, _state={},
        _runtime_store=_PublicationStore(pairs),
        _published_report=lambda execution_id: by_execution[execution_id],
    )


def test_transport_failure_is_not_selected_as_reviewed():
    report = SimpleNamespace(
        ticket_id="TASK-1",
        execution_id="a" * 32,
        result=SimpleNamespace(egress_ok=True, transport_error="oversized event"),
    )
    publication = SimpleNamespace(
        execution_id=report.execution_id, publication_kind="report-only",
        publication_commit="b" * 40, control_head="c" * 40,
    )
    engine = _publication_engine([(publication, report)])
    assert (
        runtime.ServiceEngine._latest_reviewed_rework_report(engine, "TASK-1")
        is None
    )


@pytest.mark.parametrize(
    "transport_error, egress_ok", [("oversized event", True), (None, False)]
)
def test_review_resolver_rejects_failed_generation(
    tmp_path, transport_error, egress_ok
):
    report = SimpleNamespace(
        result=SimpleNamespace(transport_error=transport_error, egress_ok=egress_ok)
    )
    with pytest.raises(ReviewProvenanceError, match="failed worker execution"):
        resolve_rework_review(
            tmp_path, "head", "lifecycle", report,
            workflow_paths=WORKFLOW,
            runner=run_git,
        )


def test_historical_review_survives_later_failed_attempt(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True, capture_output=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    for directory in (
        "review", "todo", "backlog", "reviews/TASK-1", "executions/TASK-1"
    ):
        (tmp_path / directory).mkdir(parents=True, exist_ok=True)
    (tmp_path / "review/TASK-1.md").write_text("canonical ticket\n")
    git("add", ".")
    git("commit", "-qm", "initial ticket")
    control = git("rev-parse", "HEAD")
    git("update-ref", "refs/heads/checkpoint-reviewed", control)
    claim = WorkerClaim("completed", "done", (), ())
    reviewed = build_execution_report(
        ticket_id="TASK-1", execution_id="a" * 32, code_base_head=control,
        workspace_head=control, control_head=control, execution_branch="work/TASK-1",
        execution_path=str(tmp_path / "work"),
        run=WorkerRunResult(0, None, claim, None),
    )
    report_path = tmp_path / f"executions/TASK-1/{reviewed.execution_id}.json"
    report_path.write_text(reviewed.to_json())
    git("add", ".")
    git("commit", "-qm", "publish reviewed execution")
    lifecycle = git("rev-parse", "HEAD")
    feedback = (
        "<!-- devlegate-review-v1\n"
        f"ticket: {reviewed.ticket_id}\n"
        f"execution: {reviewed.execution_id}\n"
        f"checkpoint: {reviewed.workspace_head}\n"
        f"control: {reviewed.control_head}\n"
        "disposition: rework\n-->\nExact historical feedback.\n"
    )
    artifact = tmp_path / f"reviews/TASK-1/{reviewed.execution_id}.md"
    artifact.write_text(feedback)
    git("mv", "review/TASK-1.md", "todo/TASK-1.md")
    git("add", ".")
    git("commit", "-qm", "publish review and rework")
    publication = git("rev-parse", "HEAD")
    failed = build_execution_report(
        ticket_id="TASK-1", execution_id="b" * 32, code_base_head=control,
        workspace_head=publication, control_head=publication,
        execution_branch="work/TASK-1", execution_path=str(tmp_path / "work"),
        run=WorkerRunResult(0, "oversized event", claim, None),
    )
    git("update-ref", "refs/heads/checkpoint-failed", failed.workspace_head)
    failed_path = tmp_path / f"executions/TASK-1/{failed.execution_id}.json"
    failed_path.write_text(failed.to_json())
    git("add", ".")
    git("commit", "-qm", "publish failed execution")
    git("mv", "todo/TASK-1.md", "backlog/TASK-1.md")
    git("commit", "-qm", "defer")
    deferred = git("rev-parse", "HEAD")
    git("mv", "backlog/TASK-1.md", "todo/TASK-1.md")
    git("commit", "-qm", "requeue")
    head = git("rev-parse", "HEAD")
    refs = git("show-ref")
    evidence = {
        path: path.read_bytes() for path in (report_path, failed_path, artifact)
    }

    reviewed = ExecutionReport.from_dict(json.loads(report_path.read_text()))
    failed = ExecutionReport.from_dict(json.loads(failed_path.read_text()))
    assert failed.result.egress_ok and failed.result.transport_error is not None
    binding = resolve_rework_review(
        tmp_path, head, lifecycle, reviewed,
        workflow_paths=WORKFLOW, runner=run_git,
    )
    assert binding.content == feedback
    assert binding.path == str(artifact.relative_to(tmp_path))
    assert binding.publication == publication
    assert binding.transition == (publication, deferred, head)
    with pytest.raises(ReviewProvenanceError, match="failed worker execution"):
        resolve_rework_review(
            tmp_path, head, lifecycle, failed,
            workflow_paths=WORKFLOW, runner=run_git,
        )
    assert git("show-ref") == refs
    assert git("status", "--porcelain") == ""
    assert {path: path.read_bytes() for path in evidence} == evidence
    assert (tmp_path / "todo/TASK-1.md").read_text() == "canonical ticket\n"


def test_failed_execution_does_not_fall_back_to_older_review():
    failed = SimpleNamespace(
        ticket_id="TASK-1", execution_id="a" * 32,
        result=SimpleNamespace(egress_ok=True, transport_error="oversized event"),
    )
    older = SimpleNamespace(
        ticket_id="TASK-1", execution_id="b" * 32,
        result=SimpleNamespace(egress_ok=True, transport_error=None),
    )
    engine = _publication_engine([
        (SimpleNamespace(
            execution_id=failed.execution_id, publication_kind="report-only",
            publication_commit="c" * 40, control_head="c" * 40,
        ), failed),
        (SimpleNamespace(
            execution_id=older.execution_id, publication_kind="review",
            publication_commit="d" * 40, control_head="d" * 40,
        ), older),
    ])
    with pytest.raises(runtime.WorkflowBlockedError, match="continuation ownership"):
        runtime.ServiceEngine._latest_reviewed_rework_report(engine, "TASK-1")


@pytest.mark.parametrize(("damage", "reason"), [
    ("deleted", "missing or deleted"),
    ("modified", "not published with its review disposition"),
    ("ticket", "changed during rework deferral"),
    ("reschedule_edit", "changed after rework deferral"),
    ("out_of_order", "review disposition history is conflicting"),
    ("duplicate", "review disposition history is conflicting"),
    ("preexisting_duplicate", "review disposition history is conflicting"),
    ("attribution", "attribution does not match"),
    ("non_atomic", "review disposition history is conflicting"),
])
def test_real_git_rework_rejects_damaged_evidence(tmp_path, damage, reason):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True, capture_output=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    for name in (*WORKFLOW, "reviews/TASK-1"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "review/TASK-1.md").write_text("original ticket\n")
    (tmp_path / "backlog/TASK-2.md").write_text("independent ticket\n")
    if damage == "preexisting_duplicate":
        (tmp_path / "done/TASK-1.md").write_text("duplicate ticket\n")
    git("add", ".")
    git("commit", "-qm", "lifecycle")
    lifecycle = git("rev-parse", "HEAD")
    report = SimpleNamespace(
        ticket_id="TASK-1", execution_id="a" * 32,
        workspace_head="b" * 40, control_head="c" * 40,
        result=SimpleNamespace(egress_ok=True, transport_error=None),
    )
    artifact = tmp_path / f"reviews/TASK-1/{report.execution_id}.md"
    artifact.write_text(
        "<!-- devlegate-review-v1\n"
        f"ticket: {report.ticket_id}\n"
        f"execution: {report.execution_id}\n"
        f"checkpoint: {report.workspace_head}\n"
        f"control: {report.control_head}\n"
        "disposition: rework\n-->\nOriginal feedback.\n"
    )
    if damage == "attribution":
        artifact.write_text(artifact.read_text().replace(report.execution_id, "f" * 32))
    if damage == "non_atomic":
        git("mv", "backlog/TASK-2.md", "todo/TASK-2.md")
    git("mv", "review/TASK-1.md", "todo/TASK-1.md")
    git("add", ".")
    git("commit", "-qm", "publish review")
    if damage == "deleted":
        git("rm", str(artifact.relative_to(tmp_path)))
    elif damage == "modified":
        artifact.write_text(artifact.read_text() + "Changed feedback.\n")
        git("add", ".")
    git("mv", "todo/TASK-1.md", "backlog/TASK-1.md")
    if damage != "non_atomic":
        git("mv", "backlog/TASK-2.md", "todo/TASK-2.md")
    if damage == "ticket":
        (tmp_path / "backlog/TASK-1.md").write_text("changed ticket\n")
    if damage == "duplicate":
        (tmp_path / "accepted/TASK-1.md").write_text("duplicate ticket\n")
    git("add", ".")
    git("commit", "-qm", "defer")
    if damage == "duplicate":
        # Even a transient conflicting path must block a clean final tree.
        git("rm", "accepted/TASK-1.md")
    destination = "review" if damage == "out_of_order" else "todo"
    git("mv", "backlog/TASK-1.md", f"{destination}/TASK-1.md")
    if damage == "reschedule_edit":
        (tmp_path / "todo/TASK-1.md").write_text("changed ticket\n")
    git("add", ".")
    git("commit", "-qm", "reschedule")
    with pytest.raises(ReviewProvenanceError, match=reason):
        resolve_rework_review(
            tmp_path, git("rev-parse", "HEAD"), lifecycle, report,
            workflow_paths=WORKFLOW,
            runner=run_git,
        )


def test_advance_review_disposition_observes_only_clean_linear_interval(tmp_path):
    from devlegate.runtime_store import ReviewDisposition

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True,
            capture_output=True,
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "todo").mkdir()
    (tmp_path / "todo/TASK-1.md").write_text("spec\n")
    (tmp_path / "unrelated.txt").write_text("one\n")
    git("add", ".")
    git("commit", "-qm", "admission")
    admission = git("rev-parse", "HEAD")
    (tmp_path / "unrelated.txt").write_text("two\n")
    git("add", ".")
    git("commit", "-qm", "unrelated forward change")
    unrelated = git("rev-parse", "HEAD")
    (tmp_path / "todo/TASK-1.md").write_text("amended\n")
    git("add", ".")
    git("commit", "-qm", "relevant change")
    relevant = git("rev-parse", "HEAD")
    git("checkout", "-q", "-b", "side", unrelated)
    (tmp_path / "side.txt").write_text("side\n")
    git("add", ".")
    git("commit", "-qm", "side")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "merge", "side")
    merged = git("rev-parse", "HEAD")

    stored = ReviewDisposition(
        "execution", "rework", "d" * 40, "e" * 40, "f" * 40, None, None,
        ("d" * 40,), "applicable", admission,
    )
    advance = partial(
        advance_review_disposition, tmp_path, ticket_id="TASK-1",
        workflow_paths=WORKFLOW, runner=run_git,
    )
    advanced = advance(stored, head=unrelated)
    assert advanced is not None and advanced.verified_through == unrelated
    assert advance(stored, head=relevant) is None
    assert advance(advanced, head=relevant) is None
    assert advance(stored, head=merged) is None


def test_advance_review_disposition_tracks_legal_moves_and_damage(tmp_path):
    from devlegate.review_provenance import (
        require_consumed_review,
        retained_rework_binding,
    )
    from devlegate.runtime_store import (
        AdmissionRequest,
        ReportPublication,
        ResourceAuthorization,
        ReviewDisposition,
        SQLiteRuntimeStore,
    )

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, text=True,
            capture_output=True,
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    for name in ("todo", "backlog", "review", "reviews/TASK-1"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "todo/TASK-1.md").write_text("spec\n")
    artifact = tmp_path / "reviews/TASK-1/execution.md"
    artifact.write_text("# REWORK\nfeedback\n")
    (tmp_path / "unrelated.txt").write_text("one\n")
    git("add", ".")
    git("commit", "-qm", "admission")
    admission = git("rev-parse", "HEAD")
    spec = git("rev-parse", f"{admission}:todo/TASK-1.md")
    artifact_blob = git("rev-parse", f"{admission}:reviews/TASK-1/execution.md")

    def commit(message):
        git("add", "-A")
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    (tmp_path / "unrelated.txt").write_text("two\n")
    unrelated = commit("unrelated")
    git("mv", "todo/TASK-1.md", "backlog/TASK-1.md")
    deferred = commit("defer")
    (tmp_path / "backlog/TASK-1.md").write_text("amended spec\n")
    amended = commit("amend")
    (tmp_path / "unrelated.txt").write_text("three\n")
    commit("unrelated again")
    git("mv", "backlog/TASK-1.md", "todo/TASK-1.md")
    promoted = commit("promote")
    amended_spec = git("rev-parse", f"{promoted}:todo/TASK-1.md")
    artifact.write_text("tampered\n")
    commit("damage artifact")
    artifact.write_text("# REWORK\nfeedback\n")
    restored = commit("restore artifact")
    git("rm", "reviews/TASK-1/execution.md")
    commit("remove artifact")
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text("# REWORK\nfeedback\n")
    readded = commit("readd artifact")
    git("checkout", "-q", "-b", "side", unrelated)
    (tmp_path / "side.txt").write_text("side\n")
    side = commit("side")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "merge", side)
    merged = git("rev-parse", "HEAD")

    stored = ReviewDisposition(
        "execution", "rework", admission, spec, spec, admission, artifact_blob,
        (admission,), "applicable", admission,
    )
    advance = partial(
        advance_review_disposition, tmp_path, ticket_id="TASK-1",
        workflow_paths=WORKFLOW, runner=run_git,
    )

    unchanged = advance(stored, head=admission)
    assert unchanged == stored
    seen = advance(stored, head=unrelated)
    assert seen is not None and seen.verified_through == unrelated
    continued = advance(stored, head=promoted)
    assert continued is not None
    assert continued.applicability == "promoted"
    assert continued.current_spec_blob == amended_spec
    assert continued.verified_through == promoted
    assert continued.transitions == (admission, deferred, amended, promoted)
    assert advance(stored, head=deferred).applicability == "deferred"
    assert advance(stored, head=amended).applicability == "amended"
    # Persist the actual Git verifier's projections, not manufactured legal steps.
    store = SQLiteRuntimeStore(tmp_path / "state", "project")
    store.admit(
        {"phase": "agent_pending", "execution_id": "execution",
         "execution_resource_generation": "1" * 64},
        AdmissionRequest("execution", "TASK-1", admission, spec, "a" * 40),
        expected_revision="missing",
        resource=ResourceAuthorization(
            "1" * 64, "execution", "TASK-1", "a" * 40, "/repo/.git",
            "/work/TASK-1/" + "1" * 64,
            "refs/heads/devlegate/work/TASK-1/" + "1" * 64,
            "origin", "/remote", None, False,
        ),
    )
    store.replace(
        {"phase": "idle"}, publications=(ReportPublication(
            "execution", admission, "b" * 40, None, None, "review", spec,
            "a" * 40, "a" * 40, admission, "completed",
        ),), dispositions=(stored,),
    )
    for head in (unrelated, deferred, promoted, promoted):
        verified = advance(store.disposition("execution"), head=head)
        assert verified is not None
        store.replace(store.load(), expected_revision=store.observe()[1],
                      dispositions=(verified,))
    reopened = SQLiteRuntimeStore(tmp_path / "state", "project")
    assert reopened.disposition("execution") == continued
    consumed = retained_rework_binding(tmp_path, stored, "TASK-1", runner=run_git)
    current = retained_rework_binding(tmp_path, continued, "TASK-1", runner=run_git)
    assert consumed.transition == (admission,)
    assert current.transition == (admission, deferred, amended, promoted)
    assert current.content == consumed.content == "# REWORK\nfeedback\n"
    require_consumed_review(
        tmp_path, reopened.disposition("execution"), consumed.as_dict(),
        ticket_id="TASK-1", checkpoint="a" * 40, control_head=admission,
        current_spec=amended_spec, runner=run_git,
    )
    for changed in (
        {**consumed.as_dict(), "transition": [admission, promoted]},
        {**current.as_dict(), "transition": [admission, amended, deferred, promoted]},
    ):
        with pytest.raises(ReviewProvenanceError, match="differs from retained"):
            require_consumed_review(
                tmp_path, continued, changed, ticket_id="TASK-1", checkpoint="a" * 40,
                control_head=admission, current_spec=amended_spec, runner=run_git,
            )
    with pytest.raises(ReviewProvenanceError, match="differs from retained"):
        require_consumed_review(
            tmp_path, continued, current.as_dict(), ticket_id="TASK-1",
            checkpoint="a" * 40, control_head=admission, current_spec=spec,
            runner=run_git,
        )
    with reopened._connect(read_only=True) as connection:
        assert connection.execute(
            "SELECT position, commit_id FROM review_transition "
            "WHERE execution_id = 'execution' ORDER BY position",
        ).fetchall() == list(enumerate(continued.transitions))
    for damaged in (restored, readded, merged):
        assert advance(stored, head=damaged) is None
