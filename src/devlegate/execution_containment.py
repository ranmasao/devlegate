# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Kernel-enforced ownership boundaries for Linux executions.

This module deliberately knows only cgroup v2 core semantics.  Host
supervisors provision the delegated root; they are not part of this API.
"""

from __future__ import annotations

import errno
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class ContainmentError(RuntimeError):
    """The host cannot provide a usable execution containment boundary."""


class ContainmentSpawnRejected(ContainmentError):
    """The trusted launcher failed without leaving a child process.

    This is narrower than a spawn method raising: providers that lose a child
    acknowledgement must raise an ordinary ContainmentError instead. Boundary
    emptiness still needs an independent observation before a retry is safe.
    """


class ContainmentBoundary(Protocol):
    """Lifecycle contract shared by production and test boundaries."""

    def spawn(self, command: Sequence[str], **kwargs): ...

    def request_graceful(self, pid: int | None) -> None: ...

    def force_terminate(self) -> None: ...

    def wait_empty(self, timeout: float) -> bool:
        """Prove empty or report still populated at timeout; raise if uncertain."""

    def destroy(self) -> None: ...


class ContainmentProvider(Protocol):
    """Provider seam for mandatory execution containment."""

    def create(self, execution_id: str) -> ContainmentBoundary:
        """Create an empty boundary for one execution."""

    def observe(self, identity: str) -> str:
        """Classify live, empty-but-existing, absent, or indeterminate boundaries."""


def default_containment_provider() -> ContainmentProvider:
    """Return the mandatory production containment provider."""
    return LinuxCgroupContainmentProvider()


@dataclass(frozen=True)
class ContainmentCapability:
    status: str
    root: Path | None = None
    recursive_kill: bool = False
    detail: str = ""

    @property
    def usable(self) -> bool:
        return self.status == "available"


def _cgroup2_mount() -> Path | None:
    try:
        lines = Path("/proc/self/mountinfo").read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        before, separator, after = line.partition(" - ")
        if separator and after.split()[0:1] == ["cgroup2"]:
            fields = before.split()
            if len(fields) > 4:
                return Path(fields[4])
    return None


def _current_cgroup(mount: Path) -> Path | None:
    try:
        record = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None
    for line in record:
        if line.startswith("0::"):
            return mount / line[3:].lstrip("/")
    return None


def _configured_root(mount: Path) -> Path | None:
    configured = os.environ.get("DEVLEGATE_CGROUP_ROOT")
    if configured:
        return Path(configured).resolve()
    return _current_cgroup(mount)


def probe_containment() -> ContainmentCapability:
    """Return a deterministic capability result without distro detection."""
    if os.name != "posix" or not sys_platform_linux():
        return ContainmentCapability("unsupported", detail="Linux is required")
    mount = _cgroup2_mount()
    if mount is None:
        return ContainmentCapability(
            "no-unified-hierarchy", detail="cgroup v2 is not mounted"
        )
    root = _configured_root(mount)
    if root is None or not root.is_dir():
        return ContainmentCapability(
            "no-delegated-subtree", detail="no delegated cgroup root"
        )
    probe: Path | None = None
    marker: Path | None = None
    try:
        probe = root / ".devlegate-capability-probe"
        probe.mkdir()
        # cgroup.procs being writable is not enough: admission requires that a
        # separate process can join before it executes workload code.  The
        # disposable child proves that exact operation without moving the
        # daemon itself.
        recursive_kill = (probe / "cgroup.kill").is_file()
        if not recursive_kill:
            capability = ContainmentCapability(
                "no-recursive-kill",
                root,
                detail="cgroup.kill is required for recursive termination",
            )
        else:
            descriptor, marker_name = tempfile.mkstemp(prefix="devlegate-cgroup-")
            os.close(descriptor)
            marker = Path(marker_name)
            marker.unlink()
            command = _launcher_command(
                probe,
                [
                    sys.executable,
                    "-c",
                    (
                        "import pathlib; "
                        "pathlib.Path(__import__('sys').argv[1]).write_text("
                        "pathlib.Path('/proc/self/cgroup').read_text())"
                    ),
                    str(marker),
                ],
            )
            child = subprocess.run(
                command, capture_output=True, text=True, check=False
            )
            expected = probe.relative_to(mount)
            observed = marker.read_text().splitlines() if marker.is_file() else []
            expected_record = f"0::/{expected}"
            if child.returncode or expected_record not in observed:
                detail = (
                    child.stderr.strip()
                    or "disposable child joined but membership was not observed"
                )
                capability = ContainmentCapability(
                    "no-delegated-subtree", root, detail=detail
                )
            else:
                capability = ContainmentCapability(
                    "available", root, recursive_kill=True
                )
        if marker is not None:
            marker.unlink(missing_ok=True)
        probe.rmdir()
        return capability
    except (OSError, ValueError) as error:
        if marker is not None:
            marker.unlink(missing_ok=True)
        if probe is not None:
            try:
                probe.rmdir()
            except OSError:
                pass
        return ContainmentCapability(
            "no-delegated-subtree", root, detail=str(error)
        )
    return ContainmentCapability("no-delegated-subtree", root, detail="probe failed")


probe_cgroup_v2 = probe_containment


def sys_platform_linux() -> bool:
    return sys.platform.startswith("linux")


def _atomic_write(path: Path, value: str) -> None:
    """Publish a complete synthetic boundary state in one rename."""
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with temporary.open("w", encoding="ascii") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


_TRUSTED_JOINER = (
    "import os,sys;"
    "a=sys.argv[1:];"
    "i=a.index('--');"
    "c=a[a.index('--cgroup')+1];"
    "f=os.open(os.path.join(c,'cgroup.procs'),os.O_WRONLY);"
    "os.write(f,(str(os.getpid())+'\\n').encode('ascii'));"
    "os.close(f);"
    "os.execvpe(a[i+1],a[i+1:],os.environ)"
)


_DURABLE_MONITOR = (
    "import ctypes,os,signal,subprocess,sys,time;"
    "s,pf,ef,df=sys.argv[1:5];a=sys.argv[sys.argv.index('--')+1:];"
    # PR_SET_CHILD_SUBREAPER keeps detached descendants observable by this
    # test-only monitor after the worker leader exits.
    "assert ctypes.CDLL(None).prctl(36,1,0,0,0)==0;\n"
    "forced=False\n"
    "def force(n,f):\n"
    " global forced;forced=True\n"
    "signal.signal(signal.SIGUSR1,force);"
    "p=subprocess.Popen(a,start_new_session=True);"
    "tmp=pf+'.tmp-'+str(os.getpid());"
    "f=open(tmp,'w',encoding='ascii');f.write(str(p.pid)+'\\n');f.flush();os.fsync(f.fileno());f.close();"
    "os.replace(tmp,pf);\n"
    "def h(n,f):\n"
    "    try:\n"
    "     if p.returncode is None: os.killpg(p.pid,n)\n"
    "    except (ProcessLookupError,OSError): pass\n"
    "signal.signal(signal.SIGTERM,h);signal.signal(signal.SIGINT,h);\n"
    "def w(path,value):\n"
    " t=path+'.tmp-'+str(os.getpid());f=open(t,'w',encoding='ascii');"
    "f.write(value);f.flush();os.fsync(f.fileno());f.close();os.replace(t,path)\n"
    "def reap():\n"
    " while True:\n"
    "  try: x=os.waitpid(-1,os.WNOHANG)\n"
    "  except ChildProcessError: return False\n"
    "  if x[0]==0: return True\n"
    "def g():\n"
    " m=os.getpid();parents={}\n"
    " for n in os.listdir('/proc'):\n"
    "  if not n.isdigit(): continue\n"
    "  try: pid=int(n);raw=open('/proc/'+n+'/stat').read();"
    "comm=raw.split('(',1)[1].rsplit(')',1)[0];x=raw.rsplit(') ',1)[1].split();"
    "parents[pid]=(int(x[1]),x[0],int(x[2]),int(x[3]),comm)\n"
    "  except (OSError,IndexError,ValueError): continue\n"
    " members=[]\n"
    " for pid,(parent,state,pgrp,session,comm) in parents.items():\n"
    "  if pid==m or state=='Z': continue\n"
    "  seen=set()\n"
    "  while parent and parent not in seen:\n"
    "   if parent==m:\n"
    "    members.append('pid=%d ppid=%d pgrp=%d session=%d state=%s comm=%s' % (\n"
    "     pid,parents[pid][0],pgrp,session,state,comm));break\n"
    "   seen.add(parent);entry=parents.get(parent)\n"
    "   if entry is None: break\n"
    "   parent=entry[0]\n"
    " return members\n"
    "def d(members): w(df,'\\n'.join(members)+'\\n' if members else '')\n"
    "while p.poll() is None:\n"
    " if forced: p.kill()\n"
    " time.sleep(0.01)\n"
    "returncode=p.returncode;"
    # A test can hold publication after the child has exited to prove that a
    # monitor's completion record is not kernel process-liveness evidence.
    "gate=os.environ.get('DEVLEGATE_TEST_MONITOR_COMPLETION_GATE');"
    "w(gate+'.ready','ready\\n') if gate else None\n"
    "while gate and not os.path.exists(gate+'.release'): time.sleep(0.01)\n"
    "alive=reap();d(g() if alive else [])\n"
    "if not alive: w(s,'absent\\n')\n"
    "et=ef+'.tmp-'+str(os.getpid());"
    "f=open(et,'w',encoding='ascii');f.write(str(returncode)+'\\n');f.flush();os.fsync(f.fileno());f.close();"
    "os.replace(et,ef);\n"
    "if alive:\n"
    " while True:\n"
    "  if forced:\n"
    # Direct children cannot have their PIDs reused until this monitor reaps
    # them. Killing them exposes any remaining descendants to the subreaper.
    "   for child in open('/proc/thread-self/children').read().split():\n"
    "    try: os.kill(int(child),signal.SIGKILL)\n"
    "    except ProcessLookupError: pass\n"
    "  if not reap(): break\n"
    "  d(g())\n"
    "  time.sleep(0.01)\n"
    " w(s,'absent\\n');\n"
    "sys.exit(returncode)"
)


def _launcher_command(cgroup: Path, command: Sequence[str]) -> list[str]:
    """Build an isolated joiner that also works inside packaged runtimes."""
    return [
        _launcher_interpreter(),
        "-I",
        "-S",
        "-c",
        _TRUSTED_JOINER,
        "execution-launcher",
        "--cgroup",
        str(cgroup),
        "--",
        *command,
    ]


def _launcher_interpreter() -> str:
    """Use the embedded interpreter rather than the outer standalone stub."""
    if os.environ.get("PEX") or os.environ.get("SCIE"):
        base = getattr(sys, "_base_executable", "")
        if base and Path(base).is_file():
            return base
    return sys.executable


def _process_is_running(process) -> bool:
    """Observe process completion without requiring a full Popen test double."""
    returncode = getattr(process, "returncode", None)
    if returncode is not None:
        return False
    wait = getattr(process, "wait", None)
    if wait is None:
        return True
    try:
        wait(timeout=0)
    except subprocess.TimeoutExpired:
        return True
    except TypeError:
        # Minimal test doubles expose a settled returncode but not timed wait.
        # Treat an unset returncode as running; the caller still enforces its
        # deadline and never enters an unbounded wait.
        return True
    return getattr(process, "returncode", None) is None


class _MonitoredProcess:
    """Expose the worker identity while a detached monitor owns retirement."""

    def __init__(self, monitor, pid: int, exit_file: Path) -> None:
        self._monitor = monitor
        self._exit_file = exit_file
        self.pid = pid
        self.stdin = monitor.stdin
        self.stdout = monitor.stdout
        self.stderr = monitor.stderr

    @property
    def returncode(self):
        try:
            return int(self._exit_file.read_text(encoding="ascii").strip())
        except (FileNotFoundError, OSError, ValueError):
            return None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            result = self.returncode
            if result is not None:
                return result
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self._monitor.args, timeout)
            if self._monitor.poll() is not None:
                result = self.returncode
                if result is not None:
                    return result
            time.sleep(0.01)

    def terminate(self):
        return self._monitor.terminate()

    def kill(self):
        return self._monitor.kill()


class ExecutionContainment:
    """One execution-specific cgroup, including its lifecycle proof."""

    def __init__(self, path: Path, *, recursive_kill: bool) -> None:
        self.path = path
        self.recursive_kill = recursive_kill
        self.identity = f"cgroup:{path}"
        metadata = path.stat(follow_symlinks=False)
        self._directory_identity = (metadata.st_dev, metadata.st_ino)

    @contextmanager
    def _open_directory(self):
        fd = os.open(self.path, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            metadata = os.fstat(fd)
            if (metadata.st_dev, metadata.st_ino) != self._directory_identity:
                raise ContainmentError("execution cgroup directory identity changed")
            yield fd
        finally:
            os.close(fd)

    @property
    def directory_identity(self) -> list[int]:
        return list(self._directory_identity)

    @classmethod
    def create(cls, execution_id: str) -> ExecutionContainment:
        capability = probe_containment()
        if not capability.usable or capability.root is None:
            raise ContainmentError(
                "execution containment unavailable: "
                f"{capability.status}: {capability.detail}"
            )
        safe_id = "".join(
            character
            if character.isalnum() or character in "-_"
            else "_"
            for character in execution_id
        )
        path = capability.root / f"execution-{safe_id}"
        try:
            path.mkdir()
        except OSError as error:
            raise ContainmentError(
                f"cannot create execution cgroup {path}: {error}"
            ) from error
        return cls(path, recursive_kill=capability.recursive_kill)

    def spawn(self, command: Sequence[str], **kwargs):
        """Start a trusted joiner that execs the worker after joining."""
        if not isinstance(command, (list, tuple)) or not command:
            raise ContainmentError("execution command must be a non-empty argv")
        launcher = _launcher_command(self.path, command)
        try:
            return subprocess.Popen(launcher, **kwargs)
        except OSError as error:
            # Popen reaps its child on an exec/initialization error before
            # raising. Errors after Popen returns do not have this guarantee.
            raise ContainmentSpawnRejected(str(error)) from error

    def populated(self) -> bool:
        with self._open_directory() as directory:
            fd = os.open("cgroup.events", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
            with os.fdopen(fd, encoding="ascii", errors="replace") as events:
                states = [
                    line.rstrip("\n") for line in events
                    if line.startswith("populated ")
                ]
        if states not in (["populated 0"], ["populated 1"]):
            raise ContainmentError("malformed cgroup.events")
        return states == ["populated 1"]

    def has_owned_descendants(self, worker_pid: int) -> bool | None:
        """Observe other cgroup members, or return None when proof is missing.

        The worker itself keeps the cgroup populated, so cgroup.events alone
        cannot distinguish a quiet worker from one with an active tool. Include
        nested cgroups and require the worker to be present in the observation.
        """
        if worker_pid <= 0:
            return None
        members: set[int] = set()

        def collect(directory: int) -> None:
            fd = os.open("cgroup.procs", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
            with os.fdopen(fd, encoding="ascii") as processes:
                for entry in processes.read().split():
                    pid = int(entry)
                    if pid <= 0:
                        raise ContainmentError("malformed cgroup.procs")
                    members.add(pid)
            with os.scandir(directory) as entries:
                for child in entries:
                    if child.is_symlink():
                        raise ContainmentError("execution cgroup contains a symlink")
                    if child.is_dir(follow_symlinks=False):
                        fd = os.open(
                            child.name, os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=directory,
                        )
                        try:
                            collect(fd)
                        finally:
                            os.close(fd)

        try:
            with self._open_directory() as directory:
                collect(directory)
            if (worker_pid not in members
                    or _boundary_stamp(self.path) != self.directory_identity):
                return None
            return bool(members - {worker_pid})
        except (ContainmentError, OSError, RecursionError, ValueError):
            return None

    def request_graceful(self, pid: int | None) -> None:
        if pid is not None:
            try:
                os.kill(pid, signal.SIGTERM)
            except (OSError, ProcessLookupError):
                pass

    def force_terminate(self) -> None:
        if not self.recursive_kill:
            raise ContainmentError("recursive cgroup termination is unavailable")
        try:
            with self._open_directory() as directory:
                fd = os.open(
                    "cgroup.kill", os.O_WRONLY | os.O_NOFOLLOW, dir_fd=directory
                )
                try:
                    if os.write(fd, b"1\n") != 2:
                        raise ContainmentError("incomplete execution cgroup kill write")
                finally:
                    os.close(fd)
        except OSError as error:
            raise ContainmentError(
                f"cannot recursively terminate execution cgroup: {error}"
            ) from error

    def wait_empty(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while True:
            if not self.populated():
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.05, remaining))

    def destroy(self) -> None:
        """Remove only the exact empty boundary, including empty nested cgroups.

        cgroup.events populated=0 proves no members, not that rmdir can succeed:
        empty child cgroups still make the parent busy. Never unlink controller
        files or follow links; an unknown/populated/replaced subtree is a HOLD.
        """
        deadline = time.monotonic() + 1

        def remove_children(directory: int, budget: list[int]) -> None:
            events = os.open("cgroup.events", os.O_RDONLY | os.O_NOFOLLOW,
                             dir_fd=directory)
            with os.fdopen(events, encoding="ascii") as stream:
                states = [line.rstrip("\n") for line in stream
                          if line.startswith("populated ")]
            if states != ["populated 0"]:
                raise ContainmentError(
                    "cannot destroy populated or unknown execution cgroup",
                )
            with os.scandir(directory) as entries:
                children = []
                for child in entries:
                    if time.monotonic() >= deadline:
                        raise ContainmentError(
                            "execution cgroup scan exceeded its bound",
                        )
                    if child.is_symlink():
                        raise ContainmentError("execution cgroup contains a symlink")
                    if child.is_dir(follow_symlinks=False):
                        children.append(child)
                        if len(children) > budget[0]:
                            raise ContainmentError(
                                "empty execution cgroup removal exceeded its bound",
                            )
            for child in children:
                # Kernel-owned controller files are never unlinked.
                budget[0] -= 1
                if budget[0] < 0 or time.monotonic() >= deadline:
                    raise ContainmentError(
                        "empty execution cgroup removal exceeded its bound",
                    )
                fd = os.open(child.name, os.O_DIRECTORY | os.O_NOFOLLOW,
                             dir_fd=directory)
                try:
                    metadata = os.fstat(fd)
                    remove_children(fd, budget)
                    current = os.stat(child.name, dir_fd=directory,
                                      follow_symlinks=False)
                    if (metadata.st_dev, metadata.st_ino) != (
                        current.st_dev, current.st_ino,
                    ):
                        raise ContainmentError(
                            "nested execution cgroup identity changed",
                        )
                    os.rmdir(child.name, dir_fd=directory)
                finally:
                    os.close(fd)

        try:
            while True:
                try:
                    with self._open_directory() as directory:
                        remove_children(directory, [128])
                        if _boundary_stamp(self.path) != self.directory_identity:
                            raise ContainmentError(
                                "execution cgroup directory identity changed",
                            )
                        self.path.rmdir()
                    return
                except OSError as error:
                    if error.errno != errno.EBUSY or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
        except FileNotFoundError:
            if _boundary_stamp(self.path) is not None:
                raise ContainmentError(
                    "execution cgroup changed during destruction",
                ) from None
        except OSError as error:
            raise ContainmentError(
                f"cannot destroy execution cgroup {self.path}: {error}"
            ) from error


def _boundary_stamp(path: Path) -> list[int] | None:
    try:
        info = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        raise ContainmentError("execution boundary is a symlink")
    return [info.st_dev, info.st_ino]


class LinuxCgroupContainmentProvider:
    """Production cgroup-v2 provider.

    Host supervisors only provision the delegated root.  They are deliberately
    absent from this provider's contract.
    """

    def create(self, execution_id: str) -> ExecutionContainment:
        return ExecutionContainment.create(execution_id)

    def observe_bound(self, launch: dict, stamp: list[int]) -> str:
        path = Path(launch["containment"].removeprefix("cgroup:"))
        try:
            boundary = ExecutionContainment(path, recursive_kill=False)
            if boundary.directory_identity != stamp:
                return "indeterminate"
            populated = boundary.populated()
            if _boundary_stamp(path) != stamp:
                return "indeterminate"
            return "matching-live" if populated else "empty"
        except FileNotFoundError:
            return "absent" if _boundary_stamp(path) is None else "indeterminate"

    def launch_evidence(self, execution_id: str) -> dict:
        """Capture the configured launch root before the uncertain spawn window."""
        if not re.fullmatch(r"[0-9a-f]{32}", execution_id):
            raise ContainmentError("invalid recovery execution identity")
        mount = _cgroup2_mount()
        root = _configured_root(mount) if mount is not None else None
        if root is None or not root.is_dir() or root.is_symlink():
            raise ContainmentError("cannot bind analysis launch root")
        metadata = root.stat()
        return {"root": str(root), "identity": [metadata.st_dev, metadata.st_ino],
                "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                "containment": f"cgroup:{root / ('execution-' + execution_id)}"}

    def retire_empty(self, launch_id: str, evidence: dict, stamp: list[int]) -> None:
        """Observe and destroy an exact empty boundary; never signal."""
        if evidence != self.launch_evidence(launch_id):
            raise ContainmentError(
                "returned worker launch root or boot identity changed",
            )
        path = Path(evidence["containment"].removeprefix("cgroup:"))
        current = _boundary_stamp(path)
        if current is None:
            return
        if current != stamp:
            raise ContainmentError("returned worker boundary identity changed")
        boundary = ExecutionContainment(path, recursive_kill=False)
        if boundary.directory_identity != stamp:
            raise ContainmentError("returned worker boundary identity changed")
        boundary.destroy()

    def recover_launch(self, execution_id: str, evidence: dict, *, pid: int | None,
                       terminate: bool) -> str:
        if evidence != self.launch_evidence(execution_id):
            raise ContainmentError("analysis launch root or boot identity changed")
        identity = evidence["containment"]
        observation = self.observe(identity)
        if observation == "absent":
            return observation
        if observation == "empty":
            ExecutionContainment(Path(identity.removeprefix("cgroup:")),
                                 recursive_kill=False).destroy()
            return "absent"
        if observation != "matching-live" or not terminate or pid is None:
            raise ContainmentError(
                "analysis containment is live or uncertain; identified worker "
                "termination requires explicit authorization"
            )
        path = Path(identity.removeprefix("cgroup:"))
        mount = _cgroup2_mount()
        if mount is None:
            raise ContainmentError("analysis cgroup mount is unavailable")
        expected = "0::/" + str(path.relative_to(mount))
        if expected not in Path(f"/proc/{pid}/cgroup").read_text().splitlines():
            raise ContainmentError("identified worker is not in the launch containment")
        boundary = ExecutionContainment(path, recursive_kill=True)
        boundary.force_terminate()
        if not boundary.wait_empty(5):
            raise ContainmentError(
                "analysis containment did not retire within 5 seconds"
            )
        boundary.destroy()
        return "absent"

    def observe(self, identity: str) -> str:
        if not identity.startswith("cgroup:"):
            return "indeterminate"
        path = Path(identity.removeprefix("cgroup:"))
        try:
            stamp = _boundary_stamp(path)
            if stamp is None:
                return "absent"
            return self.observe_bound({"containment": identity}, stamp)
        except (ContainmentError, OSError):
            return "indeterminate"


class DeterministicContainmentProvider:
    """Small non-production provider for semantic and supervisor tests.

    It preserves the containment lifecycle contract while using an isolated
    process group instead of claiming kernel cgroup ownership.  Production
    composition never selects this provider.
    """

    def __init__(self, *, populated_after_leader_exit: bool = False) -> None:
        self.populated_after_leader_exit = populated_after_leader_exit

    def observe(self, identity: str) -> str:
        return "indeterminate"

    class _Boundary:
        def __init__(self, *, populated_after_leader_exit: bool = False) -> None:
            self._process = None
            self._synthetic_populated = populated_after_leader_exit
            # The lightweight double is intentionally not durable across a
            # daemon lifetime; use the legacy diagnostic identity fallback.
            self.identity = None

        def spawn(self, command: Sequence[str], **kwargs):
            self._process = subprocess.Popen(command, **kwargs)
            return self._process

        def request_graceful(self, pid: int | None) -> None:
            if pid is not None:
                try:
                    os.killpg(pid, signal.SIGTERM)
                except (OSError, ProcessLookupError):
                    pass

        def force_terminate(self) -> None:
            if self._process is not None and _process_is_running(self._process):
                try:
                    os.killpg(self._process.pid, signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass

        def wait_empty(self, timeout: float) -> bool:
            if self._synthetic_populated:
                return False
            if self._process is None:
                return True
            deadline = time.monotonic() + timeout
            while _process_is_running(self._process):
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.01)
            return True

        def mark_populated(self) -> None:
            """Model a descendant in contract tests without PGID inference."""
            self._synthetic_populated = True

        def mark_empty(self) -> None:
            """Release synthetic descendant population in contract tests."""
            self._synthetic_populated = False

        def destroy(self) -> None:
            return None

    def create(self, execution_id: str) -> DeterministicContainmentProvider._Boundary:
        del execution_id
        return self._Boundary(
            populated_after_leader_exit=self.populated_after_leader_exit
        )


class DurableDeterministicContainmentProvider:
    """Filesystem-backed test boundary that survives a daemon restart.

    This is test composition only.  It models the durable observation contract
    without pretending that a regular file is a kernel ownership boundary.
    """

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def create(
        self, execution_id: str
    ) -> DurableDeterministicContainmentProvider._Boundary:
        safe_id = "".join(
            character if character.isalnum() or character in "-_" else "_"
            for character in execution_id
        )
        return self._Boundary(
            self.root / f"execution-{safe_id}", f"deterministic:{safe_id}"
        )

    def observe(self, identity: str) -> str:
        if not identity.startswith("deterministic:"):
            return "indeterminate"
        safe_id = identity.removeprefix("deterministic:")
        if not safe_id or Path(safe_id).name != safe_id:
            return "indeterminate"
        state = self.root / f"execution-{safe_id}"
        try:
            value = state.read_text().strip()
            return value if value in {"matching-live", "absent"} else "indeterminate"
        except FileNotFoundError:
            return "absent"
        except OSError:
            return "indeterminate"

    def launch_evidence(self, execution_id: str) -> dict:
        metadata = self.root.stat()
        return {"containment": f"deterministic:{execution_id}",
                "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                "root": str(self.root), "identity": [metadata.st_dev, metadata.st_ino]}

    def observe_bound(self, launch: dict, stamp: list[int]) -> str:
        execution_id = launch["containment"].removeprefix("deterministic:")
        path = self.root / f"execution-{execution_id}"
        current = _boundary_stamp(path.with_suffix(".pid"))
        if current != stamp:
            if current is not None or path.exists():
                return "indeterminate"
            return "absent"
        return self.observe(launch["containment"])

    def retire_empty(self, launch_id: str, evidence: dict, stamp: list[int]) -> None:
        if (evidence != self.launch_evidence(launch_id)
                or self.observe_bound(evidence, stamp) != "absent"):
            raise ContainmentError("returned worker boundary retirement is unproven")
        self.create(launch_id).destroy()

    class _Boundary:
        def __init__(self, state: Path, identity: str) -> None:
            self.state = state
            self.identity = identity
            self._process = None
            self._diagnostic_file = None
            self._identity_ack_file = state.with_suffix(".identity-ack")
            self.directory_identity = None

        def spawn(self, command: Sequence[str], **kwargs):
            self.state.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(self.state, "matching-live\n")
            pid_file = self.state.with_suffix(".pid")
            exit_file = self.state.with_suffix(".exit")
            diagnostic_file = self.state.with_suffix(".members")
            pid_file.unlink(missing_ok=True)
            exit_file.unlink(missing_ok=True)
            diagnostic_file.unlink(missing_ok=True)
            self._identity_ack_file.unlink(missing_ok=True)
            worker_environment = dict(kwargs.get("env") or os.environ)
            # Only implementation fixtures need the cooperative acknowledgement
            # hook. Evidence workers deliberately receive no DEVLEGATE_* keys.
            if any(key.startswith("DEVLEGATE_") for key in worker_environment):
                worker_environment["DEVLEGATE_TEST_IDENTITY_ACK"] = str(
                    self._identity_ack_file
                )
            kwargs = {**kwargs, "env": worker_environment}
            monitor = [
                sys.executable,
                "-I",
                "-S",
                "-c",
                _DURABLE_MONITOR,
                str(self.state),
                str(pid_file),
                str(exit_file),
                str(diagnostic_file),
                "--",
                *command,
            ]
            monitor_process = subprocess.Popen(monitor, **kwargs)
            deadline = time.monotonic() + 5
            while True:
                if time.monotonic() >= deadline:
                    monitor_process.kill()
                    raise ContainmentError("durable containment monitor did not start")
                if pid_file.is_file():
                    try:
                        worker_pid = int(pid_file.read_text(encoding="ascii").strip())
                    except (OSError, ValueError):
                        time.sleep(0.01)
                        continue
                    if worker_pid > 0:
                        break
                if monitor_process.poll() is not None:
                    raise ContainmentError("durable containment worker did not start")
                time.sleep(0.01)
            self._process = _MonitoredProcess(
                monitor_process, worker_pid, exit_file
            )
            self.directory_identity = _boundary_stamp(pid_file)
            self._diagnostic_file = diagnostic_file
            return self._process

        def acknowledge_identity(self) -> None:
            """Release a cooperative test worker after durable registration."""
            _atomic_write(self._identity_ack_file, "registered\n")

        def diagnostics(self) -> str:
            """Return concrete synthetic members when retirement is blocked."""
            path = getattr(self, "_diagnostic_file", None)
            if path is None:
                return ""
            try:
                return path.read_text(encoding="ascii").strip()
            except (FileNotFoundError, OSError):
                return ""

        def has_owned_descendants(self, worker_pid: int) -> bool | None:
            # This test provider uses a real subreaper and single-threaded
            # fixtures. Include children adopted by the subreaper as well.
            if self._process is None or self._process.pid != worker_pid:
                return None
            monitor = self._process._monitor.pid

            def children(pid):
                return set(Path(f"/proc/{pid}/task/{pid}/children").read_text().split())

            try:
                if (self.directory_identity is None or
                        _boundary_stamp(self.state.with_suffix(".pid"))
                        != self.directory_identity):
                    return None
                adopted = children(monitor)
                if str(worker_pid) not in adopted:
                    return None
                return bool(adopted - {str(worker_pid)} or children(worker_pid))
            except (ContainmentError, OSError):
                return None

        def request_graceful(self, pid: int | None) -> None:
            if pid is not None:
                try:
                    os.killpg(pid, signal.SIGTERM)
                except (OSError, ProcessLookupError):
                    pass

        def force_terminate(self) -> None:
            if self._process is not None:
                self._process._monitor.send_signal(signal.SIGUSR1)

        def wait_empty(self, timeout: float) -> bool:
            if self._process is None:
                return True
            deadline = time.monotonic() + timeout
            while self._process._monitor.poll() is None:
                if self.state.read_text().strip() not in {"absent", "matching-live"}:
                    raise ContainmentError("indeterminate durable containment state")
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.01)
            if self.state.read_text().strip() != "absent":
                raise ContainmentError("durable monitor exited without empty proof")
            return True

        def destroy(self) -> None:
            self.state.unlink(missing_ok=True)
            self.state.with_suffix(".pid").unlink(missing_ok=True)
            self.state.with_suffix(".exit").unlink(missing_ok=True)
            self.state.with_suffix(".members").unlink(missing_ok=True)
