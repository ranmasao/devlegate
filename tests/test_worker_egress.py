# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: E501

import json

import pytest
from _worker_support import (
    event,
    report,
    run_jsonl_worker,
    run_typed_worker,
    run_worker,
)

from devlegate.worker_egress import WorkerClaim, WorkerEgressParser
from devlegate.worker_supervisor import MAX_STDOUT_EVENT_BYTES


def parse_report(payload):
    parser = WorkerEgressParser()
    parser.consume(json.loads(payload.decode()))
    return parser.finish()


@pytest.mark.parametrize("payload", [b"not-json\n", b"{}\n", b'{"type":"text"}\n',
                                     b'{"type":"text","type":"error"}\n',
                                     b'{"type":"error","error":{},"extra":NaN}\n'])
def test_malformed_worker_events_fail_closed(capsys, monkeypatch, payload):
    _, result = run_worker(monkeypatch, payload)
    assert result.process_returncode == 0
    assert result.transport_error is not None
    assert "protocol error" in capsys.readouterr().out


def test_worker_event_just_below_limit_is_processed(capsys, monkeypatch):
    raw = event("x" * (MAX_STDOUT_EVENT_BYTES - 1000))
    _, result = run_worker(monkeypatch, raw)
    assert result.process_returncode == 0
    assert result.transport_ok
    assert "exceeds maximum size" not in capsys.readouterr().out


def test_oversized_event_is_drained_and_not_echoed(capsys, monkeypatch):
    oversized = b"oversized-secret-" + b"x" * (MAX_STDOUT_EVENT_BYTES + 100) + b"\n"
    _, result = run_worker(monkeypatch, oversized + event("after"))
    output = capsys.readouterr().out
    assert result.process_returncode == 0
    assert result.transport_error is not None
    assert "exceeds maximum size" in output
    assert "oversized-secret" not in output
    assert "after" in output


def test_tool_and_error_events_are_rendered_inert(capsys, monkeypatch):
    payload = "before\x1b[?1049h"
    lines = [
        {
            "type": "tool_use",
            "part": {
                "tool": "bash",
                "state": {"status": "completed", "output": payload},
            },
        },
        {
            "type": "tool_use",
            "part": {"tool": "bash", "state": {"status": "error", "error": payload}},
        },
        {"type": "error", "error": {"message": payload}},
    ]
    raw = b"".join((json.dumps(line) + "\n").encode() for line in lines)
    _, result = run_worker(monkeypatch, raw)
    output = capsys.readouterr().out
    assert result.process_returncode == 0
    assert result.transport_ok
    assert "OpenCode tool: bash" in output
    assert "OpenCode error" in output
    assert "\\x1b[?1049h" in output
    assert "\x1b" not in output


def test_process_zero_and_malformed_json_preserve_independent_status(
    tmp_path, monkeypatch
):
    result = run_typed_worker(monkeypatch, tmp_path, b"not-json\n")
    assert result.process_returncode == 0
    assert result.transport_error == "invalid JSON event on stdout"
    assert result.claim is None


def test_process_zero_and_oversized_json_preserve_independent_status(
    tmp_path, monkeypatch
):
    result = run_typed_worker(
        monkeypatch, tmp_path, b"x" * (MAX_STDOUT_EVENT_BYTES + 1) + b"\n"
    )
    assert result.process_returncode == 0
    assert result.transport_error == "stdout event exceeds maximum size"
    assert result.claim is None


def test_transport_failure_preserves_valid_typed_egress(tmp_path, monkeypatch):
    result = run_typed_worker(monkeypatch, tmp_path, report() + b"not-json\n")
    assert result.process_returncode == 0
    assert not result.transport_ok
    assert result.transport_error is not None
    assert result.egress_ok
    assert result.egress_error is None
    assert result.claim == WorkerClaim("completed", "implemented", (), ())


def test_nonzero_process_preserves_valid_claim_and_transport_status(
    tmp_path, monkeypatch
):
    result = run_typed_worker(monkeypatch, tmp_path, report(), returncode=7)
    assert result.process_returncode == 7
    assert result.transport_ok
    assert result.egress_ok
    assert result.claim == WorkerClaim("completed", "implemented", (), ())


