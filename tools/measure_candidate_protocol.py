#!/usr/bin/env python3
# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Reproduce owner protocol costs on disposable fixtures from a source checkout.

Run once per source tree in a fresh process. Requires the existing development
dependencies and materialized vendored sources. Fixture setup and independent
review/product changes are outside each measured owner interval. JSON output
retains ref/file inventories as well as direct and indirect Python Git launches
and SQLite trace counters. This is a measurement, not hosted validation.
"""

import argparse
import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter


class Trace:
    def __init__(self):
        self.counts = Counter()
        self.git = Counter()

    def statement(self, sql):
        self.counts["statements"] += 1
        verb = sql.lstrip().split(maxsplit=1)[0].upper()
        if verb in {"SELECT", "WITH", "PRAGMA"}:
            self.counts["reads"] += 1
        if verb in {"BEGIN", "COMMIT", "ROLLBACK"}:
            self.counts[verb.lower()] += 1

    @contextlib.contextmanager
    def active(self):
        original_connect, original_popen = sqlite3.connect, subprocess.Popen
        trace = self

        class Connection(sqlite3.Connection):
            def close(self):
                trace.counts["row_effects"] += self.total_changes
                super().close()

        def connect(*args, **kwargs):
            trace.counts["connections"] += 1
            kwargs["factory"] = Connection
            connection = original_connect(*args, **kwargs)
            connection.set_trace_callback(trace.statement)
            return connection

        def popen(args, *rest, **kwargs):
            if isinstance(args, (list, tuple)) and Path(str(args[0])).name == "git":
                # All production runners currently prefix -C <repo> or put cwd
                # in Popen. Preserve the real command vector in the output.
                trace.git[tuple(map(str, args[1:]))] += 1
            return original_popen(args, *rest, **kwargs)

        sqlite3.connect, subprocess.Popen = connect, popen
        try:
            yield
        finally:
            sqlite3.connect, subprocess.Popen = original_connect, original_popen


def inventory(owner, git):
    files = {}
    root = owner.execution_worktree_root
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root)
        if relative.parts[0] in {"work", "control", "abandonment"}:
            continue
        files[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    database = owner._runtime_store._path
    rows = {}
    if database.exists():
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name",
            ).fetchall()
            rows = {name: connection.execute(
                'SELECT count(*) FROM "' + name.replace('"', '""') + '"',
            ).fetchone()[0] for (name,) in tables}
    return {
        "local_refs": git(
            owner.repo, "for-each-ref", "--format=%(refname) %(objectname)",
        ).stdout.splitlines(),
        "remote_refs": git(owner.repo, "ls-remote", "origin").stdout.splitlines(),
        "metadata": files, "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summarize", type=Path, nargs="+")
    parser.add_argument("--inventories", action="store_true")
    parser.add_argument("--scenarios", nargs="+", default=[
        "ordinary", "zero", "reuse", "transfer", "lost-delete",
    ], choices=("ordinary", "zero", "reuse", "transfer", "lost-delete"))
    args = parser.parse_args()
    if args.summarize:
        for path in args.summarize:
            print(path.name)
            for result in json.loads(path.read_text()):
                sql = result["sqlite"]
                print(result["scenario"], result["boundary"],
                      f"{result['seconds']:.3f}s", result["git_launches"],
                      result["remote_calls"],
                      "/".join(str(sql.get(k, 0)) for k in (
                          "connections", "reads", "begin", "commit", "rollback",
                          "row_effects",
                      )), "trace2", result.get("trace2_git_starts"),
                      result.get("trace2_child_starts"),
                      "files", len(result["files_created"]),
                      len(result["files_changed"]), len(result["files_removed"]))
                print("  remote commands:", {k: v for k, v in
                      result["git_commands"].items() if k in {
                          "fetch", "push", "ls-remote", "pull",
                      }})
                if not args.inventories:
                    continue
                print("  row deltas:", {k: v - result["before"]["rows"].get(k, 0)
                      for k, v in result["after"]["rows"].items()
                      if v != result["before"]["rows"].get(k, 0)})
                print("  created metadata:", dict(Counter(
                    Path(k).name for k in result["files_created"]
                )))
                for location in ("local_refs", "remote_refs"):
                    print(" ", location, "after:", [
                        line.split()[0 if location == "local_refs" else -1]
                        for line in result["after"][location]
                    ])
        return 0
    if args.source is None or args.fixtures is None or args.output is None:
        parser.error("--source, --fixtures and --output are required for measurement")
    source, fixtures = args.source.resolve(), args.fixtures.resolve()
    args.output = args.output.resolve()
    if fixtures.exists():
        parser.error("--fixtures must be a new disposable directory")
    fixtures.mkdir(parents=True)
    sys.path[:0] = [str(source / "src"), str(source / "tests")]
    import git_support
    import pytest
    from _control_support import Devlegate, control_fixture, git, invoke
    from runtime_helpers import run_test_iteration
    from test_rework_handoff import advance_product, publish_rework

    from devlegate.execution_result import ExecutionReportStore
    from devlegate.worker_egress import WorkerClaim, WorkerRunResult

    os.environ.update({
        "GIT_AUTHOR_NAME": "Test User", "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test User", "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
    })
    prepared = fixtures / "prepared"
    prepared.mkdir()
    git_support._BASELINES.update(git_support._prepare_baselines(prepared))
    results = []
    for scenario in args.scenarios:
        with pytest.MonkeyPatch.context() as patch:
            root = fixtures / scenario
            root.mkdir()
            repo, config, _state = control_fixture(root)
            assert invoke(repo, "control", "init", config=config).returncode == 0
            patch.chdir(repo)
            owner = Devlegate(config)

            def worker(workspace, _prompt, **_kwargs):
                if scenario != "zero":
                    (workspace.path / "implementation.txt").write_text("exact H\n")
                return WorkerRunResult(
                    0, None, WorkerClaim("completed", "measured candidate", (), ()),
                    None,
                )

            patch.setattr(owner._workers, "run", worker)

            def measure(label, action):
                before = inventory(owner, git)
                trace = Trace()
                trace_path = root / (label + ".trace2.jsonl")
                patch.setenv("GIT_TRACE2_EVENT", str(trace_path))
                started = perf_counter()
                with trace.active():
                    outcome = action()
                elapsed = perf_counter() - started
                patch.delenv("GIT_TRACE2_EVENT")
                after = inventory(owner, git)
                commands = Counter()
                for command, count in trace.git.items():
                    words = list(command)
                    if words[:1] == ["-C"]:
                        words = words[2:]
                    while words and words[0].startswith("-"):
                        words = words[2:] if words[0] in {"-c", "-C"} else words[1:]
                    commands[words[0]] += count
                events = [json.loads(line)
                          for line in trace_path.read_text().splitlines()]
                results.append({
                    "scenario": scenario, "boundary": label, "outcome": outcome,
                    "seconds": elapsed, "git_launches": sum(trace.git.values()),
                    "git_commands": dict(commands),
                    "trace2_git_starts": sum(e.get("event") == "start" for e in events),
                    "trace2_child_starts": sum(e.get("event") == "child_start"
                                              for e in events),
                    "remote_calls": sum(commands[v] for v in
                                        ("fetch", "push", "ls-remote", "pull")),
                    "sqlite": dict(trace.counts), "before": before, "after": after,
                    "files_created": sorted(after["metadata"].keys()
                                            - before["metadata"].keys()),
                    "files_removed": sorted(before["metadata"].keys()
                                            - after["metadata"].keys()),
                    "files_changed": sorted(k for k in before["metadata"].keys()
                                            & after["metadata"].keys()
                                            if before["metadata"][k]
                                            != after["metadata"][k]),
                })
                args.output.write_text(json.dumps(results, indent=2) + "\n")

            measure("publication", lambda: run_test_iteration(owner))
            if scenario in {"reuse", "transfer"}:
                report = ExecutionReportStore(owner.control_worktree).read(
                    "T-1", owner._state["execution_id"],
                )
                publish_rework(owner, report)
                if scenario == "transfer":
                    advance_product(repo)
                measure("rework", lambda: run_test_iteration(owner))
            control = owner.control_worktree
            git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
            git(control, "commit", "-m", "accept exact measured checkpoint")
            git(control, "push", "origin", "devlegate/control")
            exact_report = ExecutionReportStore(control).read(
                "T-1", owner._state["execution_id"],
            )
            if scenario == "lost-delete":
                import devlegate.runtime as runtime

                class LostResult(BaseException):
                    pass

                original_git = runtime._git

                def lose_delete(repo, *words, **kwargs):
                    result = original_git(repo, *words, **kwargs)
                    if (words[:1] == ("push",) and result.returncode == 0
                            and any(w.startswith(":refs/heads/devlegate/")
                                    for w in words)):
                        raise LostResult("successful remote delete response lost")
                    return result

                def interrupted_delivery():
                    with pytest.MonkeyPatch.context() as cut:
                        cut.setattr(runtime, "_git", lose_delete)
                        try:
                            run_test_iteration(owner)
                        except LostResult:
                            return "lost-delete-result"
                    raise AssertionError("remote deletion cut was not reached")

                measure("delivery-delete-cut", interrupted_delivery)
                done = git(control, "rev-parse", "HEAD").stdout.strip()

                def restart_cleanup():
                    nonlocal owner
                    owner = Devlegate(config)
                    with owner._lock():
                        owner._retire_integrated_workspace("T-1", exact_report, done)
                    return "retired"

                measure("restart-retirement", restart_cleanup)
            else:
                measure("delivery-and-retirement", lambda: run_test_iteration(owner))
            measure("settled-replay", lambda: run_test_iteration(owner))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
