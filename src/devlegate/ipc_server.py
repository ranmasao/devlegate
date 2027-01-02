# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Small Unix-domain IPC server for service views and command submission."""

from __future__ import annotations

import errno
import os
import re
import socket
import stat
import struct
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from devlegate import __version__
from devlegate.ipc_protocol import (
    MAX_PAYLOAD_BYTES,
    IPCProtocolError,
    IPCRequest,
    encode_error_response,
    encode_success_response,
    mutation_retransmission,
    parse_request,
    receive_frame,
    send_frame,
    validate_request_id,
)
from devlegate.platform_support import hosted_runtime_supported
from devlegate.runtime import DevlegateError

UNIX_SOCKET_PATH_MAX_BYTES = 107
_SOCKET_DIRECTORY_MODE = 0o700
_SOCKET_MODE = 0o600
_PEER_CREDENTIALS = struct.Struct("3i")
_FALLBACK_DIRECTORY_PREFIX = f".devlegate-sockets-{os.getuid()}-"
_INSTANCE_ID = uuid.uuid4().hex
_LIFECYCLE_RECIPIENT_FIELDS = {"expected_instance_id", "expected_pid"}


def _validate_lifecycle_recipient(request: IPCRequest) -> None:
    """Refuse a lifecycle request not bound to the exact receiving instance."""
    expected = set(request.payload) & _LIFECYCLE_RECIPIENT_FIELDS
    if not expected:
        return
    if expected != _LIFECYCLE_RECIPIENT_FIELDS:
        raise IPCProtocolError(
            "invalid_request", f"{request.method} expected recipient is incomplete"
        )
    instance_id = request.payload["expected_instance_id"]
    pid = request.payload["expected_pid"]
    if (
        not isinstance(instance_id, str)
        or not instance_id
        or type(pid) is not int
    ):
        raise IPCProtocolError(
            "invalid_request", f"{request.method} expected recipient is invalid"
        )
    if instance_id != _INSTANCE_ID or pid != os.getpid():
        raise IPCProtocolError(
            "recipient_mismatch",
            f"{request.method} recipient identity changed before admission",
        )


def _service_identity(engine: object | None = None) -> dict[str, object]:
    identity: dict[str, object] = {
        "service": "devlegate",
        "version": __version__,
        "protocol_version": 1,
        "pid": os.getpid(),
        "instance_id": _INSTANCE_ID,
    }
    lifecycle = getattr(engine, "lifecycle_status_payload", None)
    if lifecycle is not None:
        lifecycle_payload = lifecycle()
        identity["lifecycle"] = lifecycle_payload
        identity["ready"] = lifecycle_payload.get("ready") is True
    return identity


