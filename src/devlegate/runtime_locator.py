# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Deterministic project runtime paths and read-only authority guards."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from devlegate.git import run_git


class RuntimeLocatorError(Exception):
    """A project runtime identity or authority probe could not be resolved."""


class RuntimeAuthorityPresent(RuntimeLocatorError):
    """The project runtime lock is held by a mutation authority."""


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text().splitlines()
    except OSError as error:
        raise RuntimeLocatorError(
            f"cannot read configuration file: {path}: {error}"
        ) from error
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, separator, value = line.partition("=")
        if separator and name.strip().replace("_", "a").isalnum():
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[name.strip()] = value
    return values


def repository_root(cwd: Path | None = None) -> Path:
    directory = (cwd or Path.cwd()).resolve()
    result = run_git(directory, "rev-parse", "--show-toplevel", check=False)
    if result.returncode:
        raise RuntimeLocatorError(
            f"current directory is not a git repository: {directory}"
        )
    return Path(result.stdout.strip()).resolve()


@dataclass(frozen=True)
class RuntimeLocator:
    """Project-local runtime identity without loading persisted runtime state."""

    repo: Path
    state_dir: Path
    state_key: str
    socket_key_length: int = 32

    @classmethod
    def from_env(
        cls, env_file: Path, *, repository: Path | None = None
    ) -> RuntimeLocator:
        if not env_file.is_file():
            raise RuntimeLocatorError(
                f"configuration file not found: {env_file} "
                f"(copy devlegate's .env.example to $PWD/.env)"
            )
        repo = (repository or repository_root(env_file.parent)).resolve()
        return cls.from_config(env_file, repo, read_env(env_file))

    @classmethod
    def from_config(
        cls, env_file: Path, repo: Path, config: dict[str, str]
    ) -> RuntimeLocator:
        del env_file
        repo = repo.resolve()
        state_default = (
            Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
            / "devlegate"
        )
        configured = Path(
            config.get("STATE_DIR", os.environ.get("STATE_DIR", state_default))
        ).expanduser()
        state_dir = (
            configured if configured.is_absolute() else repo / configured
        ).resolve()
        state_key = hashlib.sha256(str(repo).encode()).hexdigest()
        return cls(repo, state_dir, state_key)

    @property
    def lock_path(self) -> Path:
        return self.state_dir / "locks" / f"{self.state_key}.lock"

    @property
    def socket_path(self) -> Path:
        socket_key = self.state_key[: self.socket_key_length]
        path = self.state_dir / "sockets" / f"{socket_key}.sock"
        if len(str(path).encode()) <= 107:
            return path
        fallback_directory = hashlib.sha256(
            str(self.state_dir).encode()
        ).hexdigest()[:8]
        return Path("/tmp") / (
            f".devlegate-sockets-{os.getuid()}-{fallback_directory}"
        ) / f"{socket_key}.sock"

    @property
    def log_dir(self) -> Path:
        return self.state_dir / "logs" / self.state_key

    @property
    def service_log_path(self) -> Path:
        return self.log_dir / "service.log"

    @property
    def execution_log_dir(self) -> Path:
        return self.log_dir / "executions"

    @contextlib.contextmanager
    def absence_guard(self) -> Iterator[object]:
        """Hold a shared lock while a direct read-only observation completes."""
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.lock_path.open("a+")
        try:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeAuthorityPresent(
                    "service is running but its IPC endpoint is unavailable"
                ) from error
            yield handle
        finally:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()

    def daemon_authority_present(self) -> bool:
        """Sample exclusive authority; this is not a guarded absence proof.

        The transient shared lock can overlap admission. Acquisition tolerates
        bounded shared contention, but only an exclusive lock grants authority.
        A stopped direct read must instead retain ``absence_guard`` throughout.
        """
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.lock_path.open("a+")
        try:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            return False
        finally:
            handle.close()
