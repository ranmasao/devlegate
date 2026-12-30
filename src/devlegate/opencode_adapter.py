# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""OpenCode launch preparation; process authority stays with WorkerSupervisor."""

import dataclasses
import json
import os
import shutil
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

from devlegate.blackboard_channel import BlackboardChannel
from devlegate.change_channel import RevisionChannel
from devlegate.evidence_channel import EvidenceSocket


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
    ) -> Iterator[PreparedLaunch]:
        command = [self.opencode_bin, "run", "--dir", str(execution_path),
                   "--format", "json", "--model", self.opencode_model]
        if self.opencode_agent:
            command.extend(("--agent", self.opencode_agent))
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