def test_valid_transport_without_report_is_typed_egress_failure(tmp_path, monkeypatch):
    result = run_typed_worker(monkeypatch, tmp_path, event("finished"))
    assert result.process_returncode == 0
    assert result.transport_ok
    assert result.claim is None
    assert "exactly one" in result.egress_error


@pytest.mark.parametrize("malformation", ["arguments", "envelope"])
def test_malformed_report_then_valid_report_is_typed_egress_failure(
    tmp_path, malformation
):
    malformed = json.loads(report().decode())
    if malformation == "arguments":
        malformed["part"]["state"]["input"]["summary"] = None
    else:
        # A transport-rejected candidate must still poison semantic egress.
        # The argument-schema witness alone misses callback ordering.
        malformed["part"]["state"] = None
    result = run_jsonl_worker(
        tmp_path, (json.dumps(malformed) + "\n").encode() + report()
    )
    assert result.process_returncode == 0
    assert result.transport_ok == (malformation == "arguments")
    assert result.claim is None
    assert result.egress_error == (
        "devlegate_report summary must be a string" if malformation == "arguments"
        else "devlegate_report event is not completed"
    )


@pytest.mark.parametrize("outcome", ["completed", "incomplete", "blocked"])
def test_valid_claim_outcomes_are_typed(outcome):
    claim, error = parse_report(report(outcome, "summary", ["later"], ["why"]))
    assert error is None
    assert claim == WorkerClaim(outcome, "summary", ("later",), ("why",))


def test_substantive_report_preserves_text_and_distinct_claim_fields():
    payload = json.loads(report().decode())
    details = "Research: source inventory\nEvidence: command and result\n" * 500
    payload["part"]["state"]["input"].update(
        summary="concise", remaining=["next action"], questions=["decision"], report=details
    )
    claim, error = parse_report((json.dumps(payload) + "\n").encode())
    assert error is None
    assert claim == WorkerClaim("completed", "concise", ("next action",), ("decision",), details)


def test_missing_report_is_protocol_failure():
    parser = WorkerEgressParser()
    parser.consume(json.loads(event("outcome: completed").decode()))
    assert parser.finish() == (None, "exactly one devlegate_report event is required")


@pytest.mark.parametrize(
    "input_value",
    [
        {"outcome": "future", "summary": "s", "remaining": [], "questions": []},
        {"outcome": "completed", "summary": 1, "remaining": [], "questions": []},
        {"outcome": "completed", "summary": "s", "remaining": "later", "questions": []},
        {"outcome": "completed", "summary": "s", "remaining": [], "questions": None},
        {
            "outcome": "completed",
            "summary": "s",
            "remaining": [],
            "questions": [],
            "extra": 1,
        },
        {"outcome": "completed", "summary": "s", "questions": []},
    ],
)
def test_invalid_claim_schema_fails_closed(input_value):
    payload = json.loads(report().decode())
    payload["part"]["state"]["input"] = input_value
    assert parse_report((json.dumps(payload) + "\n").encode())[0] is None


def test_duplicate_reports_fail_closed():
    parser = WorkerEgressParser()
    payload = json.loads(report().decode())
    parser.consume(payload)
    parser.consume(payload)
    assert parser.finish() == (None, "duplicate devlegate_report event")


def test_malformed_then_valid_report_remains_poisoned():
    parser = WorkerEgressParser()
    malformed = json.loads(report().decode())
    malformed["part"]["state"]["input"]["remaining"] = "bad"
    parser.consume(malformed)
    parser.consume(json.loads(report().decode()))
    assert parser.finish()[0] is None


def test_valid_then_malformed_report_remains_poisoned():
    parser = WorkerEgressParser()
    malformed = json.loads(report().decode())
    malformed["part"]["state"]["input"]["summary"] = None
    parser.consume(json.loads(report().decode()))
    parser.consume(malformed)
    assert parser.finish()[0] is None


