# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""OpenCode preparation and event interpretation, without process authority."""

import dataclasses
import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

from devlegate.blackboard_channel import BlackboardChannel
from devlegate.change_channel import RevisionChannel
from devlegate.evidence_channel import EvidenceSocket
from devlegate.provider_observation import normalize_provider
from devlegate.worker_egress import EventIdentity, HarnessError, HarnessObservation
from devlegate.worker_telemetry import StepFact, ToolFact


class OpenCodeProtocolError(ValueError):
    """Bounded diagnostics only; never include the discarded payload."""


@dataclasses.dataclass(frozen=True)
class DecodedEvent:
    identity: EventIdentity
    display: tuple[str, ...] = ()
    error: HarnessError | None = None
    telemetry: StepFact | ToolFact | None = None


def _identifier(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", value):
        return value
    return None


def _integer(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else None


def _header_integer(headers: object, key: str) -> int | None:
    value = headers.get(key) if isinstance(headers, dict) else None
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        return _integer(int(value))
    return None


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    raise ValueError("nonstandard JSON constant")


class OpenCodeDecoder:
    """Interpret the supported run --format json seam, without process policy.

    Missing attribution remains unknown. Only the CLI envelope supplies session
    authority; nested errors and exported message history are never inspected.
    Keep the latest error and event, not an unbounded session transcript.
    """

    def __init__(self, configured_model: str | None = None,
                 expected_session: str | None = None) -> None:
        self.configured_model = configured_model
        self.expected_session = expected_session
        self.observation = HarnessObservation()
        # One ordered context, independent of telemetry enqueue/write success.
        # Missing or conflicting message identity never implies a match.
        self._step: tuple[str | None, str | None] = (None, None)
        self._step_finish: str | None = None
        self._step_finished = False

    def decode(
        self, raw: bytes, *, semantic_handler: Callable[[object], None] | None = None,
    ) -> DecodedEvent:
        try:
            event = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields,
                               parse_constant=_reject_constant)
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise OpenCodeProtocolError("invalid JSON event on stdout") from None
        # Semantic egress independently inspects every parsed report candidate,
        # even when its envelope subsequently fails transport validation. A later
        # valid report must not erase a malformed/duplicate reserved invocation.
        if semantic_handler is not None:
            semantic_handler(event)
        if (not isinstance(event, dict)
                or not isinstance(event.get("type"), str)
                or event["type"] not in {
                    "error", "reasoning", "step_finish", "step_start",
                    "text", "tool_use",
                }):
            raise OpenCodeProtocolError("unsupported event on stdout")
        kind = event["type"]
        session = _identifier(event.get("sessionID"))
        if "sessionID" in event and session is None:
            raise OpenCodeProtocolError("invalid session identity on stdout")
        if self.expected_session is not None and session != self.expected_session:
            raise OpenCodeProtocolError("event differs from expected session identity")
        previous = self.observation
        if session and previous.session_id and session != previous.session_id:
            raise OpenCodeProtocolError("conflicting session identity on stdout")
        part = event.get("part", {})
        if not isinstance(part, dict):
            raise OpenCodeProtocolError("invalid event part on stdout")
        if "sessionID" in part and part["sessionID"] != session:
            raise OpenCodeProtocolError("conflicting part session identity on stdout")
        if any(key in part and _identifier(part[key]) is None
               for key in ("id", "messageID", "callID")):
            raise OpenCodeProtocolError("invalid part identity on stdout")
        if (kind in {"step_start", "step_finish"}
                and part.get("type") != kind.replace("_", "-")):
            raise OpenCodeProtocolError("invalid step event on stdout")
        identity = EventIdentity(kind, session, _identifier(part.get("id")),
                                 _identifier(part.get("messageID")),
                                 _identifier(part.get("callID")),
                                 _integer(event.get("timestamp")))
        display: tuple[str, ...] = ()
        error = None
        telemetry = None
        if kind in {"step_start", "step_finish"}:
            if kind == "step_start":
                self._step = (identity.message_id, identity.part_id)
                self._step_finish = None
                self._step_finished = False
            matched_step = (
                self._step[1] if identity.message_id is not None
                and identity.message_id == self._step[0]
                and (not self._step_finished
                     or (identity.part_id is not None
                         and self._step_finish == identity.part_id)) else None
            )
            if kind == "step_finish":
                self._step = (identity.message_id, matched_step or identity.part_id)
                self._step_finish = identity.part_id
                self._step_finished = True
            tokens = part.get("tokens")
            tokens = tokens if isinstance(tokens, dict) else {}
            cache = tokens.get("cache")
            cache = cache if isinstance(cache, dict) else {}
            cost = part.get("cost")
            telemetry = StepFact(
                kind, identity.part_id, identity.message_id, identity.timestamp_ms,
                _integer(tokens.get("input")), _integer(tokens.get("output")),
                _integer(tokens.get("reasoning")), _integer(cache.get("read")),
                _integer(cache.get("write")),
                (float(cost) if type(cost) in (int, float)
                 and 0 <= cost <= 1e15 else None),
                self._step[1],
            )
        if kind in {"text", "reasoning"}:
            if not isinstance(part.get("text"), str):
                raise OpenCodeProtocolError("text event has no text part")
            display = (part["text"] + "\n",)
        elif kind == "tool_use":
            state = part.get("state")
            if (not isinstance(part.get("tool"), str) or not isinstance(state, dict)
                    or not isinstance(state.get("status"), str)
                    or state["status"] not in {
                        "pending", "running", "completed", "error",
                    }):
                raise OpenCodeProtocolError("invalid tool event on stdout")
            tool = part["tool"]
            timing = state.get("time")
            timing = timing if isinstance(timing, dict) else {}
            telemetry = ToolFact(
                ("call:" + identity.call_id if identity.call_id else
                 "part:" + identity.part_id if identity.part_id else None),
                _identifier(tool), state["status"],
                _integer(timing.get("start")), _integer(timing.get("end")),
                (self._step[1] if identity.message_id is not None
                 and identity.message_id == self._step[0] else None),
            )
            display = (f"OpenCode tool: {tool}\n",)
            if tool != "devlegate_blackboard":
                if (state["status"] == "completed"
                        and isinstance(state.get("output"), str)):
                    display += (state["output"],)
                elif state["status"] == "error":
                    # Do not log arbitrary error messages/headers containing secrets.
                    display += ("OpenCode tool failed\n",)
        elif kind == "error":
            value = event.get("error")
            if not isinstance(value, dict):
                raise OpenCodeProtocolError("invalid error event on stdout")
            data = value.get("data", {})
            if not isinstance(data, dict):
                data = {}
            body = data.get("responseBody")
            response = {}
            if isinstance(body, str):
                try:
                    if len(body.encode("utf-8")) <= 65536:
                        parsed = json.loads(body, object_pairs_hook=_unique_fields,
                                            parse_constant=_reject_constant)
                        # JSON escapes can also decode to lone surrogates. Reject
                        # the whole optional body, including malformed unused data.
                        json.dumps(parsed, ensure_ascii=False).encode("utf-8")
                        if (isinstance(parsed, dict)
                                and isinstance(parsed.get("error"), dict)):
                            response = parsed["error"]
                except (ValueError, UnicodeEncodeError, RecursionError):
                    pass
            if any(key in response and _integer(response[key]) is None
                   for key in ("resets_at", "resets_in_seconds")):
                # Preserve explicit exhaustion, but neither optional reset can
                # establish a deadline when the other is unusable.
                response = {**response, "resets_at": None, "resets_in_seconds": None}
            error = HarnessError(
                identity, _identifier(value.get("name")),
                _integer(data.get("statusCode")),
                (data.get("isRetryable")
                 if type(data.get("isRetryable")) is bool else None),
                _identifier(response.get("type")),
                _integer(response.get("limit_window_minutes")),
                _integer(response.get("resets_at")),
                _integer(response.get("resets_in_seconds")),
                _header_integer(data.get("responseHeaders"), "retry-after-ms"),
                _header_integer(data.get("responseHeaders"), "retry-after"),
                response_error_code=_identifier(response.get("code")),
            )
            display = ("OpenCode error\n",)
        last_error = error or previous.last_error
        if error is None and last_error is not None:
            last_error = dataclasses.replace(last_error, terminal=False)
        self.observation = HarnessObservation(
            session or previous.session_id, identity, last_error,
        )
        return DecodedEvent(identity, display, error, telemetry)

    def finish(self, returncode: int, transport_ok: bool) -> HarnessObservation:
        observation = self.observation
        error = observation.last_error
        if (error and error.terminal is None and error.identity.session_id
                and error.name in {
                    "APIError", "UnknownError", "ProviderAuthError",
                    "MessageAbortedError", "ContextOverflowError",
                    "StructuredOutputError",
                }
                and transport_ok and returncode > 0):
            error = dataclasses.replace(error, terminal=True)
        observation = dataclasses.replace(observation, last_error=error)
        return dataclasses.replace(
            observation,
            inference=normalize_provider(self.configured_model, observation),
        )


def resource(name: str) -> str:
    return files("devlegate").joinpath("opencode_tools", name).read_text("utf-8")


def blackboard_tool(path: Path, token: str) -> str:
    """Bind only the owner-provided endpoint, never worker arguments."""
    return (f"const endpoint = {json.dumps([str(path), token])}\n"
            + resource("blackboard.ts"))


def evidence_tool(socket_path: Path, manifest_id: str) -> str:
    return (f"const endpoint = {json.dumps([str(socket_path), manifest_id])}\n"
            + resource("evidence.ts"))


def revisions_tool(path: Path, token: str) -> str:
    return (f"const endpoint = {json.dumps([str(path), token])}\n"
            + resource("revisions.ts") + resource("change_client.ts"))


def comparison_tool(path: Path, token: str, operation: str) -> str:
    if operation not in {"changes", "diff", "check"}:
        raise ValueError("unknown operation")
    return (f"const endpoint = {json.dumps([str(path), token])}\n"
            + resource(f"{operation}.ts") + resource("change_client.ts"))


@dataclasses.dataclass(frozen=True)
class PreparedBlackboard:
    channel: BlackboardChannel
    config_dir: Path

    @classmethod
    def install(
        cls, channel: BlackboardChannel, config_dir: Path,
    ) -> "PreparedBlackboard":
        """Stage the optional tool before committing the effective prompt."""
        tools = config_dir / "tools"
        tools.mkdir(mode=0o700, parents=True)
        (tools / "devlegate_blackboard.ts").write_text(
            blackboard_tool(channel.path, channel.token), encoding="utf-8",
        )
        return cls(channel, config_dir)


_HOST_CONTROL_ENVIRONMENT = frozenset(
    {
        "NOTIFY_SOCKET", "WATCHDOG_PID", "WATCHDOG_USEC", "DEVLEGATE_HOST_MODE",
        "DEVLEGATE_REQUIRE_NOTIFY", "DEVLEGATE_STARTUP_FD",
        "DEVLEGATE_RESTART_AUTHORITY_FD", "DEVLEGATE_RESTART_AUTHORITY_KEY",
        "DEVLEGATE_RESTART_REQUEST", "DEVLEGATE_RESTART_INSTANCE",
        # Nested service restarts must resolve the worker's own checkpoint.
        "PEX", "SCIE", "SCIE_ARGV0", "__PEX_ENTRY_POINT__", "_PEX_CACHE_ACCESS_LOCK",
    }
)


def worker_environment(
    environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Copy the environment without service-owned process authority."""
    worker_env = dict(os.environ if environment is None else environment)
    for name in tuple(worker_env):
        if (
            name in _HOST_CONTROL_ENVIRONMENT
            or name.startswith(("PEX_", "SCIE_", "__PEX", "_PEX_"))
        ):
            worker_env.pop(name, None)
    return worker_env


@dataclasses.dataclass(frozen=True)
class PreparedLaunch:
    command: list[str]
    environment: dict[str, str]


@dataclasses.dataclass(frozen=True)
class OpenCodeAdapter:
    """The existing OPENCODE_* configuration, with no lifecycle ownership."""

    opencode_bin: str
    opencode_model: str
    opencode_agent: str

    @contextmanager
    def prepare(
        self, execution_path: Path, *, evidence: EvidenceSocket | None = None,
        revisions: RevisionChannel | None = None,
        blackboard: PreparedBlackboard | None = None,
        session_id: str | None = None,
    ) -> Iterator[PreparedLaunch]:
        command = [self.opencode_bin, "run", "--dir", str(execution_path),
                   "--format", "json", "--model", self.opencode_model]
        if self.opencode_agent:
            command.extend(("--agent", self.opencode_agent))
        if session_id is not None:
            if _identifier(session_id) is None:
                raise ValueError("invalid exact session identity")
            command.extend(("--session", session_id))
        config_dir = (blackboard.config_dir if blackboard is not None else
                      Path(tempfile.mkdtemp(prefix="devlegate-opencode-")))
        try:
            tools = config_dir / "tools"
            tools.mkdir(exist_ok=blackboard is not None)
            plugins = config_dir / "plugins"
            plugins.mkdir()
            (plugins / "diagnostics.js").write_bytes(
                files("devlegate").joinpath("diagnostics_plugin.mjs").read_bytes()
            )
            (tools / "devlegate_report.ts").write_text(
                resource("report.ts"), encoding="utf-8",
            )
            if evidence is not None:
                (tools / "devlegate_evidence_read.ts").write_text(
                    evidence_tool(
                        evidence.path, evidence.bundle.manifest()["manifest_id"],
                    ),
                    encoding="utf-8",
                )
            if revisions is not None:
                (tools / "revisions.ts").write_text(
                    revisions_tool(revisions.path, revisions.token), encoding="utf-8",
                )
                for operation in ("changes", "diff", "check"):
                    (tools / f"{operation}.ts").write_text(
                        comparison_tool(revisions.path, revisions.token, operation),
                        encoding="utf-8",
                    )
            config = {
                "$schema": "https://opencode.ai/config.json",
                "permission": {"external_directory": {
                    "*": "deny", f"{execution_path}/**": "allow",
                }},
            }
            if session_id is not None:
                config["compaction"] = {"prune": False}
            environment = worker_environment()
            if evidence is not None:
                # Hygiene under the trusted-worker model, not kernel confinement.
                environment = {
                    key: value for key, value in environment.items()
                    if not key.startswith(("GIT_", "SSH_", "DEVLEGATE_"))
                }
            environment["PWD"] = str(execution_path)
            environment["OPENCODE_CONFIG_DIR"] = str(config_dir)
            environment["OPENCODE_CONFIG_CONTENT"] = json.dumps(config, sort_keys=True)
            yield PreparedLaunch(command, environment)
        finally:
            # A prepared blackboard's config belongs to its outer resource owner.
            if blackboard is None:
                shutil.rmtree(config_dir, ignore_errors=True)
