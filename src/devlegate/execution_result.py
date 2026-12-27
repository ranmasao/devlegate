# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Devlegate-owned interpretation and durable reports for worker executions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from devlegate.worker_egress import WorkerClaim, WorkerRunResult


class ExecutionReportError(ValueError):
    """Raised when an execution result or report is invalid."""


_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_CONCLUSIONS = {"completed", "incomplete", "blocked", "failed"}
_REPORT_SCHEMA = "devlegate.execution-report.v1"


@dataclass(frozen=True)
class ExecutionResult:
    process_returncode: int
    transport_error: str | None
    egress_error: str | None
    claim: WorkerClaim | None
    conclusion: str
    questions: tuple[str, ...]
    remaining: tuple[str, ...]
    reason: str
    process_started: bool = True

    @property
    def egress_ok(self) -> bool:
        return self.egress_error is None and self.claim is not None


@dataclass(frozen=True)
class ExecutionReport:
    execution_id: str
    ticket_id: str
    code_base_head: str
    control_head: str
    execution_branch: str
    execution_path: str
    workspace_head: str | None
    result: ExecutionResult
    report_artifact: str | None = None
    report_sha256: str | None = None
    resource_generation: str | None = None
    publication_remote: str | None = None
    publication_ref: str | None = None

    @property
    def schema(self) -> str:
        return _REPORT_SCHEMA

    def as_dict(self) -> dict[str, object]:
        claim = self.result.claim
        payload: dict[str, object] = {
            "schema": self.schema,
            "execution_id": self.execution_id,
            "ticket_id": self.ticket_id,
            "code_base_head": self.code_base_head,
            "control_head": self.control_head,
            "execution_branch": self.execution_branch,
            "execution_path": self.execution_path,
            "workspace_head": self.workspace_head,
            "process_returncode": self.result.process_returncode,
            "process_started": self.result.process_started,
            "transport_error": self.result.transport_error,
            "transport_ok": self.result.transport_error is None,
            "egress_error": self.result.egress_error,
            "egress_ok": self.result.egress_ok,
            "worker_claim": (
                {
                    "outcome": claim.outcome,
                    "summary": claim.summary,
                    "remaining": list(claim.remaining),
                    "questions": list(claim.questions),
                    "report": claim.report,
                }
                if claim is not None
                else None
            ),
            "conclusion": self.result.conclusion,
            "questions": list(self.result.questions),
            "remaining": list(self.result.remaining),
            "reason": self.result.reason,
            "report_artifact": self.report_artifact,
            "report_sha256": self.report_sha256,
        }
        if self.resource_generation is not None:
            payload["resource_generation"] = self.resource_generation
        if self.publication_ref is not None:
            payload["publication_remote"] = self.publication_remote
            payload["publication_ref"] = self.publication_ref
        return payload

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2, sort_keys=True) + "\n"

    @classmethod
    def from_dict(cls, payload: object) -> ExecutionReport:
        if not isinstance(payload, dict):
            raise ExecutionReportError("execution report must be an object")
        required = {
            "schema",
            "execution_id",
            "ticket_id",
            "code_base_head",
            "control_head",
            "execution_branch",
            "execution_path",
            "workspace_head",
            "process_returncode",
            "transport_error",
            "transport_ok",
            "egress_error",
            "egress_ok",
            "worker_claim",
            "conclusion",
            "questions",
            "remaining",
            "reason",
        }
        optional = {
            "report_artifact", "report_sha256", "process_started",
            "resource_generation", "publication_remote", "publication_ref",
        }
        if not required.issubset(payload) or set(payload) - required - optional:
            raise ExecutionReportError("execution report fields are invalid")
        if payload["schema"] != _REPORT_SCHEMA:
            raise ExecutionReportError("unsupported execution report schema")
        strings = (
            "execution_id",
            "ticket_id",
            "code_base_head",
            "control_head",
            "execution_branch",
            "execution_path",
            "reason",
        )
        if not all(isinstance(payload[field], str) for field in strings):
            raise ExecutionReportError("execution report identity fields are invalid")
        for field in ("execution_id", "ticket_id"):
            if not _IDENTIFIER.fullmatch(payload[field]):
                raise ExecutionReportError(f"invalid execution report {field}")
        if payload["workspace_head"] is not None and not isinstance(
            payload["workspace_head"], str
        ):
            raise ExecutionReportError("execution report workspace head is invalid")
        report_artifact = payload.get("report_artifact")
        report_sha256 = payload.get("report_sha256")
        resource_generation = payload.get("resource_generation")
        publication_remote = payload.get("publication_remote")
        publication_ref = payload.get("publication_ref")
        if (publication_remote is None) != (publication_ref is None) or (
            publication_ref is not None and (
                not isinstance(publication_remote, str) or not publication_remote
                or not isinstance(publication_ref, str)
                or not publication_ref.startswith("refs/heads/")
                or any(c.isspace() or ord(c) < 32 for c in publication_ref)
            )
        ):
            raise ExecutionReportError(
                "execution report publication locator is invalid",
            )
        if resource_generation is not None and (
            not isinstance(resource_generation, str)
            or not re.fullmatch(r"[0-9a-f]{64}", resource_generation)
        ):
            raise ExecutionReportError(
                "execution report resource generation is invalid"
            )
        if report_artifact is not None and not isinstance(
            report_artifact, str
        ):
            raise ExecutionReportError("execution report artifact is invalid")
        if report_artifact not in {
            None,
            f"executions/{payload['ticket_id']}/{payload['execution_id']}.md",
        }:
            raise ExecutionReportError("execution report artifact identity is invalid")
        if report_sha256 is not None and not isinstance(
            report_sha256, str
        ):
            raise ExecutionReportError("execution report digest is invalid")
        if not isinstance(payload["process_returncode"], int) or isinstance(
            payload["process_returncode"], bool
        ):
            raise ExecutionReportError("execution report process status is invalid")
        process_started = payload.get("process_started", True)
        if not isinstance(process_started, bool):
            raise ExecutionReportError("execution report process provenance is invalid")
        if not isinstance(payload["transport_error"], (str, type(None))):
            raise ExecutionReportError("execution report transport error is invalid")
        if not isinstance(payload["egress_error"], (str, type(None))):
            raise ExecutionReportError("execution report egress error is invalid")
        if not isinstance(payload["transport_ok"], bool) or payload["transport_ok"] != (
            payload["transport_error"] is None
        ):
            raise ExecutionReportError(
                "execution report transport status is inconsistent"
            )
        claim_payload = payload["worker_claim"]
        claim = _parse_claim(claim_payload) if claim_payload is not None else None
        has_report = claim is not None and claim.report is not None
        if (report_artifact is None) != (not has_report) or (
            report_sha256 is None
        ) != (not has_report):
            raise ExecutionReportError(
                "execution report artifact binding is inconsistent"
            )
        if has_report and report_sha256 != hashlib.sha256(
            claim.report.encode("utf-8")
        ).hexdigest():
            raise ExecutionReportError("execution report digest is inconsistent")
        if not isinstance(payload["egress_ok"], bool) or payload["egress_ok"] != (
            claim is not None and payload["egress_error"] is None
        ):
            raise ExecutionReportError("execution report egress status is inconsistent")
        conclusion = payload["conclusion"]
        if not isinstance(conclusion, str) or conclusion not in _CONCLUSIONS:
            raise ExecutionReportError("execution report conclusion is invalid")
        questions = _strings(payload["questions"], "questions")
        remaining = _strings(payload["remaining"], "remaining")
        if claim is None and (questions or remaining):
            raise ExecutionReportError(
                "execution report has semantic data without claim"
            )
        if claim is not None and (
            questions != claim.questions or remaining != claim.remaining
        ):
            raise ExecutionReportError("execution report claim data is inconsistent")
        expected_conclusion, expected_reason = _canonical_result(
            payload["process_returncode"],
            payload["transport_error"],
            payload["egress_error"],
            claim,
            process_started,
        )
        if conclusion != expected_conclusion:
            raise ExecutionReportError("execution report conclusion is inconsistent")
        if payload["reason"] != expected_reason:
            raise ExecutionReportError("execution report reason is inconsistent")
        result = ExecutionResult(
            payload["process_returncode"],
            payload["transport_error"],
            payload["egress_error"],
            claim,
            conclusion,
            questions,
            remaining,
            payload["reason"],
            process_started,
        )
        return cls(
            payload["execution_id"],
            payload["ticket_id"],
            payload["code_base_head"],
            payload["control_head"],
            payload["execution_branch"],
            payload["execution_path"],
            payload["workspace_head"],
            result,
            report_artifact,
            report_sha256,
            resource_generation,
            publication_remote,
            publication_ref,
        )


