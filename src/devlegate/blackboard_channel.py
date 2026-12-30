# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Admission, bounded requests, and the OpenCode blackboard client."""

import hmac
import json
import os
import re
import secrets
from collections.abc import Callable
from pathlib import Path

from devlegate.blackboard_store import (
    PAGE_BYTES,
    BlackboardError,
    BlackboardStore,
    serialize,
)
from devlegate.ipc_protocol import encode_frame
from devlegate.runtime_store import RuntimeStoreError
from devlegate.worker_request_channel import WorkerRequestChannel, WorkerRequestError

REQUEST_BYTES = 128 * 1024
EXECUTION_BYTES = 32 * 1024
_NOTICE = encode_frame(serialize({"status": "BUDGET_EXHAUSTED"}))
_SAVE_ACK = len(encode_frame(serialize({
    "status": "OK", "id": "0" * 32, "duplicate": False,
})))


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate fields")
    return fields


class BlackboardChannel(WorkerRequestChannel):
    """Serve only the owner-bound ticket to one proven live execution."""

    def __init__(self, path: Path, store: BlackboardStore, execution: str,
                 authorized: Callable[[int], bool],
                 reserve_budget: Callable[[], bool]) -> None:
        self.token = secrets.token_hex(32)
        self._store = store
        self._execution = execution
        self._authorized = authorized
        self._reserve_budget = reserve_budget
        self._reserved = False
        self._disabled = False
        super().__init__(path, self._blackboard_reply, requests=4096,
                         response_bytes=EXECUTION_BYTES, request_limit=REQUEST_BYTES,
                         response_limit=PAGE_BYTES, session_seconds=float("inf"))

    def close(self) -> None:
        if not self._disabled:
            self._disabled = True
            try:
                super().close()
            except OSError:
                pass  # Optional channel cleanup must not change the worker outcome.

    def poll(self) -> None:
        if not self._disabled:
            try:
                super().poll()
            except (OSError, WorkerRequestError):
                self.close()

    def _blackboard_reply(self, raw: bytes) -> bytes:
        try:
            peer = self.peer_credentials()
            if (peer is None or peer[1] != os.getuid() or peer[0] <= 0
                    or not self._authorized(peer[0])):
                return b""
            request = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)
            if not isinstance(request, dict):
                return b""
            token = request.pop("token", None)
            if (not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token)
                    or not hmac.compare_digest(token, self.token)):
                return b""
        except (ValueError, OSError, RecursionError):
            return b""

        if not self._reserved:
            try:
                self._reserved = self._reserve_budget()
            except RuntimeStoreError:
                pass
            if not self._reserved:
                raise WorkerRequestError("blackboard budget unavailable")
        if self._remaining < len(_NOTICE):
            raise WorkerRequestError("blackboard budget exhausted")
        # Do not mutate notes if the success acknowledgement cannot fit.
        if (request.get("action") == "save"
                and self._remaining < _SAVE_ACK + len(_NOTICE)):
            return self._exhausted()
        try:
            result = self._dispatch(request)
        except BlackboardError as error:
            result = {"status": str(error)}
        frame = encode_frame(serialize(result))
        if len(frame) + len(_NOTICE) <= self._remaining:
            return frame
        return self._exhausted()

    def _exhausted(self) -> bytes:
        # Reserve one terminal notice, then leave no usable balance.
        self._remaining = len(_NOTICE)
        return _NOTICE

    def _dispatch(self, request: dict) -> dict:
        action = request.get("action")
        keys = set(request)
        if not all(isinstance(value, str) for value in request.values()):
            raise BlackboardError("INVALID_REQUEST")
        if action == "save" and {"action", "title", "content"} <= keys <= {
            "action", "title", "content", "format",
        }:
            return self._store.save(
                request["title"], request["content"], request.get("format", "text"),
                execution=self._execution,
            )
        cursor = request.get("cursor")
        if cursor is not None and not re.fullmatch(r"[0-9a-f]{64,68}", cursor):
            raise BlackboardError("INVALID_CURSOR")
        if action == "list" and keys <= {"action", "cursor"}:
            return self._store.list(cursor)
        if action == "read" and {"action", "id"} <= keys <= {"action", "id", "cursor"}:
            return self._store.read(request["id"], cursor)
        raise BlackboardError("INVALID_REQUEST")
