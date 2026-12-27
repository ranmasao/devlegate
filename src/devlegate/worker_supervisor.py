# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Live worker process supervision and OpenCode execution."""

import codecs
import dataclasses
import io
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

from devlegate.blackboard_channel import BlackboardChannel, blackboard_tool
from devlegate.change_channel import RevisionChannel, comparison_tool, revisions_tool
from devlegate.evidence_channel import EvidenceSocket
from devlegate.evidence_worker import (
    EvidenceWorkspace,
    evidence_tool,
    validate_analysis_claim,
)
from devlegate.execution_containment import (
    ContainmentError,
    ContainmentProvider,
    ContainmentSpawnRejected,
    default_containment_provider,
)
from devlegate.execution_workspace import ExecutionWorkspace
from devlegate.operational_log import ExecutionLog, open_execution_log, service_log
from devlegate.worker_activity import WorkerActivity
from devlegate.worker_egress import (
    OpenCodeRunResult,
    WorkerEgressParser,
    WorkerRunResult,
)


class WorkerSupervisionError(Exception):
    """A process-supervision failure that is not a workflow decision."""


class WorkerAdmissionClosed(WorkerSupervisionError):
    """A worker launch was rejected because the supervisor is draining."""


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


@dataclasses.dataclass(frozen=True)
class WorkerProcessIdentity:
    execution_id: str
    pid: int
    pgid: int
    sid: int
    boot_id: str
    start_time: int
    containment_id: str | None = None

    def as_dict(self) -> dict[str, object]:
        return dataclasses.asdict(self)


def _linux_boot_id() -> str:
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def _linux_process_start_time(pid: int) -> int:
    stat = Path(f"/proc/{pid}/stat").read_text()
    closing = stat.rfind(")")
    if closing < 0:
        raise WorkerSupervisionError("worker process identity is malformed")
    fields = stat[closing + 2 :].split()
    try:
        return int(fields[19])
    except (IndexError, ValueError) as error:
        raise WorkerSupervisionError("worker process identity is malformed") from error


def _capture_worker_identity(
    process, execution_id: str, containment_id: str | None = None
) -> WorkerProcessIdentity:
    if os.name != "posix" or not sys.platform.startswith("linux"):
        raise WorkerSupervisionError("strong worker process identity is unavailable")
    if process.poll() is not None:
        raise WorkerSupervisionError("worker exited before identity capture")
    pid = process.pid
    pgid = os.getpgid(pid)
    sid = os.getsid(pid)
    if pid <= 0 or pgid <= 0 or sid <= 0 or pgid != pid or sid != pid:
        raise WorkerSupervisionError("worker process group/session identity is invalid")
    boot_id = _linux_boot_id()
    start_time = _linux_process_start_time(pid)
    if not boot_id or start_time < 0:
        raise WorkerSupervisionError("worker process identity is incomplete")
    return WorkerProcessIdentity(
        execution_id, pid, pgid, sid, boot_id, start_time, containment_id
    )


def _worker_group_exists(pgid: int) -> bool:
    """Diagnostic-only legacy probe; never establishes execution ownership."""
    try:
        os.killpg(pgid, 0)
    except OSError:
        return False
    return True


def observe_worker_identity(
    identity: WorkerProcessIdentity, *, exact_leader: bool = False,
) -> str:
    """Classify recorded worker ownership without mutating runtime state."""
    if os.name != "posix" or not sys.platform.startswith("linux"):
        return "indeterminate"
    try:
        boot = _linux_boot_id()
    except OSError:
        return "indeterminate"
    if not boot:
        return "indeterminate"
    if boot != identity.boot_id:
        return "absent"
    try:
        current_start = _linux_process_start_time(identity.pid)
    except WorkerSupervisionError:
        return "indeterminate"
    except OSError as error:
        if exact_leader:
            # This is additional leader evidence, never a replacement for
            # observing the exact containment and any remaining descendants.
            return "absent" if isinstance(error, FileNotFoundError) else "indeterminate"
        # Legacy identities have no kernel ownership boundary to inspect.
        # A surviving group keeps recovery conservative; an absent group is
        # enough to classify the recorded leader as gone.
        return "indeterminate" if _worker_group_exists(identity.pgid) else "absent"
    if current_start != identity.start_time:
        return "absent"
    try:
        if (
            os.getpgid(identity.pid) != identity.pgid
            or os.getsid(identity.pid) != identity.sid
        ):
            return "indeterminate"
    except OSError:
        return "indeterminate"
    return "matching-live"


@contextmanager
def _preserve_terminal():
    terminal_fd = None
    terminal_state = None
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            fd = stream.fileno()
            if not os.isatty(fd):
                continue
            terminal_state = termios.tcgetattr(fd)
            terminal_fd = fd
            break
        except (OSError, ValueError):
            continue
    try:
        yield
    finally:
        if terminal_fd is not None and terminal_state is not None:
            try:
                termios.tcsetattr(terminal_fd, termios.TCSANOW, terminal_state)
            except OSError as error:
                _log(f"could not restore terminal state: {error}")


def _log(message: str) -> None:
    service_log(message)


