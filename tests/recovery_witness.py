# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""External Git request and native mutation witnesses for the two-owner tests."""

import json
import os
import shlex
import sys
from pathlib import Path


class RecoveryWitness:
    def __init__(self, root, bare, monkeypatch):
        self.root = root / "recovery-witness"
        self.root.mkdir()
        self.monkeypatch = monkeypatch
        self.mutations = self.root / "mutations"
        hook = Path(bare) / "hooks/post-receive"
        assert not hook.exists()
        hook.write_text(
            f"#!/bin/sh\nexec {shlex.quote(sys.executable)} "
            f"{shlex.quote(str(Path(__file__).resolve()))} "
            f"{shlex.quote(str(self.mutations))}\n"
        )
        hook.chmod(0o755)
        self.owner("first")

    def owner(self, name):
        self.monkeypatch.setenv("DEVLEGATE_TEST_WITNESS_OWNER", name)
        self.monkeypatch.setenv("GIT_TRACE2_EVENT", str(self.root / f"{name}.jsonl"))

    def pushes(self, owner, ref):
        path = self.root / f"{owner}.jsonl"
        events = [json.loads(line) for line in path.read_text().splitlines()]
        exits = {e["sid"]: e["code"] for e in events if e["event"] == "exit"}
        return [
            (e["argv"], exits.get(e["sid"])) for e in events
            if e["event"] == "start" and "push" in e["argv"]
            and any(ref in arg for arg in e["argv"])
        ]

    def changes(self, owner, ref):
        if not self.mutations.exists():
            return []
        return [parts[1:3] for line in self.mutations.read_text().splitlines()
                if (parts := line.split())[0] == owner and parts[3] == ref]


if __name__ == "__main__":
    # post-receive receives accepted old/new/ref facts, including no row at all
    # for a successful up-to-date push. Trace2 independently records that request.
    with Path(sys.argv[1]).open("a") as stream:
        for line in sys.stdin:
            stream.write(os.environ["DEVLEGATE_TEST_WITNESS_OWNER"] + " " + line)