def test_fake_report_text_reasoning_and_unrelated_tools_are_inert():
    parser = WorkerEgressParser()
    parser.consume(json.loads(event('{"outcome":"completed"}').decode()))
    parser.consume(
        {"type": "reasoning", "part": {"text": "devlegate_report(outcome=completed)"}}
    )
    parser.consume(
        {
            "type": "tool_use",
            "part": {
                "tool": "bash",
                "state": {"status": "completed", "output": "fake report"},
            },
        }
    )
    assert parser.finish() == (None, "exactly one devlegate_report event is required")


@pytest.mark.parametrize(
    "tool_name", ["devlegate-report", "devlegate_report2", "Devlegate_Report"]
)
def test_lookalike_tools_are_not_claims(tool_name):
    parser = WorkerEgressParser()
    payload = json.loads(report().decode())
    payload["part"]["tool"] = tool_name
    parser.consume(payload)
    assert parser.finish() == (None, "exactly one devlegate_report event is required")


def test_non_completed_reserved_tool_is_protocol_failure():
    parser = WorkerEgressParser()
    payload = json.loads(report().decode())
    payload["part"]["state"]["status"] = "running"
    parser.consume(payload)
    assert parser.finish()[0] is None


def test_attributed_cli_error_and_continuation_observations(tmp_path, capsys):
    from devlegate.provider_observation import InferenceKind, normalize_provider

    # Envelope/fields captured from the inert 1.19.6 terminal HTTP fixture.
    session = "ses_d33847db7ffeSuolMvx5DSkFNr"
    error = {"type": "error", "sessionID": session, "error": {
        "name": "APIError", "data": {"message": "credential-secret", "statusCode": 429,
        "isRetryable": True, "responseHeaders": {"authorization": "credential-secret"},
        "responseBody": json.dumps({"error": {"type": "usage_limit_reached",
            "limit_window_minutes": 300, "resets_at": 1798587726, "resets_in_seconds": 5526}})}}}
    step = {"type": "step_start", "sessionID": session, "part": {
        "type": "step-start", "sessionID": session, "id": "prt_2cc7738860010rf0H33iAIJRpQ",
        "messageID": "msg_2cc773581001mxs6czIgUDQP5E"}}
    def frames(*values):
        return b"".join((json.dumps(value) + "\n").encode() for value in values)
    terminal = run_jsonl_worker(tmp_path, frames(step, error), returncode=1)
    observed = terminal.observation
    assert terminal.transport_ok and not terminal.egress_ok
    assert normalize_provider("openai/gpt-5.2", observed).kind == InferenceKind.TEMPORARY_ALLOWANCE
    assert observed.session_id == session
    assert observed.last_error.identity == observed.last_event
    assert observed.last_error.source == "cli.error" and observed.last_error.terminal is True
    assert observed.last_error.status_code == 429 and observed.last_error.retryable is True
    assert (observed.last_error.response_error_type, observed.last_error.limit_window_minutes,
            observed.last_error.resets_at, observed.last_error.resets_in_seconds) == (
                "usage_limit_reached", 300, 1798587726, 5526)
    # Optional body failures must erase all body hints without erasing valid
    # outer attribution/status/retry headers or breaking real JSONL transport.
    # The valid-body witness above misses duplicate-key and encoding ambiguity.
    for body in (
        '{"error":{"type":"different","type":"usage_limit_reached","resets_at":1,"resets_at":1798587726}}',
        '{"error":{"type":"usage_limit_reached"},"extra":{"key":1,"key":2}}',
        *('{"error":{"type":"usage_limit_reached"},"extra":' + constant + '}'
          for constant in ("NaN", "Infinity", "-Infinity")),
        '{"error":{"type":"usage_limit_reached"}',
        '\ud800',
        '{"error":{"type":"usage_limit_reached"},"extra":"\\ud800"}',
        json.dumps({"error": {"type": "usage_limit_reached"}, "extra": "é" * 32768}, ensure_ascii=False),
        '[' * 1000 + '0' + ']' * 1000,
    ):
        malformed = json.loads(json.dumps(error))
        malformed["error"]["data"].update(
            responseBody=body, responseHeaders={"retry-after-ms": "1"})
        result = run_jsonl_worker(tmp_path, frames(step, malformed), returncode=1)
        assert result.process_returncode == 1 and result.transport_ok and not result.egress_ok
        assert result.observation.session_id == session
        unavailable = result.observation.last_error
        assert unavailable.identity == observed.last_error.identity
        assert unavailable.source == "cli.error" and unavailable.terminal is True
        assert unavailable.name == "APIError"
        assert unavailable.status_code == 429 and unavailable.retryable is True
        assert unavailable.retry_after_ms == 1
        assert (unavailable.response_error_type, unavailable.limit_window_minutes,
                 unavailable.resets_at, unavailable.resets_in_seconds) == (None, None, None, None)
        assert normalize_provider("openai/gpt-5.2", result.observation).kind == InferenceKind.THROTTLE
    # Recovery/report authority remains independent even after malformed optional
    # data; a terminal-only witness would miss accidental poisoning of egress.
    malformed["error"]["data"]["responseBody"] = '\ud800'
    recovered = run_jsonl_worker(tmp_path, frames(malformed, step) + report())
    assert recovered.process_returncode == 0 and recovered.transport_ok and recovered.egress_ok
    assert recovered.claim == WorkerClaim("completed", "implemented", (), ())
    assert recovered.observation.last_error.terminal is False
    continued = run_jsonl_worker(tmp_path, frames(error, step) + report())
    assert continued.transport_ok and continued.egress_ok
    assert continued.observation.last_error.terminal is False
    # The actual CLI does not emit session.status retry events; successful
    # retries are proved by the live fixture, not a fictional JSONL retry event.
    assert continued.observation.last_event.kind == "tool_use"
    from devlegate.opencode_adapter import OpenCodeDecoder
    identity = OpenCodeDecoder().decode(frames(step)).identity
    assert identity.part_id == step["part"]["id"]
    assert identity.message_id == step["part"]["messageID"]
    killed = OpenCodeDecoder()
    killed.decode(frames(error))
    assert killed.finish(-9, True).last_error.terminal is None
    # Actual local socket-reset capture from the opt-in connectivity fixture.
    network = {"type": "error", "timestamp": 1798727701306,
               "sessionID": "ses_d337a6992ffetFtjYKkRFAMQto", "error": {
                   "name": "APIError", "data": {
                       "message": "Cannot connect to API: ECONNRESET: The socket connection was closed unexpectedly.",
                       "isRetryable": True}}}
    disconnected = run_jsonl_worker(tmp_path, frames(network), returncode=1)
    assert disconnected.observation.last_error.name == "APIError"
    assert disconnected.observation.session_id == network["sessionID"]
    assert disconnected.observation.last_error.status_code is None
    assert disconnected.observation.last_error.retryable is True
    assert disconnected.observation.last_error.terminal is True
    assert normalize_provider("openai/gpt-5.2", disconnected.observation).kind == InferenceKind.TRANSIENT
    assert "credential-secret" not in capsys.readouterr().out
    assert "credential-secret" not in repr(observed)


