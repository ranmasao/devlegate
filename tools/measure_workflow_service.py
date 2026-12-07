# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Disposable, same-fixture service measurements against a supplied source tree.

Run with the development interpreter (pytest is needed for fixture isolation):
python tools/measure_workflow_service.py SOURCE_ROOT
This uses that revision's fixtures, runtime, peer-authenticated Unix IPC and Git.
It does not change the source repository or its refs.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path


def main():
    source = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(source / "src"), str(source / "tests")]
    import git_support
    import pytest
    from _ipc_support import UnixIPCServer, git, make_engine, request
    from resource_helpers import owned_short_state_dir

    from devlegate.service import ServiceEngine
    from devlegate.worker_egress import WorkerClaim, WorkerRunResult

    counters = Counter()
    original_popen = subprocess.Popen
    original_connect = sqlite3.connect

    class Cursor(sqlite3.Cursor):
        body_index = None

        def execute(self, sql, *args, **kwargs):
            self.body_index = (7 if "b.body" in sql else 4 if
                               "title, body," in sql else None)
            before = self.connection.total_changes
            result = super().execute(sql, *args, **kwargs)
            changes = self.connection.total_changes - before
            key = "facts_rows" if "workflow_" in sql else "operational_rows"
            counters[key] += changes
            return result

        def loaded(self, row):
            if self.body_index is not None and row is not None:
                counters["body_rows_loaded"] += int(row[self.body_index] is not None)
            return row

        def __next__(self):
            return self.loaded(super().__next__())

        def fetchone(self):
            return self.loaded(super().fetchone())

        def fetchall(self):
            rows = super().fetchall()
            for row in rows:
                self.loaded(row)
            return rows

    class Connection(sqlite3.Connection):
        def execute(self, *args, **kwargs):
            return self.cursor(factory=Cursor).execute(*args, **kwargs)

        def executemany(self, *args, **kwargs):
            before = self.total_changes
            try:
                return super().executemany(*args, **kwargs)
            finally:
                key = "facts_rows" if "workflow_" in args[0] else "operational_rows"
                counters[key] += self.total_changes - before

    def connect(*args, **kwargs):
        return original_connect(*args, **kwargs, factory=Connection)

    def popen(args, *a, **kw):
        if Path(str(args[0])).name == "git":
            counters["git"] += 1
        return original_popen(args, *a, **kw)

    def profile(frame, event, _arg):
        if event != "call":
            return
        name = frame.f_code.co_name
        if name in {"parse_ticket_content", "bind_ticket_content", "_assemble"}:
            counters[name] += 1
        if (name == "_build" and frame.f_globals.get("__name__")
                == "devlegate.workflow_projection"):
            counters["_build"] += 1

    def reset():
        counters.clear()
        counters.update(dict.fromkeys((
            "git", "parse_ticket_content", "bind_ticket_content", "_assemble",
            "_build", "facts_rows", "operational_rows", "body_rows_loaded",
        ), 0))

    def measure(scenario, action):
        reset()
        started = time.monotonic()
        result = action()
        elapsed = time.monotonic() - started
        print(json.dumps({"scenario": scenario, **counters, "seconds": elapsed}),
              flush=True)
        return result

    with tempfile.TemporaryDirectory(prefix="workflow-service-") as temporary:
        with pytest.MonkeyPatch.context() as patch, owned_short_state_dir() as state:
            for key, value in {
                "GIT_AUTHOR_NAME": "Test User", "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test User",
                "GIT_COMMITTER_EMAIL": "test@example.com",
                "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            }.items():
                patch.setenv(key, value)
            baselines = Path(temporary) / "baselines"
            baselines.mkdir()
            git_support._BASELINES.update(git_support._prepare_baselines(baselines))
            engine, _ = make_engine(Path(temporary), patch, state)
            # Keep the owner idle: this is an ordinary known-ticket read and idle
            # scheduling fixture, not a worker or publication benchmark.
            control = engine.control_worktree
            (control / "kanban/todo/T-1.md").rename(
                control / "kanban/backlog/T-1.md"
            )
            git(control, "add", "-A")
            git(control, "commit", "-m", "defer measured ticket")
            git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
            assert engine.serve(threading.Event(), once=True) == 0
            expected_head = git(control, "rev-parse", "HEAD").stdout.strip()
            server = UnixIPCServer(engine, engine.ipc_socket_path)
            server.start()
            patch.setattr(subprocess, "Popen", popen)
            patch.setattr(sqlite3, "connect", connect)
            sys.setprofile(profile)
            threading.setprofile(profile)
            try:
                for index in range(3):
                    reset()
                    started = time.monotonic()
                    response = request(engine.ipc_socket_path, f"read-{index}",
                                       "inspect", {"object_type": "ticket",
                                                   "object_id": "T-1"})
                    elapsed = time.monotonic() - started
                    assert response.ok, response.error
                    observed = response.result["observation"]
                    head = observed.get("control_head") or observed["provenance"][
                        "control_head"
                    ]
                    assert head == expected_head
                    assert observed["title"] == "Control ticket"
                    assert observed["state"] == "backlog"
                    print(json.dumps({"scenario": "ordinary-ticket", "sample": index,
                                      **counters, "seconds": elapsed,
                                      "schema": response.result["schema"]}), flush=True)
            finally:
                server.stop()
            try:
                def idle():
                    assert engine.serve(threading.Event(), once=True) == 0

                def publish():
                    git(control, "add", "-A")
                    git(control, "commit", "-m", "change measured ticket")
                    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

                measure("unchanged-idle", idle)
                (control / "unrelated.txt").write_text("unrelated\n")
                publish()
                measure("unrelated-commit", idle)
                ticket = control / "kanban/backlog/T-1.md"
                ticket.rename(control / "kanban/done/T-1.md")
                publish()
                measure("same-blob-move", idle)
                ticket = control / "kanban/done/T-1.md"
                ticket.write_text(ticket.read_text().replace(
                    "Control ticket", "Amended",
                ))
                publish()
                measure("amendment", idle)

                def restart():
                    nonlocal engine
                    engine = ServiceEngine(engine.env_file)
                    idle()

                measure("restart-idle", restart)
                ticket.rename(control / "kanban/todo/T-1.md")
                publish()

                def worker(*_args, **_kwargs):
                    return WorkerRunResult(
                        0, None, WorkerClaim("completed", "done", (), ()), None,
                    )

                patch.setattr(engine._workers, "run", worker)
                measure("runnable-assignment-through-review", idle)
            finally:
                sys.setprofile(None)
                threading.setprofile(None)


if __name__ == "__main__":
    main()