def _strings(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ExecutionReportError(f"execution report {field} is invalid")
    return tuple(value)


def _parse_claim(value: object) -> WorkerClaim:
    if not isinstance(value, dict) or set(value) not in ({
        "outcome",
        "summary",
        "remaining",
        "questions",
    }, {"outcome", "summary", "remaining", "questions", "report"}):
        raise ExecutionReportError("execution report worker claim is invalid")
    if not isinstance(value["outcome"], str) or value["outcome"] not in {
        "completed",
        "incomplete",
        "blocked",
    }:
        raise ExecutionReportError("execution report worker claim outcome is invalid")
    if not isinstance(value["summary"], str):
        raise ExecutionReportError("execution report worker claim summary is invalid")
    report = value.get("report")
    if report is not None and not isinstance(report, str):
        raise ExecutionReportError("execution report worker claim report is invalid")
    return WorkerClaim(
        value["outcome"],
        value["summary"],
        _strings(value["remaining"], "worker claim remaining"),
        _strings(value["questions"], "worker claim questions"),
        report,
    )


def _canonical_result(
    process_returncode: int,
    transport_error: str | None,
    egress_error: str | None,
    claim: WorkerClaim | None,
    process_started: bool = True,
) -> tuple[str, str]:
    if claim is not None and egress_error is not None:
        raise ExecutionReportError(
            "worker claim cannot coexist with typed-egress error"
        )
    if not process_started:
        return "failed", f"worker launch failed: {transport_error or 'unknown error'}"
    if process_returncode < 0:
        number = -process_returncode
        try:
            name = signal.Signals(number).name
        except ValueError:
            name = "UNKNOWN"
        return "failed", f"worker terminated by signal {number} ({name})"
    if process_returncode != 0:
        return "failed", f"worker exited with status {process_returncode}"
    if transport_error is not None:
        return "failed", transport_error
    if egress_error is not None or claim is None:
        return "failed", egress_error or "worker claim is unavailable"
    return claim.outcome, "valid worker claim"


def build_execution_result(run: WorkerRunResult) -> ExecutionResult:
    """Interpret one worker observation without treating claims as truth."""
    if not isinstance(run, WorkerRunResult):
        raise TypeError("execution input must be WorkerRunResult")
    claim = run.claim
    questions = claim.questions if claim is not None else ()
    remaining = claim.remaining if claim is not None else ()
    conclusion, reason = _canonical_result(
        run.process_returncode,
        run.transport_error,
        run.egress_error,
        claim,
        run.process_started,
    )
    return ExecutionResult(
        run.process_returncode,
        run.transport_error,
        run.egress_error,
        claim,
        conclusion,
        questions,
        remaining,
        reason,
        run.process_started,
    )


def build_execution_report(
    *,
    execution_id: str,
    ticket_id: str,
    code_base_head: str,
    control_head: str,
    execution_branch: str,
    execution_path: str,
    workspace_head: str | None,
    run: WorkerRunResult,
) -> ExecutionReport:
    """Build a report from Devlegate-owned identity and worker observations."""
    result = build_execution_result(run)
    long_report = result.claim.report if result.claim is not None else None
    artifact = (
        f"executions/{ticket_id}/{execution_id}.md" if long_report is not None else None
    )
    digest = (
        hashlib.sha256(long_report.encode("utf-8")).hexdigest()
        if long_report is not None
        else None
    )
    return ExecutionReport(
        execution_id,
        ticket_id,
        code_base_head,
        control_head,
        execution_branch,
        execution_path,
        workspace_head,
        result,
        artifact,
        digest,
    )


def new_execution_id() -> str:
    """Generate an opaque Devlegate-owned identifier for one attempt."""
    return uuid.uuid4().hex


class ExecutionReportStore:
    """Persist reports below one Devlegate-owned control-plane directory."""

    def __init__(self, control_worktree: Path) -> None:
        self.control_worktree = control_worktree
        self.root = control_worktree / "executions"

    def _validate_roots(self) -> None:
        if self.control_worktree.is_symlink():
            raise ExecutionReportError("control worktree root is a symlink")
        if self.root.is_symlink():
            raise ExecutionReportError("execution report root is a symlink")

    def _path(self, ticket_id: str, execution_id: str) -> Path:
        if not _IDENTIFIER.fullmatch(ticket_id) or not _IDENTIFIER.fullmatch(
            execution_id
        ):
            raise ExecutionReportError("invalid execution report identity")
        return self.root / ticket_id / f"{execution_id}.json"

    def write(self, report: ExecutionReport) -> Path:
        if not isinstance(report, ExecutionReport):
            raise TypeError("execution report must be ExecutionReport")
        ExecutionReport.from_dict(report.as_dict())
        path = self._path(report.ticket_id, report.execution_id)
        temporary_name = None
        temporary_report_name = None
        try:
            self._validate_roots()
            self.root.mkdir(parents=True, exist_ok=True)
            self._validate_roots()
            if path.parent.exists() and path.parent.is_symlink():
                raise ExecutionReportError(
                    "execution report ticket directory is a symlink"
                )
            path.parent.mkdir(parents=True, exist_ok=True)

            # Publish the optional artifact before JSON. The JSON is the final
            # commit marker, so recovery can safely replay an orphan artifact.
            if (
                report.result.claim is not None
                and report.result.claim.report is not None
            ):
                artifact = path.with_suffix(".md")
                content = report.result.claim.report.encode("utf-8")
                temporary_report = tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=path.parent,
                    prefix=f".{report.execution_id}.",
                    suffix=".tmp",
                    delete=False,
                )
                temporary_report_name = temporary_report.name
                try:
                    with temporary_report:
                        temporary_report.write(content)
                        temporary_report.flush()
                        os.fsync(temporary_report.fileno())
                    try:
                        os.link(temporary_report_name, artifact)
                    except FileExistsError:
                        if (
                            artifact.is_symlink()
                            or not artifact.is_file()
                            or artifact.read_bytes() != content
                        ):
                            raise ExecutionReportError(
                                "execution report artifact already exists"
                            )
                finally:
                    try:
                        os.unlink(temporary_report_name)
                    except FileNotFoundError:
                        pass

            with tempfile.NamedTemporaryFile(
                mode="w",
                dir=path.parent,
                prefix=f".{report.execution_id}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_name = temporary.name
                temporary.write(report.to_json())
                temporary.flush()
                os.fsync(temporary.fileno())
            os.link(temporary_name, path)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            return path
        except FileExistsError as error:
            raise ExecutionReportError("execution report already exists") from error
        except OSError as error:
            raise ExecutionReportError(
                f"cannot persist execution report: {error}"
            ) from error
        finally:
            if temporary_name is not None:
                try:
                    os.unlink(temporary_name)
                except FileNotFoundError:
                    pass
            if temporary_report_name is not None:
                try:
                    os.unlink(temporary_report_name)
                except FileNotFoundError:
                    pass

    def read(self, ticket_id: str, execution_id: str) -> ExecutionReport:
        path = self._path(ticket_id, execution_id)
        self._validate_roots()
        if path.is_symlink() or path.parent.is_symlink():
            raise ExecutionReportError("execution report path is a symlink")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ExecutionReportError(
                f"cannot read execution report: {path}"
            ) from error
        report = ExecutionReport.from_dict(payload)
        if (report.ticket_id, report.execution_id) != (ticket_id, execution_id):
            raise ExecutionReportError("execution report identity does not match path")
        if report.report_artifact is not None:
            artifact = path.with_suffix(".md")
            if artifact.is_symlink() or not artifact.is_file():
                raise ExecutionReportError("execution report artifact is unavailable")
            content = artifact.read_bytes()
            if (
                hashlib.sha256(content).hexdigest()
                != report.report_sha256
            ):
                raise ExecutionReportError(
                    "execution report artifact integrity mismatch"
                )
        return report

    def list(self, ticket_id: str | None = None) -> tuple[ExecutionReport, ...]:
        """Read immutable reports in deterministic order."""
        self._validate_roots()
        if ticket_id is not None:
            if not _IDENTIFIER.fullmatch(ticket_id):
                raise ExecutionReportError("invalid execution report identity")
            ticket_root = self.root / ticket_id
            if ticket_root.is_symlink():
                raise ExecutionReportError(
                    "execution report ticket directory is unsafe"
                )
            if self.root.exists() and not self.root.is_dir():
                raise ExecutionReportError("execution report root is unsafe")
            if not ticket_root.exists():
                return ()
            roots = [ticket_root]
        else:
            roots = (
                sorted(
                    (path for path in self.root.iterdir() if path.is_dir()),
                    key=lambda path: path.name,
                )
                if self.root.is_dir()
                else []
            )
        reports: list[ExecutionReport] = []
        for root in roots:
            if root.is_symlink() or not root.is_dir():
                raise ExecutionReportError(
                    "execution report ticket directory is unsafe"
                )
            for path in sorted(root.glob("*.json"), key=lambda item: item.name):
                if path.is_symlink() or not path.is_file():
                    raise ExecutionReportError("execution report path is a symlink")
                try:
                    report = ExecutionReport.from_dict(
                        json.loads(path.read_text(encoding="utf-8")),
                    )
                except (OSError, UnicodeError, json.JSONDecodeError,
                        ExecutionReportError) as error:
                    raise ExecutionReportError(
                        f"cannot read execution report: {path}"
                    ) from error
                if report.ticket_id != root.name or report.execution_id != path.stem:
                    raise ExecutionReportError(
                        "execution report identity does not match path"
                    )
                if report.report_artifact is not None:
                    artifact = path.with_suffix(".md")
                    if artifact.is_symlink() or not artifact.is_file():
                        raise ExecutionReportError(
                            "execution report artifact is unavailable"
                        )
                    digest = hashlib.sha256(
                        artifact.read_bytes()
                    ).hexdigest()
                    if digest != report.report_sha256:
                        raise ExecutionReportError(
                            "execution report artifact integrity mismatch"
                        )
                reports.append(report)
        return tuple(reports)