def dispatch_read_only(engine: object, request: IPCRequest) -> dict[str, object]:
    """Dispatch read-only methods through the service API."""
    if request.method == "ping":
        return _service_identity(engine)
    if request.method == "status":
        result = engine.published_status_payload()
        result["service"] = _service_identity(engine)
        return result
    if request.method == "retry-candidates":
        if set(request.payload) - {"ticket_id"}:
            raise IPCProtocolError(
                "invalid_request", "invalid retry observation fields",
            )
        ticket = request.payload.get("ticket_id")
        if "ticket_id" in request.payload and (
            not isinstance(ticket, str) or not ticket
        ):
            raise IPCProtocolError("invalid_request", "retry ticket_id must be text")
        try:
            candidates = engine.published_retry_candidates_view()
        except DevlegateError:
            if ticket is None:
                raise
            candidates = ()
        if ticket is not None:
            candidates = tuple(c for c in candidates if c["id"] == ticket)
            if not candidates:
                candidates = engine.published_retry_target_view(ticket)
        return {"candidates": list(candidates)}
    if request.method == "drop-candidates":
        return {"candidates": list(engine.published_drop_candidates_view())}
    if request.method == "workspace-ls":
        if request.payload:
            raise IPCProtocolError(
                "invalid_request", "workspace ls does not accept options"
            )
        return engine.submit_workspace_ls(request_id=request.request_id)
    if request.method == "cleanup-workspaces":
        apply, limit = _cleanup_options(request)
        if apply:
            raise IPCProtocolError(
                "invalid_request", "apply requires mutable admission",
            )
        return engine.submit_cleanup_workspaces(
            apply=False, limit=limit, request_id=request.request_id,
        )
    if request.method == "inspect":
        from devlegate.inspection import validate_identity

        if request.payload.get("object_type") == "telemetry":
            from devlegate.telemetry_inspection import validate_selector

            if set(request.payload) != {
                "object_type", "scope", "identity", "limit", "offset",
            }:
                raise IPCProtocolError("invalid_request", "invalid telemetry fields")
            options = {key: value for key, value in request.payload.items()
                       if key != "object_type"}
            try:
                validate_selector(**options)
            except ValueError as error:
                raise IPCProtocolError("invalid_request", str(error)) from error
            return engine.submit_telemetry_inspect(**options)
        if request.payload.get("object_type") == "service":
            request_id = request.payload.get("request_id")
            if set(request.payload) != {"object_type", "request_id"}:
                raise IPCProtocolError(
                    "invalid_request", "invalid request inspection lookup identity",
                )
            validate_request_id(request_id)
            result = engine.inspect_request(request_id)
            result["instance_id"] = _INSTANCE_ID
            return result
        if set(request.payload) not in (
            {"object_type", "object_id"},
            {"object_type", "object_id", "include_prompt"},
            {"object_type", "object_id", "exact"},
        ):
            raise IPCProtocolError("invalid_request", "invalid inspection fields")
        try:
            validate_identity(**request.payload)
        except ValueError as error:
            raise IPCProtocolError("invalid_request", str(error)) from error
        return engine.submit_inspect(
            **request.payload, request_id=request.request_id,
        )
    raise IPCProtocolError("unknown_method", f"unsupported method: {request.method}")


def _cleanup_options(request: IPCRequest) -> tuple[bool, int]:
    if set(request.payload) - {"apply", "limit"}:
        raise IPCProtocolError("invalid_request", "invalid workspace prune fields")
    apply = request.payload.get("apply", False)
    limit = request.payload.get("limit", 100)
    if type(apply) is not bool or type(limit) is not int or not 1 <= limit <= 10000:
        raise IPCProtocolError(
            "invalid_request", "prune requires boolean apply and limit 1..10000",
        )
    return apply, limit


