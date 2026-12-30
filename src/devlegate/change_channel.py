# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Execution-scoped, owner-polled Change Explorer channel."""

from __future__ import annotations

import hmac
import json
import os
import secrets
from collections.abc import Callable
from pathlib import Path

from devlegate.change_explorer import ImmutableExplorer, ObservationError, serialize
from devlegate.change_revisions import RevisionNamespace
from devlegate.ipc_protocol import encode_frame
from devlegate.worker_request_channel import WorkerRequestChannel, WorkerRequestError


class RevisionChannel(WorkerRequestChannel):
    def __init__(self, path: Path, namespace: RevisionNamespace | None,
                 authorized: Callable[[int], bool], repo: Path | None = None, *,
                 git_dir: Path | None = None, common_dir: Path | None = None) -> None:
        self.token = secrets.token_hex(32)
        self.namespace = namespace
        self.authorized = authorized
        self.explorer = (ImmutableExplorer(
            repo, namespace, secrets.token_bytes(32),
            git_dir=git_dir, common_dir=common_dir,
        ) if repo is not None and namespace is not None else None)
        self._disabled = False
        self._budget_notice = encode_frame(serialize(self._status("BUDGET_EXHAUSTED")))
        super().__init__(
            path, self._revision_reply, requests=4096, response_bytes=65536,
            response_limit=8192, session_seconds=float("inf"),
        )

    def poll(self) -> None:
        if self._disabled:
            return
        try:
            super().poll()
        except (WorkerRequestError, OSError):
            # An exhausted or broken optional read channel must not terminate
            # the worker or change execution authorization.
            self.close()

    def close(self) -> None:
        if not self._disabled:
            self._disabled = True
            super().close()

    @staticmethod
    def _status(status: str) -> dict:
        return {"status": status, "complete": False, "has_more": False,
                "next_cursor": None}

    def _authorized_peer(self) -> bool:
        credentials = self.peer_credentials()
        if credentials is None:
            return False
        pid, uid, _gid = credentials
        return uid == os.getuid() and pid > 0 and self.authorized(pid)

    def _revision_reply(self, raw: bytes) -> bytes:
        if self._remaining < len(self._budget_notice):
            raise WorkerRequestError("Change Explorer budget exhausted")
        try:
            request = json.loads(raw)
            valid = (isinstance(request, dict)
                     and isinstance(request["token"], str)
                     and isinstance(request.get("operation"), str)
                     and hmac.compare_digest(request["token"], self.token)
                     and self._authorized_peer())
        except (ValueError, OSError, KeyError, TypeError, RecursionError):
            valid = False
        if not valid:
            result = self._status("UNAVAILABLE")
        elif request.get("operation") == "revisions" and set(request) == {
            "token", "operation",
        } and self.namespace is not None:
            result = {**self._status("OK"), "complete": True,
                      **self.namespace.inventory()}
        elif request.get("operation") in {"revisions", "changes", "diff", "check"} and (
            self.namespace is None
        ):
            result = self._status("HISTORY_UNAVAILABLE")
        else:
            operation = request.get("operation")
            required = {"token", "operation", "from", "to"}
            if operation == "diff":
                required.add("path")
            allowed = required | {"cursor"}
            if (operation not in {"changes", "diff", "check"} or self.explorer is None
                    or not required <= set(request) <= allowed
                    or not all(isinstance(request[k], str) for k in required)
                    or ("cursor" in request
                        and not isinstance(request["cursor"], str))):
                result = self._status("UNAVAILABLE")
            else:
                try:
                    args = [request["from"], request["to"]]
                    if operation == "diff":
                        args.append(request["path"])
                    result = getattr(self.explorer, operation)(
                        *args, cursor=request.get("cursor")
                    )
                except (ObservationError, OSError, ValueError) as error:
                    status = (str(error) if isinstance(error, ObservationError)
                              else "UNAVAILABLE")
                    result = self._status(status)
        payload = serialize(result)
        if len(payload) > 8192:
            payload = serialize(self._status("TOO_LARGE"))
        frame = encode_frame(payload)
        if len(frame) + len(self._budget_notice) > self._remaining:
            self._remaining = len(self._budget_notice)
            return self._budget_notice
        return frame
