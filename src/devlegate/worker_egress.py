# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Typed harness observations and untrusted semantic egress from one worker."""

from dataclasses import dataclass
from typing import Any

from devlegate.provider_observation import ProviderObservation


@dataclass(frozen=True)
class EventIdentity:
    kind: str
    session_id: str | None = None
    part_id: str | None = None
    message_id: str | None = None
    call_id: str | None = None
    timestamp_ms: int | None = None


@dataclass(frozen=True)
class HarnessError:
    identity: EventIdentity
    name: str | None = None
    status_code: int | None = None
    retryable: bool | None = None
    response_error_type: str | None = None
    limit_window_minutes: int | None = None
    resets_at: int | None = None
    resets_in_seconds: int | None = None
    retry_after_ms: int | None = None
    retry_after_seconds: int | None = None
    # CLI top-level error, not model text, a tool failure or auxiliary bus error.
    source: str = "cli.error"
    terminal: bool | None = None
    response_error_code: str | None = None


@dataclass(frozen=True)
class HarnessObservation:
    session_id: str | None = None
    last_event: EventIdentity | None = None
    last_error: HarnessError | None = None
    inference: ProviderObservation | None = None


class WorkerProtocolError(ValueError):
    """Raised when the reserved worker reporting protocol is violated."""


@dataclass(frozen=True)
class WorkerClaim:
    outcome: str
    summary: str
    remaining: tuple[str, ...]
    questions: tuple[str, ...]
    report: str | None = None


@dataclass(frozen=True)
class OpenCodeRunResult:
    process_returncode: int
    transport_error: str | None = None
    interruption_kind: str | None = None
    worker_group_retired: bool = True
    process_started: bool = True
    return_observed: bool = False
    boundary_stamp: tuple[int, int] | None = None
    observation: HarnessObservation = HarnessObservation()

    @property
    def transport_ok(self) -> bool:
        return self.transport_error is None


@dataclass(frozen=True)
class WorkerRunResult:
    process_returncode: int
    transport_error: str | None
    claim: WorkerClaim | None
    egress_error: str | None
    interruption_kind: str | None = None
    worker_group_retired: bool = True
    process_started: bool = True
    return_observed: bool = False
    boundary_stamp: tuple[int, int] | None = None
    observation: HarnessObservation = HarnessObservation()
    report_invoked: bool = False

    @property
    def transport_ok(self) -> bool:
        return self.transport_error is None

    @property
    def egress_ok(self) -> bool:
        return self.egress_error is None and self.claim is not None


_OUTCOMES = {"completed", "incomplete", "blocked"}
_CLAIM_FIELDS = {"outcome", "summary", "remaining", "questions", "report"}


def _claim(arguments: Any) -> WorkerClaim:
    if not isinstance(arguments, dict) or set(arguments) not in (
        _CLAIM_FIELDS,
        _CLAIM_FIELDS - {"report"},
    ):
        raise WorkerProtocolError("devlegate_report arguments must have exact fields")
    outcome = arguments["outcome"]
    summary = arguments["summary"]
    remaining = arguments["remaining"]
    questions = arguments["questions"]
    report = arguments.get("report")
    if not isinstance(outcome, str) or outcome not in _OUTCOMES:
        raise WorkerProtocolError("devlegate_report outcome is invalid")
    if not isinstance(summary, str):
        raise WorkerProtocolError("devlegate_report summary must be a string")
    if not isinstance(remaining, list) or not all(
        isinstance(item, str) for item in remaining
    ):
        raise WorkerProtocolError("devlegate_report remaining must be list[string]")
    if not isinstance(questions, list) or not all(
        isinstance(item, str) for item in questions
    ):
        raise WorkerProtocolError("devlegate_report questions must be list[string]")
    if report is not None and not isinstance(report, str):
        raise WorkerProtocolError("devlegate_report report must be a string or null")
    return WorkerClaim(outcome, summary, tuple(remaining), tuple(questions), report)


class WorkerEgressParser:
    """Consume raw decoded events and accept exactly one reserved claim."""

    def __init__(self) -> None:
        self.claim: WorkerClaim | None = None
        self.error: str | None = None
        self.report_invoked = False

    def consume(self, event: object) -> None:
        if self.error is not None:
            return
        if not isinstance(event, dict) or event.get("type") != "tool_use":
            return
        part = event.get("part")
        if not isinstance(part, dict) or part.get("tool") != "devlegate_report":
            return
        self.report_invoked = True
        if part.get("type") != "tool":
            self.error = "devlegate_report event has invalid tool type"
            return
        state = part.get("state")
        if not isinstance(state, dict) or state.get("status") != "completed":
            self.error = "devlegate_report event is not completed"
            return
        if self.claim is not None:
            self.error = "duplicate devlegate_report event"
            return
        try:
            self.claim = _claim(state.get("input"))
        except WorkerProtocolError as error:
            self.error = str(error)

    def finish(self) -> tuple[WorkerClaim | None, str | None]:
        if self.error is not None:
            return None, self.error
        if self.claim is None:
            return None, "exactly one devlegate_report event is required"
        return self.claim, None