def test_unknown_attribution_and_nested_errors_are_not_terminal_authority(tmp_path):
    nested = {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {
        "status": "completed", "output": json.dumps({"type": "error", "sessionID": "nested"}),
        "metadata": {"error": {"name": "APIError", "statusCode": 429}}}}}
    unknown = {"type": "error", "error": {"name": "UnknownError"}}
    def raw(value):
        return (json.dumps(value) + "\n").encode()
    result = run_jsonl_worker(tmp_path, raw(nested) + raw(unknown), returncode=1)
    assert result.transport_ok and result.observation.session_id is None
    assert result.observation.last_error.terminal is None
    for bad in (
        {"type": "session.error", "properties": {"error": {"name": "APIError"}}},
        {"type": "message.updated", "properties": {"info": {"error": {"name": "APIError"}}}},
        {"type": []},
        {"type": "step_finish", "part": {}},
        {"type": "tool_use", "part": {"tool": "bash", "state": {"status": []}}},
        {"type": "text", "sessionID": "x" * 161, "part": {"text": "bad"}},
        {"type": "text", "sessionID": "outer", "part": {"text": "bad", "sessionID": "other"}},
    ):
        refused = run_jsonl_worker(tmp_path, report() + raw(bad))
        assert not refused.transport_ok and refused.egress_ok
        assert refused.observation.last_error is None


