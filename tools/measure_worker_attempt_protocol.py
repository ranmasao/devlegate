#!/usr/bin/env python3
# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Measure the real owner worker boundary in a disposable source-tree fixture.

Run once per source tree/process, including an independently materialized admitted
baseline. Requires the existing development dependencies and real delegated Linux
cgroups. Fixture creation, startup, reopen, external process loss and idle cleanup
are reported separately from ordinary, closed/retry and recovery owner effects.
Python counters exclude SQLite/Git/kernel internal syscalls and child processes.
"""

import argparse
import dataclasses
import json
import os
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

from measure_candidate_protocol import Trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    root = args.fixtures.resolve()
    output = args.output.resolve()
    if root.exists():
        parser.error("--fixtures must be a new disposable directory")
    root.mkdir(parents=True)
    sys.path[:0] = [str(source / "src"), str(source / "tests")]
    import git_support
    import pytest
    from _control_support import Devlegate, control_fixture, invoke
    from runtime_helpers import run_test_iteration

    from devlegate.execution_containment import LinuxCgroupContainmentProvider
    from devlegate.runtime_store import SQLiteRuntimeStore
    from devlegate.worker_supervisor import observe_worker_identity

    os.environ.update({
        "GIT_AUTHOR_NAME": "Test User", "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test User", "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
    })
    prepared = root / "prepared"
    prepared.mkdir()
    git_support._BASELINES.update(git_support._prepare_baselines(prepared))
    results = []

    def measure(scenario, boundary, action):
        trace = Trace()
        counts = Counter()
        with pytest.MonkeyPatch.context() as patch:
            def wrap(target, name, key):
                original = getattr(target, name)

                def counted(*a, **kw):
                    counts[key] += 1
                    return original(*a, **kw)

                patch.setattr(target, name, counted)

            for name in ("stat", "lstat", "fsync", "scandir"):
                wrap(os, name, "python_" + name)
            for name in ("load", "dump", "loads", "dumps"):
                wrap(json, name, "json_" + name)
            original_glob = Path.glob

            def glob(path, pattern, *a, **kw):
                counts["glob_calls"] += 1
                for entry in original_glob(path, pattern, *a, **kw):
                    counts["glob_entries"] += 1
                    if entry.name.startswith("worker"):
                        counts["worker_discovery_entries"] += 1
                    yield entry

            patch.setattr(Path, "glob", glob)
            validate = SQLiteRuntimeStore._validate_schema

            def schema(connection):
                counts["schema_validation"] += 1
                return validate(connection)

            patch.setattr(SQLiteRuntimeStore, "_validate_schema", staticmethod(schema))
            original_open = os.open

            def opened(path, flags, *a, **kw):
                if isinstance(path, (str, os.PathLike)) and Path(path).name.startswith(
                    "worker"
                ):
                    kind = "write" if flags & (os.O_WRONLY | os.O_RDWR) else "read"
                    counts["worker_file_open_" + kind] += 1
                return original_open(path, flags, *a, **kw)

            patch.setattr(os, "open", opened)
            started = time.perf_counter()
            with trace.active():
                outcome = action()
            elapsed = time.perf_counter() - started
        git = Counter()
        for command, count in trace.git.items():
            words = list(command)
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in {"-c", "-C"} else words[1:]
            git[words[0]] += count
        results.append({"scenario": scenario, "boundary": boundary,
                        "seconds": elapsed, "outcome": outcome,
                        "python": dict(counts),
                        "sqlite": dict(trace.counts), "git": dict(git)})

    class OwnerLost(BaseException):
        pass

    for scenario in ("ordinary", "closed-retry", "recovery-continuation"):
        case = root / scenario
        case.mkdir()
        repo, config, _state = control_fixture(case)
        assert invoke(repo, "control", "init", config=config).returncode == 0
        script = case / "worker"
        launches = case / "launches"
        script.write_text(
            f"#!{sys.executable}\n"
            "import json,pathlib,sys,time\n"
            "assert sys.stdin.read()\n"
            f"with pathlib.Path({str(launches)!r}).open('a') as log:\n"
            "    log.write('launch\\n')\n"
            "pathlib.Path('implementation.txt').write_text('exact worker WIP\\n')\n"
            "time.sleep(.3)\n"
            "print(json.dumps({'type':'tool_use','part':{'type':'tool',"
            "'tool':'devlegate_report','state':{'status':'completed','input':{"
            "'outcome':'completed','summary':'measured worker','remaining':[],"
            "'questions':[]}}}}))\n",
        )
        script.chmod(0o700)
        with pytest.MonkeyPatch.context() as patch:
            patch.chdir(repo)
            holder = []

            def startup():
                owner = Devlegate(config)
                owner._workers.adapter = dataclasses.replace(
                    owner._workers.adapter, opencode_bin=str(script),
                )
                owner._workers.containment_provider = LinuxCgroupContainmentProvider()
                holder[:] = [owner]
                if not owner._runtime_store.path.exists():
                    with owner._lock():
                        owner._save_state("idle")

            measure(scenario, "startup", startup)
            owner = holder[0]
            if scenario == "closed-retry":
                owner._workers.begin_drain()
                measure(scenario, "closed", lambda: run_test_iteration(owner))
                execution = owner._state["execution_id"]
                measure(scenario, "reopen", startup)
                owner = holder[0]
                measure(scenario, "retry", lambda: run_test_iteration(owner))
                assert owner._state["execution_id"] == execution
            elif scenario == "recovery-continuation":
                save = owner._save_state

                def loss(phase, **fields):
                    save(phase, **fields)
                    if fields.get("execution_stage") == "worker-running":
                        raise OwnerLost()

                patch.setattr(owner, "_save_state", loss)

                def launch_loss():
                    try:
                        run_test_iteration(owner)
                    except OwnerLost:
                        return
                    raise AssertionError("identity cut was not reached")

                measure(scenario, "launch-loss", launch_loss)
                from devlegate.worker_supervisor import WorkerProcessIdentity

                identity = WorkerProcessIdentity(**owner._state["worker_identity"])

                def external_exit():
                    try:
                        os.waitpid(identity.pid, 0)
                    except ChildProcessError:
                        pass
                    assert observe_worker_identity(
                        identity, exact_leader=True,
                    ) == "absent"
                    # Membership is empty, but the owner recovery interval now
                    # owns actual boundary destruction. Earlier samples exposed
                    # both observations as 'absent'.
                    assert owner._workers.observe(identity) in {"empty", "absent"}

                measure(scenario, "external-exit", external_exit)
                execution = owner._state["execution_id"]
                measure(scenario, "reopen", startup)
                owner = holder[0]
                measure(scenario, "recovery", lambda: run_test_iteration(owner))
                assert owner._state["execution_id"] != execution
            else:
                measure(scenario, "launch-retirement",
                        lambda: run_test_iteration(owner))
            with owner._lock():
                measure(scenario, "background", owner._reconcile_workspace_backlog)
            with sqlite3.connect(owner._runtime_store.path) as connection:
                names = {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'",
                )}
                worker_table = ("worker_attempt" if "worker_attempt" in names
                                else "execution_worker_admission")
                rows = connection.execute(
                    f"SELECT count(*) FROM {worker_table}",
                ).fetchone()[0]
            actual_launches = len(launches.read_text().splitlines())
            assert actual_launches == (2 if scenario == "recovery-continuation" else 1)
            results.append({"scenario": scenario, "boundary": "inventory",
                            "actual_launches": actual_launches,
                            "worker_relation": worker_table, "worker_rows": rows})
    output.write_text(json.dumps(results, indent=2) + "\n")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