def _render_worker_text(text: str) -> str:
    """Make worker-controlled text inert before it reaches an operator TTY."""
    rendered: list[str] = []
    for character in text:
        codepoint = ord(character)
        if character in "\n\t":
            rendered.append(character)
        elif 0x20 <= codepoint <= 0x7E or character.isprintable():
            rendered.append(character)
        elif codepoint <= 0x7F:
            rendered.append(f"\\x{codepoint:02x}")
        elif codepoint <= 0x9F:
            rendered.append(f"\\u{codepoint:04x}")
        else:
            rendered.append(f"\\u{codepoint:04x}")
    return "".join(rendered)


_OPENCODE_JSON_TYPES = {
    "error",
    "reasoning",
    "step_finish",
    "step_start",
    "text",
    "tool_use",
}


def _write_worker_text(text: str, stream) -> None:
    rendered = _render_worker_text(text)
    _write_rendered_worker_text(rendered, stream)


def _write_rendered_worker_text(rendered: str, stream) -> None:
    if not rendered:
        return
    stream.write(rendered)
    stream.flush()


def _extract_error_message(error: object) -> str | None:
    if isinstance(error, str):
        return error
    if not isinstance(error, dict):
        return None
    message = error.get("message")
    if isinstance(message, str):
        return message
    data = error.get("data")
    if isinstance(data, dict):
        message = data.get("message")
        if isinstance(message, str):
            return message
    name = error.get("name")
    return name if isinstance(name, str) else None


def _write_worker_line(text: str, stream) -> None:
    _write_worker_text(text + ("" if text.endswith("\n") else "\n"), stream)


WORKER_TERMINATION_TIMEOUT = 1.0
WORKER_WAIT_INTERVAL = 0.05


def _pipe_fd(stream) -> int | None:
    try:
        return stream.fileno()
    except (AttributeError, io.UnsupportedOperation):
        return None  # In-memory streams in process doubles.


def _await_pipe(poller, cancelled: threading.Event) -> None:
    while not cancelled.is_set():
        if poller.poll(int(WORKER_WAIT_INTERVAL * 1000)):
            return  # HUP/ERR also wake the I/O operation to report EOF/error.
    raise OSError("worker pipe drain cancelled")


class _CancellablePipeReader(io.RawIOBase):
    """Keep buffered framing, without giving a pipe owner an unbounded read."""

    def __init__(self, fd: int, cancelled: threading.Event, read) -> None:
        self.fd = fd
        self.cancelled = cancelled
        self.read_chunk = read
        self.poller = select.poll()
        self.poller.register(fd, select.POLLIN)

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        _await_pipe(self.poller, self.cancelled)
        # This thread is the only reader; readiness cannot be consumed elsewhere.
        return self.read_chunk(self.fd, buffer)


def _wait_process(process, timeout: float | None = None):
    """Wait for Popen-like objects without extending the process contract."""
    if timeout is None:
        return process.wait()
    try:
        return process.wait(timeout=timeout)
    except TypeError:
        # Preserve the requested bound for minimal test doubles that do not
        # accept Popen's timeout keyword.
        deadline = time.monotonic() + timeout
        while True:
            returncode = getattr(process, "returncode", None)
            if returncode is not None:
                return returncode
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(process, timeout)
            time.sleep(min(WORKER_WAIT_INTERVAL, deadline - time.monotonic()))


