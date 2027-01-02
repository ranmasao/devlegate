# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Owner-polled artifact socket without privileged service dispatch capability."""

from __future__ import annotations

import json
from pathlib import Path

from devlegate.abandonment_evidence import EvidenceBundle, EvidenceError
from devlegate.ipc_protocol import encode_frame
from devlegate.worker_request_channel import WorkerRequestChannel, WorkerRequestError

MAX_REQUEST_BYTES = 4096
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_REQUESTS = 8192
MAX_RESPONSE_TOTAL = 2 * 1024 * 1024 * 1024
IO_SECONDS = 30
SESSION_SECONDS = 600


def _read_reply(bundle: EvidenceBundle, raw: bytes) -> bytes:
    try:
        request = json.loads(raw)
        if not isinstance(request, dict) or set(request) != {
            "manifest_id", "artifact_id", "offset", "length",
        }:
            raise EvidenceError("evidence requests must have exact read fields")
        if not all(
            isinstance(request[key], str) and len(request[key]) == 64
            for key in ("manifest_id", "artifact_id")
        ):
            raise EvidenceError("invalid manifest/artifact identity")
        result = bundle.read(**request)
        reply = {"ok": True, "result": result}
    except (EvidenceError, UnicodeError, json.JSONDecodeError) as error:
        reply = {"ok": False, "error": str(error)}
    payload = json.dumps(reply, ensure_ascii=True, separators=(",", ":")).encode()
    if len(payload) > MAX_RESPONSE_BYTES:
        raise EvidenceError("evidence response frame exceeds its byte limit")
    return encode_frame(payload)


class EvidenceSocket(WorkerRequestChannel):
    """Owner-polled, manifest-scoped read tool for trusted OpenCode workers."""
    def __init__(
        self, bundle: EvidenceBundle, path: Path, *,
        requests: int = MAX_REQUESTS, response_bytes: int = MAX_RESPONSE_TOTAL,
        io_seconds: float = IO_SECONDS, session_seconds: float = SESSION_SECONDS,
    ) -> None:
        self.bundle = bundle
        try:
            super().__init__(
                path, lambda raw: _read_reply(bundle, raw), requests=requests,
                response_bytes=response_bytes, request_limit=MAX_REQUEST_BYTES,
                response_limit=MAX_RESPONSE_BYTES, io_seconds=io_seconds,
                session_seconds=session_seconds, label="evidence",
            )
        except WorkerRequestError as error:
            raise EvidenceError(str(error)) from error

    def poll(self) -> None:
        try:
            super().poll()
        except WorkerRequestError as error:
            raise EvidenceError(str(error)) from error