def dispatch_mutation(
    engine: object,
    request: IPCRequest,
    *,
    lifecycle: Callable[[str, str, bool], dict[str, object]] | None = None,
) -> dict[str, object]:
    """Validate and submit a mutation without executing it on the IPC thread."""
    if request.method == "cleanup-workspaces":
        apply, limit = _cleanup_options(request)
        if not apply:
            raise IPCProtocolError(
                "invalid_request", "prune preview requires read-only admission",
            )
        return engine.submit_cleanup_workspaces(
            apply=apply, limit=limit, request_id=request.request_id,
        )
    if request.method == "reset":
        from devlegate.tickets import is_canonical_ticket_name

        ticket_id = request.payload.get("ticket_id")
        if set(request.payload) != {"ticket_id"} or not isinstance(ticket_id, str) or (
            not is_canonical_ticket_name(f"{ticket_id}.md")
        ):
            raise IPCProtocolError(
                "invalid_request", "reset requires one canonical ticket ID"
            )
        return engine.submit_reset(ticket_id, request_id=request.request_id)
    if request.method in {"stop", "restart"}:
        allowed = {"force", *_LIFECYCLE_RECIPIENT_FIELDS}
        if set(request.payload) - allowed:
            raise IPCProtocolError(
                "invalid_request", f"{request.method} payload fields are invalid"
            )
        if lifecycle is None:
            raise IPCProtocolError(
                "unknown_method", f"unsupported method: {request.method}"
            )
        force = request.payload.get("force", False)
        if not isinstance(force, bool):
            raise IPCProtocolError(
                "invalid_request", f"{request.method} force must be boolean"
            )
        _validate_lifecycle_recipient(request)
        lifecycle_result = lifecycle(request.method, request.request_id, force)
        return {
            "accepted": True,
            "instance_id": _INSTANCE_ID,
            "pid": os.getpid(),
            **lifecycle_result,
        }
    if request.method == "retry":
        expected_fields = {
            "expected_execution", "expected_cycle", "expected_generation",
        }
        if (set(request.payload) - {"ticket_id", "force", *expected_fields}
                or "ticket_id" not in request.payload):
            raise IPCProtocolError(
                "invalid_request", "retry payload fields are invalid"
            )
        ticket_id = request.payload["ticket_id"]
        if not isinstance(ticket_id, str) or not ticket_id:
            raise IPCProtocolError(
                "invalid_request", "retry ticket_id must be non-empty text"
            )
        force = request.payload.get("force", False)
        if not isinstance(force, bool):
            raise IPCProtocolError("invalid_request", "retry force must be boolean")
        expected = {key: request.payload[key] for key in expected_fields
                    if key in request.payload}
        if expected and (set(expected) != expected_fields or not all(
            isinstance(value, str) and value for value in expected.values()
        )):
            raise IPCProtocolError(
                "invalid_request", "retry requires exact expected binding",
            )
        if expected:
            validate_request_id(expected["expected_execution"])
            validate_request_id(expected["expected_cycle"])
            if re.fullmatch(r"[0-9a-f]{64}", expected["expected_generation"]) is None:
                raise IPCProtocolError(
                    "invalid_request",
                    "retry expected_generation must be a SHA-256 identity",
                )
        if force:
            return engine.submit_retry(
                ticket_id, force=True, request_id=request.request_id,
                **({"expected": expected} if expected else {}),
            )
        return engine.submit_retry(ticket_id, request_id=request.request_id,
                                   **({"expected": expected} if expected else {}))
    if request.method == "drop":
        if set(request.payload) != {"ticket_id", "execution_id"}:
            raise IPCProtocolError(
                "invalid_request", "drop payload fields are invalid"
            )
        ticket_id = request.payload["ticket_id"]
        execution_id = request.payload["execution_id"]
        if not isinstance(ticket_id, str) or not ticket_id:
            raise IPCProtocolError(
                "invalid_request", "drop ticket_id must be non-empty text"
            )
        if not isinstance(execution_id, str) or not execution_id:
            raise IPCProtocolError(
                "invalid_request", "drop execution_id must be non-empty text"
            )
        return engine.submit_drop(
            ticket_id, execution_id, request_id=request.request_id
        )
    if request.method == "abandonment-recover":
        payload = request.payload
        if set(payload) != {"ticket_id", "execution_id", "observed_head", "terminate"}:
            raise IPCProtocolError(
                "invalid_request", "invalid abandonment recovery fields"
            )
        if not all(isinstance(payload[key], str) and payload[key]
                   for key in ("ticket_id", "execution_id", "observed_head")) or (
            type(payload["terminate"]) is not bool
        ):
            raise IPCProtocolError(
                "invalid_request", "invalid abandonment recovery identity"
            )
        return engine.submit_abandonment_recover(
            payload["ticket_id"], payload["execution_id"], payload["observed_head"],
            terminate=payload["terminate"], request_id=request.request_id,
        )
    if request.method in {"reconcile-resolve", "reconcile-authorize-product"}:
        resolve = request.method == "reconcile-resolve"
        fields = {"ticket_id", "candidate", "candidate_digest"} if resolve else {
            "ticket_id", "execution_id", "to",
        }
        payload = request.payload
        if set(payload) != fields or any(
            not isinstance(value, str) or not value or "\0" in value
            for value in payload.values()
        ):
            raise IPCProtocolError("invalid_request", "invalid reconciliation payload")
        if resolve:
            return engine.submit_reconcile_resolve(
                payload["ticket_id"], request_id=request.request_id,
                candidate=payload["candidate"],
                candidate_digest=payload["candidate_digest"],
            )
        return engine.submit_reconcile_authorize_product(
            payload["ticket_id"], payload["execution_id"], payload["to"],
            request_id=request.request_id,
        )
    if request.method == "reconcile-control":
        if set(request.payload) != {"from", "to"}:
            raise IPCProtocolError(
                "invalid_request",
                "control reconciliation payload fields are invalid",
            )
        from_head = request.payload["from"]
        to_head = request.payload["to"]
        if not isinstance(from_head, str) or not from_head:
            raise IPCProtocolError(
                "invalid_request", "control reconciliation from must be non-empty text"
            )
        if not isinstance(to_head, str) or not to_head:
            raise IPCProtocolError(
                "invalid_request", "control reconciliation to must be non-empty text"
            )
        return engine.submit_reconcile_control(
            from_head, to_head, request_id=request.request_id
        )
    raise IPCProtocolError(
        "unknown_method", f"unsupported method: {request.method}"
    )