_HOST_CONTROL_ENVIRONMENT = frozenset(
    {
        "NOTIFY_SOCKET",
        "WATCHDOG_PID",
        "WATCHDOG_USEC",
        "DEVLEGATE_HOST_MODE",
        "DEVLEGATE_REQUIRE_NOTIFY",
        "DEVLEGATE_STARTUP_FD",
        "DEVLEGATE_RESTART_AUTHORITY_FD",
        "DEVLEGATE_RESTART_AUTHORITY_KEY",
        "DEVLEGATE_RESTART_REQUEST",
        "DEVLEGATE_RESTART_INSTANCE",
        # Do not let a worker inherit the outer standalone launch identity.
        # Nested service restarts must resolve the worker's own checkpoint.
        "PEX",
        "SCIE",
        "SCIE_ARGV0",
        "__PEX_ENTRY_POINT__",
        "_PEX_CACHE_ACCESS_LOCK",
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
            or name.startswith(("PEX_", "SCIE_"))
            or name.startswith("__PEX")
            or name.startswith("_PEX_")
        ):
            worker_env.pop(name, None)
    return worker_env


MAX_STDOUT_EVENT_BYTES = 1024 * 1024  # raw JSONL framing limit


StallPoll = Callable[[WorkerProcessIdentity, list[int], Callable[[], bool]], bool]


def _run_opencode(
    command: list[str],
    prompt: str,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    event_handler: Callable[[object], None] | None = None,
    stop_request: object | None = None,
    execution_id: str | None = None,
    worker_identity_handler: Callable[[WorkerProcessIdentity], None] | None = None,
    interruption_handler: Callable[[str], None] | None = None,
    execution_log: ExecutionLog | None = None,
    show_worker_output: bool = True,
    worker_started_handler: Callable[[], None] | None = None,
    prompt_delivered_handler: Callable[[], None] | None = None,
    containment=None,
    owner_poll: Callable[[], None] | None = None,
    output_abandoned_handler: Callable[[tuple[threading.Thread, ...]], None]
    | None = None,
    stall_poll: StallPoll | None = None,
    activity: WorkerActivity | None = None,
) -> OpenCodeRunResult:
    """Run OpenCode headlessly and render its worker output as inert text."""
    try:
        if containment is not None:
            process = containment.spawn(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=env,
                start_new_session=True,
            )
        else:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=env,
                start_new_session=True,
            )
    except (OSError, ContainmentError) as error:
        retired = False
        detail = f"execution containment failed: {error}"
        if containment is not None and isinstance(error, ContainmentSpawnRejected):
            try:
                # Missing PID/return acknowledgement is not proof of no launch.
                # Only a trusted, definitively rejected spawn plus independent
                # retirement of this exact boundary permits a launch retry.
                if containment.wait_empty(WORKER_TERMINATION_TIMEOUT) is not True:
                    raise ContainmentError(
                        "rejected spawn boundary is not proved empty",
                    )
                containment.destroy()
                retired = True
            except (ContainmentError, OSError) as retirement_error:
                detail += f"; retirement is unproven: {retirement_error}"
        return OpenCodeRunResult(
            -1, detail, None, retired, False
        )
    if activity is not None:
        activity.start()
    if worker_started_handler is not None:
        worker_started_handler()
    output_lock = threading.Lock()
    transport_error: str | None = None
    prompt_error: str | None = None
    log_error: str | None = None
    read_errors: list[str] = []
    cancel_io = threading.Event()

    def write(text: str, stream: str) -> None:
        nonlocal log_error
        with output_lock:
            if cancel_io.is_set():
                return
            rendered = _render_worker_text(text)
            if not rendered:
                return
            if execution_log is not None:
                try:
                    execution_log.write(rendered)
                except Exception as error:
                    log_error = f"execution log write failed: {error}"
                    if process.poll() is None:
                        try:
                            process.terminate()
                        except OSError:
                            pass
                    return
            if show_worker_output:
                _write_rendered_worker_text(
                    rendered, sys.stdout if stream == "stdout" else sys.stderr,
                )

    def write_stdout(text: str) -> None:
        write(text, "stdout")

    def consume_stdout(stream) -> None:
        nonlocal transport_error
        while not cancel_io.is_set() and (
            raw_line := stream.readline(MAX_STDOUT_EVENT_BYTES + 1)
        ):
            if len(raw_line) > MAX_STDOUT_EVENT_BYTES:
                transport_error = "stdout event exceeds maximum size"
                _log(f"OpenCode protocol error: {transport_error}")
                if not raw_line.endswith(b"\n"):
                    while not cancel_io.is_set() and (
                        discarded := stream.readline(MAX_STDOUT_EVENT_BYTES + 1)
                    ):
                        if discarded.endswith(b"\n"):
                            break
                continue
            try:
                event = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                transport_error = "invalid JSON event on stdout"
                _log(f"OpenCode protocol error: {transport_error}")
                continue
            if event_handler is not None:
                event_handler(event)
            if (
                not isinstance(event, dict)
                or event.get("type") not in _OPENCODE_JSON_TYPES
            ):
                transport_error = "unsupported event on stdout"
                _log(f"OpenCode protocol error: {transport_error}")
                continue
            event_type = event["type"]
            if event_type == "text" or event_type == "reasoning":
                part = event.get("part")
                if not isinstance(part, dict) or not isinstance(part.get("text"), str):
                    transport_error = "text event has no text part"
                    _log(f"OpenCode protocol error: {transport_error}")
                    continue
                write_stdout(part["text"] + "\n")
            elif event_type == "tool_use":
                part = event.get("part")
                if (
                    not isinstance(part, dict)
                    or not isinstance(part.get("tool"), str)
                    or not isinstance(part.get("state"), dict)
                    or part["state"].get("status")
                    not in {"pending", "running", "completed", "error"}
                ):
                    transport_error = "invalid tool event on stdout"
                    _log(f"OpenCode protocol error: {transport_error}")
                    continue
                tool = part["tool"]
                write_stdout(f"OpenCode tool: {tool}\n")
                if tool == "devlegate_blackboard":
                    continue  # Keep note pages out of logs.
                state = part["state"]
                if state.get("status") == "completed":
                    output = state.get("output")
                    if isinstance(output, str):
                        write_stdout(output)
                elif state.get("status") == "error":
                    error = _extract_error_message(state.get("error"))
                    if error:
                        write_stdout(f"OpenCode tool failed: {error}")
            elif event_type == "error":
                error = _extract_error_message(event.get("error"))
                if error:
                    write_stdout(f"OpenCode error: {error}\n")

    def consume_stderr(stream) -> None:
        read = getattr(stream, "read1", stream.read)
        decode = codecs.getincrementaldecoder("utf-8")(errors="replace").decode
        while not cancel_io.is_set() and (raw_chunk := read(4096)):
            write(decode(raw_chunk), "stderr")
        write(decode(b"", final=True), "stderr")

    def read_output(name, pipe, consume) -> None:
        try:
            with pipe:
                fd = _pipe_fd(pipe)
                if fd is None:
                    consume(pipe)
                else:
                    def read(fd, buffer):
                        if activity is None:
                            return os.readv(fd, [buffer])
                        return activity.read(lambda: os.readv(fd, [buffer]))

                    raw = _CancellablePipeReader(fd, cancel_io, read)
                    with io.BufferedReader(raw) as stream:
                        consume(stream)
        except Exception as error:
            read_errors.append(f"worker {name} drain failed: {error}")

    readers = tuple(
        threading.Thread(target=read_output, args=(name, pipe, consume), daemon=True)
        for name, pipe, consume in (
            ("stdout", process.stdout, consume_stdout),
            ("stderr", process.stderr, consume_stderr),
        )
    )
    for reader in readers:
        reader.start()
    stdin = getattr(process, "stdin", None)

    def deliver_prompt() -> None:
        nonlocal prompt_error
        if stdin is None:
            return
        try:
            with stdin:
                remaining = memoryview(prompt.encode("utf-8"))
                fd = _pipe_fd(stdin)
                if fd is not None:
                    os.set_blocking(fd, False)
                    poller = select.poll()
                    poller.register(fd, select.POLLOUT)
                while remaining:
                    if fd is None:
                        written = stdin.write(remaining)
                    else:
                        _await_pipe(poller, cancel_io)
                        try:
                            written = os.write(fd, remaining)
                        except BlockingIOError:
                            continue
                    if not written:
                        raise OSError("worker stdin accepted no prompt bytes")
                    remaining = remaining[written:]
                stdin.flush()
            if prompt_delivered_handler is not None and not cancel_io.is_set():
                prompt_delivered_handler()
        except Exception as error:
            prompt_error = f"worker prompt delivery failed: {error}"

    prompt_thread = threading.Thread(target=deliver_prompt, daemon=True)
    prompt_thread.start()
    interruption_kind: str | None = None
    interruption_error: str | None = None
    retirement_error: str | None = None
    leader_exited = True
    worker_process_group = getattr(process, "pid", None)
    if worker_process_group is not None:
        try:
            worker_process_group = os.getpgid(process.pid)
        except (OSError, ProcessLookupError):
            worker_process_group = None

    def interrupt(kind: str) -> None:
        nonlocal interruption_error, interruption_kind
        if interruption_kind is not None:
            return
        if process.poll() is not None or worker_process_group is None:
            return
        if containment is not None:
            containment.request_graceful(process.pid)
        try:
            os.killpg(
                worker_process_group,
                signal.SIGINT if kind == "operator_abort" else signal.SIGTERM,
            )
        except (OSError, ProcessLookupError):
            return
        interruption_kind = kind
        if interruption_handler is not None:
            try:
                interruption_handler(kind)
            except Exception as error:
                interruption_error = f"interruption persistence failed: {error}"

    def finish_interrupted() -> int:
        nonlocal leader_exited, retirement_error
        try:
            returncode = _wait_process(process, WORKER_TERMINATION_TIMEOUT)
        except subprocess.TimeoutExpired:
            if containment is not None:
                try:
                    containment.force_terminate()
                except (ContainmentError, OSError) as error:
                    retirement_error = f"early containment termination failed: {error}"
            elif worker_process_group is not None:
                try:
                    os.killpg(worker_process_group, signal.SIGKILL)
                except OSError:
                    pass
            try:
                returncode = _wait_process(process, WORKER_TERMINATION_TIMEOUT)
            except subprocess.TimeoutExpired:
                leader_exited = False
                retirement_error = retirement_error or "worker leader did not exit"
                return -1
        return returncode

    identity_error: str | None = None
    identity = None
    if worker_identity_handler is not None and execution_id is not None:
        if process.poll() is None:
            try:
                identity = _capture_worker_identity(
                    process, execution_id, getattr(containment, "identity", None),
                )
                worker_identity_handler(identity)
                acknowledge_identity = getattr(
                    containment, "acknowledge_identity", None
                )
                if acknowledge_identity is not None:
                    acknowledge_identity()
            except Exception as error:
                if process.poll() is None:
                    identity_error = f"worker identity persistence failed: {error}"
                    try:
                        if worker_process_group is not None:
                            os.killpg(worker_process_group, signal.SIGTERM)
                    except (OSError, ProcessLookupError):
                        pass

    def eligible_for_stall() -> bool:
        descendants = getattr(containment, "has_owned_descendants", None)
        return (
            identity is not None
            and identity.containment_id is not None
            and not read_errors
            and getattr(containment, "recursive_kill", True)
            and getattr(stop_request, "kind", None) is None
            and descendants is not None
            and descendants(identity.pid) is False
            and observe_worker_identity(identity, exact_leader=True) == "matching-live"
            and process.poll() is None
        )

    if identity_error is not None:
        returncode = finish_interrupted()
    elif stop_request is None and owner_poll is None and stall_poll is None:
        try:
            returncode = _wait_process(process)
        except KeyboardInterrupt:
            interrupt("operator_abort")
            returncode = finish_interrupted()
    else:
        while True:
            try:
                if owner_poll is not None:
                    owner_poll()
                returncode = _wait_process(process, WORKER_WAIT_INTERVAL)
                break
            except subprocess.TimeoutExpired:
                kind = getattr(stop_request, "kind", None)
                if kind in {"operator_abort", "ticket_reset"}:
                    interrupt(kind)
                    returncode = finish_interrupted()
                    break
            except KeyboardInterrupt:
                if owner_poll is None:
                    raise
                interrupt("operator_abort")
                returncode = finish_interrupted()
                break
            except Exception as error:
                if owner_poll is None:
                    raise
                transport_error = f"owner evidence channel failed: {error}"
                interrupt("operator_abort")
                returncode = finish_interrupted()
                break
            # A failed write-ahead classification must not enter the ordinary
            # interruption handler or cause a fallback signal.
            try:
                stamp = getattr(containment, "directory_identity", None)
                stalled = (
                    stall_poll is not None and identity is not None
                    and stamp is not None
                    and stall_poll(identity, stamp, eligible_for_stall)
                )
            except Exception as error:
                # Do not fall back to ResetStop's synthetic interruption on an
                # uncertain state write. Leave the boundary intact for recovery.
                observed = process.poll()
                leader_exited = observed is not None
                returncode = observed if leader_exited else -1
                retirement_error = f"worker stall classification blocked: {error}"
                break
            if stalled:
                interruption_kind = "worker_stalled"
                _log(
                    "worker stalled after extended output silence: "
                    f"execution={execution_id}"
                )
                try:
                    containment.force_terminate()
                    returncode = _wait_process(process, WORKER_TERMINATION_TIMEOUT)
                except subprocess.TimeoutExpired:
                    returncode = -1
                    leader_exited = False
                    retirement_error = "stalled worker did not exit after termination"
                except (ContainmentError, OSError) as error:
                    observed = process.poll()
                    leader_exited = observed is not None
                    returncode = observed if leader_exited else -1
                    retirement_error = f"stalled worker termination failed: {error}"
                break

    if activity is not None:
        activity.close()
    deadline = time.monotonic() + WORKER_TERMINATION_TIMEOUT

    def remaining_time() -> float:
        return max(0, deadline - time.monotonic())

    # Readers and prompt delivery run during the same grace interval as the
    # boundary wait. Neither EOF nor leader exit proves descendant retirement.
    group_retired = False
    if leader_exited and retirement_error is None:
        if containment is None:
            group_retired = worker_identity_handler is None
            if not group_retired:
                retirement_error = "execution containment proof is unavailable"
        else:
            try:
                empty = containment.wait_empty(remaining_time())
                if empty is False:
                    try:
                        containment.force_terminate()
                    except (ContainmentError, OSError) as error:
                        raise ContainmentError(
                            f"forced termination failed: {error}"
                        ) from error
                    deadline = time.monotonic() + WORKER_TERMINATION_TIMEOUT
                    empty = containment.wait_empty(remaining_time())
                    if empty is False:
                        raise ContainmentError(
                            "still populated after bounded forced termination"
                        )
                if empty is not True:
                    raise ContainmentError("containment observation is indeterminate")
                containment.destroy()
                group_retired = True
            except (ContainmentError, OSError) as error:
                retirement_error = str(error)

    for thread in (*readers, prompt_thread):
        thread.join(remaining_time())
    output_pending = any(reader.is_alive() for reader in readers)
    prompt_pending = prompt_thread.is_alive()
    cancel_io.set()
    if output_pending and output_abandoned_handler is not None:
        output_abandoned_handler(readers)
    drain_error = (
        "worker stdout/stderr did not drain before deadline" if output_pending else
        next(iter(read_errors), None)
    )
    if prompt_pending:
        prompt_error = "worker prompt delivery did not finish before deadline"
    if not group_retired or drain_error or prompt_pending:
        reasons = [reason for reason in (
            f"execution containment retirement blocked: {retirement_error}"
            if not group_retired else None,
            drain_error,
            prompt_error if prompt_pending else None,
        ) if reason]
        detail = _render_worker_text("; ".join(reasons)[:512]).replace("\n", " ")
        boundary = getattr(containment, "identity", None)
        _log(
            f"worker {'leader exited' if leader_exited else 'leader exit unproven'}: "
            f"execution={execution_id} returncode={returncode} "
            f"containment={boundary}; {detail}"
        )
    transport_error = transport_error or drain_error
    if identity_error is not None:
        transport_error = identity_error
    elif log_error is not None:
        transport_error = log_error
    elif interruption_error is not None:
        transport_error = interruption_error
    elif prompt_error is not None and interruption_kind is None:
        transport_error = transport_error or prompt_error
    stamp = getattr(containment, "directory_identity", None)
    if not group_retired and (not leader_exited or stamp is None):
        reason = f"execution containment retirement blocked: {retirement_error}"
        transport_error = f"{reason}; {transport_error}" if transport_error else reason
    return OpenCodeRunResult(
        returncode, transport_error, interruption_kind, group_retired, True,
        leader_exited, tuple(stamp) if stamp is not None else None,
    )


