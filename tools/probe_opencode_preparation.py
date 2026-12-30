#!/usr/bin/env python3
# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Exercise resources using the selected installed Python/PEX interpreter.

No OpenCode executable, inference, Node or owner resources are required.
"""

import json
import tempfile
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace

from devlegate.opencode_adapter import OpenCodeAdapter, PreparedBlackboard


def main() -> None:
    package = files("devlegate")
    adapter = OpenCodeAdapter("unused-opencode", "inert/model", "build")
    with tempfile.TemporaryDirectory(prefix="opencode-package-proof-") as temporary:
        root = Path(temporary).resolve()
        channel = SimpleNamespace(path=root / 'socket " café', token='token " SOCKET')
        board = PreparedBlackboard.install(channel, root / "borrowed")
        snapshots = []
        for blackboard in (None, board):
            with adapter.prepare(
                root, revisions=channel, blackboard=blackboard,
            ) as launch:
                assert launch.command == [
                    "unused-opencode", "run", "--dir", str(root), "--format", "json",
                    "--model", "inert/model", "--agent", "build",
                ]
                config = Path(launch.environment["OPENCODE_CONFIG_DIR"])
                tools = config / "tools"
                assert (tools / "devlegate_report.ts").read_bytes() == (
                    package.joinpath("opencode_tools/report.ts").read_bytes()
                )
                assert (config / "plugins/diagnostics.js").read_bytes() == (
                    package.joinpath("diagnostics_plugin.mjs").read_bytes()
                )
                snapshots.append({
                    name: (tools / f"{name}.ts").read_bytes()
                    for name in ("revisions", "changes", "diff", "check")
                })
                permission = json.loads(launch.environment["OPENCODE_CONFIG_CONTENT"])
                assert permission["permission"]["external_directory"] == {
                    "*": "deny", f"{root}/**": "allow",
                }
            assert config.exists() is (blackboard is not None)
        assert snapshots[0] == snapshots[1]
        assert (board.config_dir / "tools/devlegate_blackboard.ts").is_file()
        evidence = SimpleNamespace(
            path=channel.path,
            bundle=SimpleNamespace(manifest=lambda: {"manifest_id": "manifest"}),
        )
        with adapter.prepare(root, evidence=evidence) as launch:
            config = Path(launch.environment["OPENCODE_CONFIG_DIR"])
            assert {path.name for path in (config / "tools").iterdir()} == {
                "devlegate_report.ts", "devlegate_evidence_read.ts",
            }
            assert not any(key.startswith(("GIT_", "SSH_", "DEVLEGATE_"))
                           for key in launch.environment)
        assert not config.exists()
    print("installed OpenCode preparation and resource materialization passed")


if __name__ == "__main__":
    main()