def dispatch_request(
    engine: object,
    request: IPCRequest,
    *,
    lifecycle: Callable[[str, str, bool], dict[str, object]] | None = None,
) -> dict[str, object]:
    """Dispatch a request without duplicating method ownership knowledge."""
    if (request.method == "cleanup-workspaces"
            and request.payload.get("apply", False) is False):
        return dispatch_read_only(engine, request)
    token = mutation_retransmission.set(request.retransmission)
    try:
        try:
            return dispatch_mutation(engine, request, lifecycle=lifecycle)
        except IPCProtocolError as error:
            if error.code != "unknown_method":
                raise
            return dispatch_read_only(engine, request)
    finally:
        mutation_retransmission.reset(token)


class UnixIPCServer:
    """Serve independently framed client connections over a project-local socket."""

    def __init__(
        self,
        engine: object,
        socket_path: Path,
        *,
        lifecycle: Callable[[str, str, bool], dict[str, object]] | None = None,
    ) -> None:
        self.engine = engine
        self.path = socket_path
        self.lifecycle = lifecycle
        self._listener: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._connection_lock = threading.Lock()
        self._active_connections: dict[int, _ConnectionState] = {}
        self._bound_identity: tuple[int, int] | None = None

    def start(self) -> None:
        path_bytes = len(str(self.path).encode())
        if path_bytes > UNIX_SOCKET_PATH_MAX_BYTES:
            raise DevlegateError(
                "IPC socket path is too long for Unix-domain sockets: "
                f"{self.path} ({path_bytes} bytes; maximum is "
                f"{UNIX_SOCKET_PATH_MAX_BYTES})"
            )
        self._prepare_socket_directory()
        self._prepare_endpoint()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(str(self.path))
            self._bound_identity = self._path_identity()
            listener.listen(8)
            listener.settimeout(0.2)
            os.chmod(self.path, _SOCKET_MODE)
        except OSError:
            listener.close()
            self._remove_owned_socket()
            raise
        self._listener = listener
        self._thread = threading.Thread(
            target=self._serve, name="devlegate-ipc", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        with self._connection_lock:
            self._stop.set()
            active = tuple(self._active_connections.values())
        listener = self._listener
        if listener is not None:
            listener.close()
        with self._connection_lock:
            idle = tuple(
                state.connection
                for state in active
                if not state.pending_responses
            )
        self._close_connections(idle)
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2)
        deadline = time.monotonic() + 2
        for state in active:
            for response_settled in tuple(state.pending_responses):
                response_settled.wait(timeout=max(0, deadline - time.monotonic()))
        self._close_connections(self._connections_snapshot())
        for state in active:
            if state.handler is not None:
                state.handler.join(timeout=max(0, deadline - time.monotonic()))
        self._listener = None
        self._thread = None
        self._remove_owned_socket()

    def _connections_snapshot(self) -> tuple[socket.socket, ...]:
        with self._connection_lock:
            return tuple(
                state.connection for state in self._active_connections.values()
            )

    @staticmethod
    def _close_connections(connections) -> None:
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                connection.close()
            except OSError:
                pass

    def _prepare_socket_directory(self) -> None:
        parent = self.path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
            info = os.lstat(parent)
        except OSError as error:
            raise DevlegateError(
                f"cannot prepare IPC socket directory {parent}: {error}"
            ) from error
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise DevlegateError(
                f"IPC socket directory is not a real directory: {parent}"
            )
        if info.st_uid != os.geteuid():
            raise DevlegateError(f"IPC socket directory has unsafe ownership: {parent}")
        try:
            if stat.S_IMODE(info.st_mode) != _SOCKET_DIRECTORY_MODE:
                os.chmod(parent, _SOCKET_DIRECTORY_MODE)
        except OSError as error:
            raise DevlegateError(
                f"cannot secure IPC socket directory {parent}: {error}"
            ) from error

    def _prepare_endpoint(self) -> None:
        try:
            info = os.lstat(self.path)
        except FileNotFoundError:
            return
        except OSError as error:
            raise DevlegateError(
                f"cannot inspect IPC socket path {self.path}: {error}"
            ) from error
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISSOCK(info.st_mode):
            raise DevlegateError(f"IPC socket path is not a socket: {self.path}")
        if info.st_uid != os.geteuid():
            raise DevlegateError(f"IPC socket path has unsafe ownership: {self.path}")
        active = self._probe_endpoint()
        if active is None:
            raise DevlegateError(
                f"IPC socket endpoint cannot be safely classified: {self.path}"
            )
        if active:
            raise DevlegateError(f"IPC socket endpoint is active: {self.path}")
        try:
            self.path.unlink()
        except OSError as error:
            raise DevlegateError(
                f"cannot remove stale IPC socket {self.path}: {error}"
            ) from error

    def _probe_endpoint(self) -> bool | None:
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(0.2)
        try:
            probe.connect(str(self.path))
            return True
        except (ConnectionRefusedError, FileNotFoundError):
            return False
        except TimeoutError:
            return None
        except OSError as error:
            if error.errno == errno.ECONNREFUSED:
                return False
            return None
        finally:
            probe.close()

    def _path_identity(self) -> tuple[int, int]:
        info = os.lstat(self.path)
        return info.st_dev, info.st_ino

    def _remove_owned_socket(self) -> None:
        identity = self._bound_identity
        if identity is None:
            return
        try:
            info = os.lstat(self.path)
        except FileNotFoundError:
            self._bound_identity = None
            self._remove_empty_fallback_directory()
            return
        except OSError:
            return
        if (
            info.st_uid == os.geteuid()
            and stat.S_ISSOCK(info.st_mode)
            and (info.st_dev, info.st_ino) == identity
        ):
            try:
                self.path.unlink()
            except OSError:
                return
            self._remove_empty_fallback_directory()
        self._bound_identity = None

    def _remove_empty_fallback_directory(self) -> None:
        parent = self.path.parent
        if parent.parent != Path("/tmp") or not parent.name.startswith(
            _FALLBACK_DIRECTORY_PREFIX
        ):
            return
        suffix = parent.name.removeprefix(_FALLBACK_DIRECTORY_PREFIX)
        if len(suffix) != 8 or any(char not in "0123456789abcdef" for char in suffix):
            return
        try:
            info = os.lstat(parent)
            if (
                not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.geteuid()
            ):
                return
            parent.rmdir()
        except OSError:
            pass

    def _serve(self) -> None:
        listener = self._listener
        if listener is None:
            return
        while not self._stop.is_set():
            try:
                connection, _address = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                continue
            if not _peer_credentials_are_current_user(connection):
                connection.close()
                continue
            handler = threading.Thread(
                target=self._handle_connection,
                args=(connection,),
                name="devlegate-ipc-client",
                daemon=True,
            )
            with self._connection_lock:
                if self._stop.is_set():
                    connection.close()
                    continue
                self._active_connections[id(connection)] = _ConnectionState(
                    connection, handler
                )
                handler.start()

    def _handle_connection(self, connection: socket.socket) -> None:
        try:
            self._serve_connection(connection)
        finally:
            with self._connection_lock:
                self._active_connections.pop(id(connection), None)
            connection.close()

    def _admit_request(self, connection: socket.socket) -> threading.Event | None:
        with self._connection_lock:
            if self._stop.is_set():
                return None
            state = self._active_connections.get(id(connection))
            if state is None:
                return None
            response_settled = threading.Event()
            state.pending_responses.add(response_settled)
            return response_settled

    def _settle_response(
        self, connection: socket.socket, response_settled: threading.Event
    ) -> None:
        with self._connection_lock:
            state = self._active_connections.get(id(connection))
            if state is not None:
                state.pending_responses.discard(response_settled)
        response_settled.set()

    def _serve_connection(self, connection: socket.socket) -> None:
        stream = connection.makefile("rwb")
        try:
            while not self._stop.is_set():
                request: IPCRequest | None = None
                response_settled: threading.Event | None = None
                fatal = False
                try:
                    payload = receive_frame(stream)
                    if payload is None:
                        return
                    response_settled = self._admit_request(connection)
                    if response_settled is None:
                        return
                    request = parse_request(payload)
                    from devlegate.change_explorer import observation_budget

                    token = None
                    if ((request.method == "inspect"
                            and request.payload.get("object_type") in {
                                "ticket", "execution", "workspace", "telemetry",
                            }) or request.method == "workspace-ls"
                            or (request.method == "cleanup-workspaces"
                                and request.payload.get("apply", False) is False)):
                        def cancelled():
                            if self._stop.is_set():
                                return True
                            try:
                                return connection.recv(
                                    1, socket.MSG_PEEK | socket.MSG_DONTWAIT,
                                ) == b""
                            except BlockingIOError:
                                return False
                            except OSError:
                                return True

                        from devlegate.runtime import OBSERVATION_WAIT_SECONDS

                        token = observation_budget.set((
                            time.monotonic() + OBSERVATION_WAIT_SECONDS, cancelled,
                        ))
                    try:
                        result = dispatch_request(
                            self.engine, request, lifecycle=self.lifecycle
                        )
                    finally:
                        if token is not None:
                            observation_budget.reset(token)
                    response = encode_success_response(request.request_id, result)
                    if (request.method == "inspect"
                            and len(response) > MAX_PAYLOAD_BYTES):
                        observation = result.get("observation", {})
                        prompt = dict(observation.get("worker_prompt", {}))
                        if "text" in prompt:
                            del prompt["text"]
                            prompt["text_status"] = "unavailable"
                            prompt["text_reason"] = (
                                "Exact prompt plus committed evidence exceeds the "
                                "local IPC limit; omit --prompt for committed "
                                "evidence only."
                            )
                            response = encode_success_response(request.request_id, {
                                **result,
                                "observation": {**observation, "worker_prompt": prompt},
                            })
                    if len(response) > MAX_PAYLOAD_BYTES:
                        if request.method == "inspect":
                            raise IPCProtocolError(
                                "response_too_large",
                                "Inspection exceeds the local IPC limit",
                            )
                        if (request.method == "workspace-ls"
                                or (request.method == "cleanup-workspaces"
                                    and request.payload.get("apply", False) is False)):
                            raise IPCProtocolError(
                                "response_too_large",
                                "Local workspace inventory exceeds the IPC limit; "
                                "use workspace prune --dry-run --limit with a "
                                "smaller limit, or inspect workspace ID for detail",
                            )
                except IPCProtocolError as error:
                    response = encode_error_response(
                        request.request_id if request is not None else "",
                        error.code,
                        error.message,
                    )
                    fatal = error.fatal
                except (DevlegateError, OSError) as error:
                    response = encode_error_response(
                        request.request_id if request is not None else "",
                        getattr(error, "code", "application_error"),
                        str(error),
                    )
                    fatal = True
                try:
                    send_frame(stream, response)
                except (IPCProtocolError, OSError):
                    return
                finally:
                    if response_settled is not None:
                        self._settle_response(connection, response_settled)
                if fatal:
                    return
        finally:
            try:
                stream.close()
            except OSError:
                pass


@dataclass
class _ConnectionState:
    connection: socket.socket
    handler: threading.Thread
    pending_responses: set[threading.Event] = field(default_factory=set)


def _peer_credentials_are_current_user(connection: socket.socket) -> bool:
    if not hosted_runtime_supported():
        return False
    try:
        credentials = connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, _PEER_CREDENTIALS.size
        )
        _pid, uid, _gid = _PEER_CREDENTIALS.unpack(credentials)
    except (AttributeError, OSError, struct.error):
        return False
    return uid == os.geteuid()


__all__ = [
    "UnixIPCServer",
    "dispatch_mutation",
    "dispatch_read_only",
    "dispatch_request",
]