def test_provider_terminal_rules_and_adapter_handoff():
    """Exhaustion needs route + terminal identity + explicit limit, not a reset.

    The real JSONL attribution witness above does not exercise provider meaning;
    these deterministic variants cover each independent refusal/classification.
    """
    import dataclasses

    from devlegate.opencode_adapter import OpenCodeDecoder, OpenCodeProtocolError
    from devlegate.provider_observation import InferenceKind as K
    from devlegate.provider_observation import normalize_provider

    # Sanitized TASK-281/OpenCode 1.19.6 structured OpenAI shape (no message,
    # headers, credentials or account identifiers retained).
    limit = {"type": "usage_limit_reached", "limit_window_minutes": 300,
             "resets_at": 1798587726, "resets_in_seconds": 5526}

    def observe(model="openai/gpt-5.2", *, status=429, body=limit,
                name="APIError", retryable=True, continuation=False):
        decoder = OpenCodeDecoder(model)
        data = {"isRetryable": retryable}
        if status is not None:
            data["statusCode"] = status
        if body is not None:
            data["responseBody"] = json.dumps({"error": body})
        decoder.decode(json.dumps({"type": "error", "sessionID": "ses_observed",
                                   "error": {"name": name, "data": data}}).encode())
        if continuation:
            decoder.decode(report())
        return decoder.finish(1, True)

    for model in ("openai/gpt-5.2", "openai/gpt-5.1-codex"):
        observed = observe(model)
        value = observed.inference
        assert value.kind == K.TEMPORARY_ALLOWANCE
        assert value.configured_model == model and value.route == "openai"
        assert value.source == "cli.error"
        assert (value.observed_model, value.serving_provider,
                value.account, value.allowance_scope) == (None, None, None, None)
        assert [(hint.value, hint.unit, hint.source) for hint in value.reset] == [
            (1798587726, "unix-seconds", "response.error.resets_at"),
            (5526, "seconds", "response.error.resets_in_seconds")]
    # Header backoff or a window length alone cannot establish allowance reset.
    for body, expected in (
        (None, K.THROTTLE),
        ({"type": "rate_limit_exceeded"}, K.THROTTLE),
        ({"type": "usage_limit_reached", "limit_window_minutes": 300}, K.ALLOWANCE_EXHAUSTED),
        ({"type": "usage_limit_reached", "resets_in_seconds": "0"}, K.ALLOWANCE_EXHAUSTED),
        ({"type": "usage_limit_reached", "resets_at": False}, K.ALLOWANCE_EXHAUSTED),
        ({"type": "usage_limit_reached", "resets_at": False,
          "resets_in_seconds": 10}, K.ALLOWANCE_EXHAUSTED),
        ({"type": "usage_limit_reached", "resets_at": 2**63 - 1,
          "resets_in_seconds": 10}, K.ALLOWANCE_EXHAUSTED),
        ({"type": "usage_limit_reached", "resets_in_seconds": 0}, K.TEMPORARY_ALLOWANCE),
        ({"type": "insufficient_quota"}, K.PERMANENT),
        ({"type": "requests", "code": "insufficient_quota"}, K.PERMANENT),
    ):
        value = observe(body=body).inference
        assert value.kind == expected
        if expected != K.TEMPORARY_ALLOWANCE:
            assert value.reset == ()
        else:
            assert value.reset[0].value == 0
    # No hosted free-route capture is available: reused OpenAI data is not proof.
    assert observe("opencode/big-pickle").inference.kind == K.UNKNOWN
    assert observe("other/gpt-5.2").inference.kind == K.UNKNOWN
    assert observe("").inference.kind == K.UNKNOWN
    for route in ("openai/gpt-5.2", "opencode/big-pickle"):
        for status in (500, 502, 503, 504, None):
            # Missing status + APIError/isRetryable is the captured local
            # ECONNRESET shape; 5xx are synthetic HTTP rule variants.
            assert observe(route, status=status, body=None).inference.kind == K.TRANSIENT
        for status in (400, 401, 403, 404, 422):
            assert observe(route, status=status, body=None).inference.kind == K.PERMANENT
        assert observe(route, status=None, body=None,
                       name="ProviderAuthError").inference.kind == K.PERMANENT
        assert observe(route, body=None).inference.kind == K.THROTTLE
        assert observe(route, status=None, body=None,
                       retryable=False).inference.kind == K.UNKNOWN
    assert observe(name="UnknownError").inference.kind == K.UNKNOWN
    assert observe(status=503).inference.kind == K.UNKNOWN
    assert observe(continuation=True).inference.kind == K.NONTERMINAL
    observed = observe()
    error = observed.last_error
    for replacement in (
        dataclasses.replace(error, source="session.error"),
        dataclasses.replace(error, terminal=None),
        dataclasses.replace(error, identity=dataclasses.replace(error.identity, session_id="foreign")),
    ):
        assert normalize_provider("openai/gpt-5.2", dataclasses.replace(
            observed, last_error=replacement)).kind == K.UNKNOWN
    assert normalize_provider("openai/gpt-5.2", dataclasses.replace(
        observed, last_event=None)).kind == K.UNKNOWN
    decoder = OpenCodeDecoder("openai/gpt-5.2")
    decoder.decode(json.dumps({"type": "error", "sessionID": "first", "error": {}}).encode())
    with pytest.raises(OpenCodeProtocolError, match="conflicting session"):
        decoder.decode(json.dumps({"type": "error", "sessionID": "other", "error": {}}).encode())


