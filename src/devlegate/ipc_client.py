# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Bounded Unix IPC client for read-only views and service commands."""

from __future__ import annotations

import socket
import uuid
from pathlib import Path

from devlegate.ipc_protocol import (
    IPCProtocolError,
    encode_frame,
    encode_request,
    parse_response,
    receive_frame,
    send_frame,
)


class IPCClientError(Exception):
    """A transport, protocol, or service application response error."""

    def __init__(
        self,
        message: str,
        *,
        application: bool = False,
        uncertain: bool = False,
        code: str | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.application = application
        self.uncertain = uncertain
        self.code = code
        self.request_id = request_id


def _uncertain_message(method: str, request_id: str) -> str:
    if method in {"stop", "restart", "reset"}:
        return (
            f"{method} request outcome is uncertain; "
            f"transport request id: {request_id}; "
            "use `devlegate service status` with the same configuration for domain "
            "evidence; the transport ID is not the canonical domain identity"
        )
    return (
        f"{method} request outcome is uncertain; request id: {request_id}; "
        f"inspect with `devlegate inspect service --request-id {request_id}` "
        "before submitting another mutation"
    )


def request(
    socket_path: Path,
    method: str,
    payload: dict[str, object] | None = None,
    *,
    timeout: float | None = None,
    mutable: bool = False,
    request_id: str | None = None,
) -> dict[str, object]:
    """Issue a bounded request, joining exact existing evidence after response loss."""
    request_id = uuid.uuid4().hex if request_id is None else request_id
    timeout = (7.0 if mutable else 2.0) if timeout is None else timeout
    try:
        encode_frame(encode_request(request_id, method, payload or {}))
    except IPCProtocolError as error:
        raise IPCClientError(
            f"invalid local request: {error}", code=error.code, request_id=request_id,
        ) from error
    attempts = 2 if mutable else 1
    ambiguous = False
    for attempt in range(attempts):
        try:
            return _request_once(
                socket_path, method, payload, request_id=request_id,
                timeout=timeout, mutable=mutable, retransmission=bool(attempt),
            )
        except IPCClientError as error:
            if mutable and ambiguous:
                raise IPCClientError(
                    _uncertain_message(method, request_id), uncertain=True,
                    request_id=request_id, code="outcome_unknown",
                ) from error
            error.request_id = request_id
            ambiguous = error.uncertain
            if (not mutable or error.application or not error.uncertain
                    or attempt + 1 == attempts):
                raise


def _request_once(
    socket_path: Path,
    method: str,
    payload: dict[str, object] | None,
    *,
    request_id: str,
    timeout: float,
    mutable: bool,
    retransmission: bool = False,
) -> dict[str, object]:
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    connected = False
    try:
        try:
            connection.connect(str(socket_path))
            connected = True
            stream = connection.makefile("rwb")
            try:
                send_frame(stream, encode_request(
                    request_id, method, payload or {}, retransmission=retransmission,
                ))
                payload = receive_frame(stream)
            finally:
                stream.close()
        except (OSError, IPCProtocolError) as error:
            if mutable and connected:
                raise IPCClientError(
                    _uncertain_message(method, request_id),
                    uncertain=True,
                ) from error
            raise IPCClientError(f"service IPC unavailable: {error}") from error
    finally:
        connection.close()
    if payload is None:
        if mutable:
            raise IPCClientError(
                _uncertain_message(method, request_id),
                uncertain=True,
            )
        raise IPCClientError("service IPC returned no response")
    try:
        response = parse_response(payload)
    except IPCProtocolError as error:
        if mutable:
            raise IPCClientError(
                _uncertain_message(method, request_id),
                uncertain=True,
            ) from error
        raise IPCClientError(f"service IPC protocol error: {error}") from error
    if response.request_id != request_id:
        if mutable:
            raise IPCClientError(
                _uncertain_message(method, request_id),
                uncertain=True,
            )
        raise IPCClientError("service IPC response id does not match request")
    if not response.ok:
        error = response.error or {}
        uncertain = error.get("code") in {"outcome_unknown", "ambiguous_effect"}
        raise IPCClientError(
            ((_uncertain_message(method, request_id)
              + f"; service error: {error.get('message', 'unknown admission outcome')}")
             if uncertain else
             f"service error: {error.get('message', 'unknown application error')}"),
            application=True,
            uncertain=uncertain,
            code=error.get("code") if isinstance(error.get("code"), str) else None,
        )
    if response.result is None:
        if mutable:
            raise IPCClientError(
                _uncertain_message(method, request_id),
                uncertain=True,
            )
        raise IPCClientError("service IPC response has no result")
    return response.result


def _decode_candidates(
    value: dict[str, object], label: str, extra_fields: set[str] | None = None
) -> tuple[dict[str, str], ...]:
    fields = {"id", "title", "reason", "kind"} | (extra_fields or set())
    try:
        candidates = value["candidates"]
        if not isinstance(candidates, list):
            raise ValueError("candidates must be a list")
        result = []
        for item in candidates:
            if not isinstance(item, dict) or set(item) != fields:
                raise ValueError(f"{label} candidate shape is invalid")
            if not all(isinstance(item[key], str) and item[key] for key in item):
                raise ValueError(f"{label} candidate fields must be non-empty text")
            result.append({key: item[key] for key in item})
        if set(value) != {"candidates"}:
            raise ValueError(f"{label} candidate response fields are invalid")
        return tuple(result)
    except (KeyError, TypeError, ValueError) as error:
        raise IPCClientError(
            f"service IPC returned invalid {label} candidates: {error}"
        ) from error


def decode_retry_candidates(value: dict[str, object]) -> tuple[dict[str, str], ...]:
    return _decode_candidates(value, "retry", {
        "expected_execution", "expected_cycle", "expected_generation",
    })


def decode_drop_candidates(value: dict[str, object]) -> tuple[dict[str, str], ...]:
    return _decode_candidates(value, "drop", {"execution_id", "stage"})


def decode_retry_ack(value: dict[str, object], ticket_id: str) -> None:
    if set(value) != {"accepted", "ticket_id"}:
        raise IPCClientError("service IPC returned invalid retry acknowledgement")
    if value["accepted"] is not True or value["ticket_id"] != ticket_id:
        raise IPCClientError("service IPC returned invalid retry acknowledgement")


def decode_drop_ack(
    value: dict[str, object], ticket_id: str, execution_id: str
) -> None:
    if set(value) != {"accepted", "ticket_id", "execution_id"}:
        raise IPCClientError("service IPC returned invalid drop acknowledgement")
    if (
        value["accepted"] is not True
        or value["ticket_id"] != ticket_id
        or value["execution_id"] != execution_id
    ):
        raise IPCClientError("service IPC returned invalid drop acknowledgement")


def decode_reconcile_control_ack(
    response: dict[str, object], from_head: str, to_head: str
) -> None:
    if response != {
        "accepted": True,
        "from": from_head,
        "to": to_head,
    }:
        raise IPCClientError(
            "service IPC returned invalid control reconciliation acknowledgement"
        )
