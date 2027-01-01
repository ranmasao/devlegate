# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Pure current-route interpretation; no retry, billing or lifecycle authority."""

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from devlegate.worker_egress import HarnessObservation


class InferenceKind(StrEnum):
    TEMPORARY_ALLOWANCE = "temporary-allowance"
    ALLOWANCE_EXHAUSTED = "allowance-exhausted"
    THROTTLE = "throttle"
    TRANSIENT = "transient"
    PERMANENT = "permanent-refusal"
    UNKNOWN = "unknown"
    NONTERMINAL = "nonterminal"


@dataclass(frozen=True)
class ResetHint:
    value: int
    unit: str
    source: str


@dataclass(frozen=True)
class ProviderObservation:
    kind: InferenceKind
    configured_model: str | None
    route: str | None
    source: str | None
    reason: str
    # Current CLI envelopes do not report these identities. The route is not a
    # serving-provider, account, model-observation or shared-allowance assertion.
    observed_model: str | None = None
    serving_provider: str | None = None
    account: str | None = None
    allowance_scope: str | None = None
    reset: tuple[ResetHint, ...] = ()

    def allowance_due(self, observed_at: float) -> float | None:
        """Anchor relative hints once, before persisting the immutable return fact."""
        if not self.reset or not math.isfinite(observed_at):
            return None
        deadlines = [observed_at + 60]
        for hint in self.reset:
            due = (hint.value if hint.unit == "unix-seconds" else
                   observed_at + hint.value if hint.unit == "seconds" else None)
            if due is None or not 0 <= due <= 253402300799:
                return None
            deadlines.append(due)
        due = max(deadlines)
        return due if due <= 253402300799 else None


def normalize_provider(
    configured_model: str | None, observation: "HarnessObservation",
) -> ProviderObservation:
    """Interpret only attributed terminal CLI errors on explicit supported routes.

    Model suffixes never select a quota rule. OpenCode-hosted allowance errors
    have no supported structured capture yet; a free model name adds no evidence.
    """
    prefix, separator, model = (configured_model or "").partition("/")
    route = prefix if separator and model and prefix in {"openai", "opencode"} else None
    error = observation.last_error

    def result(kind: InferenceKind, reason: str, reset=()) -> ProviderObservation:
        return ProviderObservation(kind, configured_model, route,
                                   error.source if error else None, reason, reset=reset)

    if error is None:
        return result(InferenceKind.UNKNOWN, "no-error-observation")
    if error.terminal is False:
        return result(InferenceKind.NONTERMINAL, "continued-after-error")
    if (error.terminal is not True or error.source != "cli.error"
            or error.identity.kind != "error" or not observation.session_id
            or error.identity.session_id != observation.session_id
            or observation.last_event != error.identity):
        return result(InferenceKind.UNKNOWN, "unproven-terminal-identity")
    if route is None:
        return result(InferenceKind.UNKNOWN, "unsupported-route")
    if (error.name in {
                "ProviderAuthError", "ContextOverflowError", "StructuredOutputError",
            }
            or error.status_code in {400, 401, 403, 404, 422}
            or error.response_error_type in {"insufficient_quota", "invalid_api_key"}
            or error.response_error_code in {"insufficient_quota", "invalid_api_key"}):
        return result(InferenceKind.PERMANENT, "auth-config-or-hard-refusal")
    if error.name != "APIError":
        return result(InferenceKind.UNKNOWN, "unsupported-error")
    if error.response_error_type == "usage_limit_reached":
        if route != "openai":
            return result(InferenceKind.UNKNOWN, "unsupported-hosted-allowance")
        if error.status_code != 429:
            return result(InferenceKind.UNKNOWN, "conflicting-allowance-status")
        hints = []
        if error.resets_at is not None and error.resets_at >= 0:
            hints.append(ResetHint(
                error.resets_at, "unix-seconds", "response.error.resets_at",
            ))
        if error.resets_in_seconds is not None and error.resets_in_seconds >= 0:
            hints.append(ResetHint(
                error.resets_in_seconds, "seconds", "response.error.resets_in_seconds",
            ))
        # Bound deadlines to representable UTC Unix seconds (through year 9999).
        # An unusable hint cannot be ignored in favor of an earlier valid one.
        if hints and all(hint.value <= 253402300799 for hint in hints):
            return result(InferenceKind.TEMPORARY_ALLOWANCE,
                          "openai-usage-limit-reset", tuple(hints))
        return result(InferenceKind.ALLOWANCE_EXHAUSTED, "allowance-without-reset")
    if error.status_code == 429:
        return result(InferenceKind.THROTTLE, "http-429-without-allowance-proof")
    if (error.status_code in {408, 500, 502, 503, 504}
            or (error.status_code is None and error.retryable is True)):
        return result(InferenceKind.TRANSIENT, "retryable-communication-or-outage")
    return result(InferenceKind.UNKNOWN, "unrecognized-error")