@pytest.mark.parametrize("hints,expected", [
    ({"resets_at": 1500}, 1500),
    ({"resets_in_seconds": 120}, 1120),
    ({"resets_at": 1500, "resets_in_seconds": 600}, 1600),
    ({"resets_at": 1500, "resets_in_seconds": 120}, 1500),
    ({"resets_at": 900}, 1060),
    ({"resets_at": 0}, 1060),
    ({"resets_in_seconds": 0}, 1060),
    ({}, None),
    ({"resets_in_seconds": 253402300799}, None),
])
def test_real_jsonl_allowance_reset_is_anchored_and_never_early(tmp_path, hints, expected):
    """Pure classification misses observation anchoring and conservative dual hints."""
    from devlegate.provider_observation import normalize_provider

    frame = {"type": "error", "sessionID": "ses_allowance", "error": {
        "name": "APIError", "data": {"statusCode": 429, "responseBody": json.dumps({
            "error": {"type": "usage_limit_reached", **hints},
        })}}}
    result = run_jsonl_worker(tmp_path, (json.dumps(frame) + "\n").encode(), returncode=1)
    assert result.transport_ok and result.observation.last_error.terminal is True
    assert normalize_provider("openai/inert", result.observation).allowance_due(1000) == expected


def test_real_jsonl_duplicate_report_and_truncated_fixture_frame(tmp_path):
    duplicate = run_jsonl_worker(tmp_path, report() + report())
    assert duplicate.transport_ok and duplicate.egress_error == "duplicate devlegate_report event"
    # Captured stdout failure was a partial tool JSON object, not an auxiliary
    # line that may be ignored. Keep the report independent from failed transport.
    truncated = b'{"type":"tool_use","timestamp":1798726695477,"sessionID":"ses_d3388ce2dffezRVio9uoDFvtGo","part":'
    failed = run_jsonl_worker(tmp_path, report() + truncated)
    assert failed.process_returncode == 0 and failed.egress_ok
    assert failed.transport_error == "invalid JSON event on stdout"