class WorkerSupervisor:
    """Own live worker processes while the engine owns durable execution."""

    def __init__(
        self,
        opencode_bin: str,
        model: str,
        agent: str,
        *,
        state_dir: Path | None = None,
        state_key: str | None = None,
        show_worker_output: bool = True,
        containment_provider: ContainmentProvider | None = None,
    ) -> None:
        self.opencode_bin = opencode_bin
        self.opencode_model = model
        self.opencode_agent = agent
        self.state_dir = state_dir
        self.state_key = state_key
        self.show_worker_output = show_worker_output
        self.containment_provider = (
            containment_provider or default_containment_provider()
        )
        self._active: dict[str, object] = {}
        self._lock = threading.Lock()
        self._draining = False

    def begin_drain(self) -> bool:
        """Close admission once and return whether this call changed it."""
        with self._lock:
            if self._draining:
                return False
            self._draining = True
            return True

    @property
    def draining(self) -> bool:
        with self._lock:
            return self._draining

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    def owns(self, execution_id: str) -> bool:
        with self._lock:
            return execution_id in self._active

    def launch_evidence(self, launch_id: str):
        capture = getattr(self.containment_provider, "launch_evidence", None)
        return capture(launch_id) if capture is not None else None

    def observe_bound_containment(self, launch: dict, stamp: list[int]) -> str:
        observe = getattr(self.containment_provider, "observe_bound", None)
        return observe(launch, stamp) if observe is not None else "indeterminate"

    def recover_analysis(self, execution_id: str, evidence, identity, *, terminate):
        """Bounded recovery; no process launch and no guessed semantic result."""
        recover = getattr(self.containment_provider, "recover_launch", None)
        if not isinstance(evidence, dict) or recover is None:
            raise ContainmentError(
                "analysis launch containment evidence is unavailable"
            )
        pid = None
        if identity is not None:
            if identity.execution_id != execution_id or (
                identity.containment_id != evidence.get("containment")
            ):
                raise ContainmentError("analysis recovery process binding differs")
            observation = observe_worker_identity(identity)
            if observation == "matching-live":
                pid = identity.pid
            elif observation != "absent":
                raise ContainmentError(
                    "analysis recovery process identity is ambiguous"
                )
        return recover(execution_id, evidence, pid=pid, terminate=terminate)

    def observe(self, identity: WorkerProcessIdentity) -> str:
        if identity.containment_id:
            return self.containment_provider.observe(identity.containment_id)
        return observe_worker_identity(identity)

    def retire(
        self, identity: WorkerProcessIdentity, *, launch_id: str, evidence=None,
    ) -> None:
        """Retire only an exactly identified managed containment after restart."""
        if not identity.containment_id:
            raise WorkerSupervisionError("worker retirement cannot be proved")
        if evidence is None:
            raise WorkerSupervisionError("worker launch-root evidence is unavailable")
        if evidence["containment"] != identity.containment_id:
            raise WorkerSupervisionError("worker containment identity changed")
        recover = getattr(self.containment_provider, "recover_launch", None)
        if recover is None:
            raise WorkerSupervisionError(
                "worker retirement cannot be proved: recovery provider unavailable"
            )
        leader = observe_worker_identity(identity, exact_leader=True)
        if leader not in {"matching-live", "absent"}:
            raise WorkerSupervisionError("worker process identity is indeterminate")
        # A reused PID is absence of the captured leader, not permission to
        # signal its replacement. With no matching leader the provider may only
        # observe the exact launch boundary; a populated boundary must HOLD.
        if recover(
            launch_id, evidence,
            pid=identity.pid if leader == "matching-live" else None,
            terminate=leader == "matching-live",
        ) != "absent":
            raise WorkerSupervisionError("worker containment remains populated")
        # An empty/missing boundary does not prove that the captured leader
        # retired: it may have escaped or the boundary may contradict /proc.
        # Never turn that contradiction into cleanup permission.
        deadline = time.monotonic() + WORKER_TERMINATION_TIMEOUT
        while observe_worker_identity(identity, exact_leader=True) != "absent":
            if time.monotonic() >= deadline:
                raise WorkerSupervisionError(
                    "worker leader retirement is unproven despite absent containment"
                )
            time.sleep(0.01)

    def run(
        self,
        workspace: ExecutionWorkspace | EvidenceWorkspace,
        prompt: str,
        *,
        execution_id: str,
        launch_id: str | None = None,
        stop_request: object | None = None,
        identity_handler: Callable[[WorkerProcessIdentity], None] | None = None,
        interruption_handler: Callable[[str], None] | None = None,
        prompt_delivered_handler: Callable[[], None] | None = None,
        evidence: EvidenceSocket | None = None,
        owner_poll: Callable[[], None] | None = None,
        revisions: RevisionChannel | None = None,
        blackboard: PreparedBlackboard | None = None,
        activity: WorkerActivity | None = None,
        stall_poll: StallPoll | None = None,
    ) -> WorkerRunResult:
        """Run one validated worker and return typed process/egress results.

        Implementation attempts supply their immutable launch key. One-shot
        analysis workers allocate using their own analysis execution identity.
        Neither allocation key replaces execution attribution in logs or identity.
        """
        if isinstance(workspace, EvidenceWorkspace):
            workspace.validate()
            if (
                evidence is None
                or evidence.bundle.manifest()["manifest_id"] != workspace.manifest_id
                or evidence.path.parent != workspace.path
            ):
                raise WorkerSupervisionError("evidence worker channel binding differs")
        elif not isinstance(workspace, ExecutionWorkspace) or evidence is not None:
            raise TypeError("worker workspace/channel type differs")
        if revisions is not None and not isinstance(workspace, ExecutionWorkspace):
            raise TypeError("revision channel requires an execution workspace")
        if blackboard is not None and not isinstance(workspace, ExecutionWorkspace):
            raise TypeError("blackboard channel requires an execution workspace")
        if not isinstance(prompt, str):
            raise TypeError("worker prompt must be text")
        execution_path = workspace.path.resolve()
        command = [
            self.opencode_bin,
            "run",
            "--dir",
            str(execution_path),
            "--format",
            "json",
            "--model",
            self.opencode_model,
        ]
        if self.opencode_agent:
            command.extend(("--agent", self.opencode_agent))
        parser = WorkerEgressParser()
        config_dir = (blackboard.config_dir if blackboard is not None else
                      Path(tempfile.mkdtemp(prefix="devlegate-opencode-")))
        try:
            return self._run_with_config(
                workspace, prompt, execution_id=execution_id, launch_id=launch_id,
                stop_request=stop_request, identity_handler=identity_handler,
                interruption_handler=interruption_handler,
                prompt_delivered_handler=prompt_delivered_handler,
                evidence=evidence, owner_poll=owner_poll, revisions=revisions,
                blackboard=blackboard, activity=activity, stall_poll=stall_poll,
                execution_path=execution_path, command=command, parser=parser,
                config_dir=config_dir,
            )
        finally:
            # A prepared blackboard's config belongs to its outer resource owner.
            if blackboard is None:
                shutil.rmtree(config_dir, ignore_errors=True)

    def _run_with_config(
        self,
        workspace: ExecutionWorkspace | EvidenceWorkspace,
        prompt: str,
        *,
        execution_id: str,
        launch_id: str | None,
        stop_request: object | None,
        identity_handler: Callable[[WorkerProcessIdentity], None] | None,
        interruption_handler: Callable[[str], None] | None,
        prompt_delivered_handler: Callable[[], None] | None,
        evidence: EvidenceSocket | None,
        owner_poll: Callable[[], None] | None,
        revisions: RevisionChannel | None,
        blackboard: PreparedBlackboard | None,
        activity: WorkerActivity | None,
        stall_poll: StallPoll | None,
        execution_path: Path,
        command: list[str],
        parser: WorkerEgressParser,
        config_dir: Path,
    ) -> WorkerRunResult:
        """Set up and supervise a launch within the caller's config ownership."""
        tool_dir = config_dir / "tools"
        tool_dir.mkdir(exist_ok=blackboard is not None)
        plugin_dir = config_dir / "plugins"
        plugin_dir.mkdir()
        (plugin_dir / "diagnostics.js").write_bytes(
            files("devlegate").joinpath("diagnostics_plugin.mjs").read_bytes()
        )
        (tool_dir / "devlegate_report.ts").write_text(
            """import { tool } from "@opencode-ai/plugin"

export default tool({
  description: "Report the worker's semantic claim to Devlegate. " +
    "summary must be a concise human-readable description of implemented " +
    "changes, normally one to three short sentences; do not include test " +
    "counts, validation status, remaining work, questions, execution IDs, " +
    "or provenance. Put concrete unfinished work in remaining and required " +
    "external questions or decisions in questions. Call exactly once; before " +
    "submitting, ensure the structured claim is complete enough for independent " +
    "review. report carries required substantive deliverables not otherwise " +
    "published through the authorized protocol: research findings, reproducible " +
    "evidence, commands and actual validation results, limitations and unknowns. " +
    "A conversational final response, unpublished transcript or promised later " +
    "report is not a substitute. A simple claim needing no additional detail may " +
    "omit report; do not repeat product files, invent evidence or disclose secrets.",
  args: {
    outcome: tool.schema.enum(["completed", "incomplete", "blocked"]),
    summary: tool.schema.string(),
    remaining: tool.schema.array(tool.schema.string()),
    questions: tool.schema.array(tool.schema.string()),
    report: tool.schema.string().nullable().optional().describe(
      "Required durable deliverable and evidence for independent review."
    ),
  },
  async execute(args) {
    // Advisory feedback only: the Python event parser remains authoritative.
    const fields = ["outcome", "summary", "remaining", "questions", "report"]
    let error
    if (args === null || typeof args !== "object" || Array.isArray(args) ||
        Object.keys(args).some(key => !fields.includes(key)) ||
        fields.slice(0, 4).some(key => !Object.hasOwn(args, key))) {
      error = "arguments must have exact fields: outcome, summary, remaining, " +
        "questions, and optional report"
    } else if (!["completed", "incomplete", "blocked"].includes(args.outcome)) {
      error = "outcome must be completed, incomplete, or blocked"
    } else if (typeof args.summary !== "string") {
      error = "summary must be a string"
    } else {
      for (const field of ["remaining", "questions"]) {
        if (!Array.isArray(args[field]) ||
            !args[field].every(item => typeof item === "string")) {
          error = field + " must be list[string] (a JSON array of strings; use [] " +
            "when empty, not a string or null)"
          break
        }
      }
      if (!error && args.report !== undefined && args.report !== null &&
          typeof args.report !== "string") {
        error = "report must be a string or null, or omitted"
      }
    }
    if (error) {
      return "devlegate_report local validation failed: " + error +
        ". This response does not establish authoritative Devlegate acceptance " +
        "or permission to resubmit."
    }
    return "devlegate_report submitted; local argument validation passed. " +
      "Authoritative Devlegate acceptance is determined from the worker event " +
      "stream after the worker finishes, not by this tool response."
  },
})
"""
        )
        if evidence is not None:
            assert isinstance(workspace, EvidenceWorkspace)
            (tool_dir / "devlegate_evidence_read.ts").write_text(
                evidence_tool(evidence.path, workspace.manifest_id)
            )
        if revisions is not None:
            (tool_dir / "revisions.ts").write_text(
                revisions_tool(revisions.path, revisions.token)
            )
            for operation in ("changes", "diff", "check"):
                (tool_dir / f"{operation}.ts").write_text(
                    comparison_tool(revisions.path, revisions.token, operation)
                )
        config = {
            "$schema": "https://opencode.ai/config.json",
            "permission": {
                "external_directory": {
                    "*": "deny",
                    f"{execution_path}/**": "allow",
                }
            },
        }
        environment = worker_environment()
        if evidence is not None:
            # Do not hand owner Git/IPC configuration to the analysis worker.
            # This is environment hygiene under the trusted-worker model, not
            # a claim that shell access as the same UID is kernel-confined.
            environment = {
                key: value for key, value in environment.items()
                if not key.startswith(("GIT_", "SSH_", "DEVLEGATE_"))
            }
        environment["PWD"] = str(execution_path)
        environment["OPENCODE_CONFIG_DIR"] = str(config_dir)
        environment["OPENCODE_CONFIG_CONTENT"] = json.dumps(config, sort_keys=True)
        with self._lock:
            if self._draining:
                raise WorkerAdmissionClosed("worker admission is closed")
            if execution_id in self._active:
                raise WorkerSupervisionError("execution already owns a worker launch")
            self._active[execution_id] = object()
        execution_log = None
        worker_started = False
        output_abandoned = False

        def mark_worker_started() -> None:
            nonlocal worker_started
            worker_started = True

        def abandon_output(readers: tuple[threading.Thread, ...]) -> None:
            nonlocal output_abandoned
            output_abandoned = True
            log = execution_log
            if log is not None:
                # A reader could be inside a sink write, not a pipe read. Let
                # the sink close off the owner thread in that exceptional case.
                def close_after_readers() -> None:
                    for reader in readers:
                        reader.join()
                    try:
                        log.close()
                    except OSError:
                        pass

                threading.Thread(target=close_after_readers, daemon=True).start()

        def poll_requests() -> None:
            if evidence is not None:
                evidence.poll()
                return
            if owner_poll is not None:
                owner_poll()
            if revisions is not None:
                revisions.poll()
            if blackboard is not None:
                blackboard.channel.poll()

        try:
            if self.state_dir is not None and self.state_key is not None:
                execution_log = open_execution_log(
                    self.state_dir, self.state_key, execution_id
                )
                service_log(
                    "execution starting: "
                    f"ticket={workspace.ticket_id} execution={execution_id} "
                    f"log={execution_log.path}"
                )
            containment = self.containment_provider.create(launch_id or execution_id)
            opencode_result = _run_opencode(
                command,
                prompt,
                cwd=execution_path,
                env=environment,
                event_handler=parser.consume,
                stop_request=stop_request,
                execution_id=execution_id,
                worker_identity_handler=identity_handler,
                interruption_handler=interruption_handler,
                execution_log=execution_log,
                show_worker_output=self.show_worker_output,
                worker_started_handler=mark_worker_started,
                prompt_delivered_handler=prompt_delivered_handler,
                containment=containment,
                output_abandoned_handler=abandon_output,
                owner_poll=(poll_requests if any(
                    item is not None
                    for item in (owner_poll, evidence, revisions, blackboard)
                ) else None),
                activity=activity,
                stall_poll=stall_poll,
            )
            claim, egress_error = (
                (None, "worker output incomplete")
                if output_abandoned else parser.finish()
            )
            if evidence is not None and claim is not None:
                try:
                    validate_analysis_claim(claim, evidence.bundle)
                except ValueError as error:
                    claim, egress_error = None, str(error)
            result = WorkerRunResult(
                opencode_result.process_returncode,
                opencode_result.transport_error,
                claim,
                egress_error,
                opencode_result.interruption_kind,
                opencode_result.worker_group_retired,
                opencode_result.process_started,
                opencode_result.return_observed,
                opencode_result.boundary_stamp,
            )
            if execution_log and worker_started and result.worker_group_retired:
                service_log(
                    "execution finished: "
                    f"ticket={workspace.ticket_id} execution={execution_id} "
                    f"log={execution_log.path}"
                )
            return result
        except (ContainmentError, OSError) as error:
            if worker_started:
                detail = _render_worker_text(str(error)[:512]).replace("\n", " ")
                service_log(
                    f"execution supervision failed: execution={execution_id}; {detail}"
                )
            return WorkerRunResult(
                -1, str(error), None, None,
                # create() can fail on a populated or foreign allocation. A
                # local callback not having run does not establish retirement.
                worker_group_retired=False,
                process_started=worker_started,
            )
        finally:
            if execution_log is not None and not output_abandoned:
                try:
                    execution_log.close()
                except OSError:
                    pass
            with self._lock:
                self._active.pop(execution_id, None)
