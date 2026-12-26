#!/usr/bin/env python3
# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Comparable disposable real Git/SQLite pin and continuation measurements.

Run once per source tree in a fresh process. Fixture construction, reopen and
background work have separate intervals. Counts are Python API calls and owner
Git launches, not Git/SQLite/kernel syscalls. Test worker/provider internals are
not production costs; the continuation uses the existing deterministic fixture.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from measure_candidate_protocol import Trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summarize", nargs="+", type=Path)
    parser.add_argument("--brief", action="store_true")
    args = parser.parse_args()
    if args.summarize:
        for path in args.summarize:
            print(path.name)
            for row in json.loads(path.read_text()):
                if args.brief:
                    sql, git, python = row["sqlite"], row["git"], row["python"]
                    print(row["scenario"], row["boundary"], round(row["seconds"], 3),
                          "SQL", [sql.get(key, 0) for key in (
                              "connections", "statements", "row_effects",
                          )] + [python.get("schema_validations", 0)],
                          "Git", [sum(git.values()), git.get("update-ref", 0),
                                  git.get("push", 0), git.get("ls-remote", 0)])
                    continue
                print(row["scenario"], row["boundary"], round(row["seconds"], 3),
                      row["python"], row["sqlite"], row["git"])
        return
    if args.source is None or args.fixtures is None or args.output is None:
        parser.error("--source, --fixtures and --output are required")
    source, fixtures = args.source.resolve(), args.fixtures.resolve()
    if fixtures.exists():
        parser.error("--fixtures must be a new disposable directory")
    fixtures.mkdir(parents=True)
    sys.path[:0] = [str(source / "src"), str(source / "tests")]
    import git_support
    import pytest
    from runtime_helpers import run_test_iteration
    from test_abandonment_publication import review, setup_analysis
    from test_resource_binding import resources
    from test_rework_handoff import (
        Devlegate,
        advance_product,
        completed,
        multi_commit_rework,
    )

    from devlegate.abandonment_refs import create_pin, publish_pin
    from devlegate.resource_binding import ResourceBinding
    from devlegate.runtime_store import SQLiteRuntimeStore

    os.environ.update({
        "GIT_AUTHOR_NAME": "Test User", "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test User", "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
    })
    results = []

    def measure(scenario, boundary, action):
        counts, trace = Counter(), Trace()
        with pytest.MonkeyPatch.context() as patch:
            def wrap(target, name, key):
                original = getattr(target, name)

                def counted(*a, **kw):
                    counts[key] += 1
                    return original(*a, **kw)

                patch.setattr(target, name, counted)

            for name in ("stat", "lstat", "fsync", "scandir"):
                wrap(os, name, name)
            for name in ("load", "dump", "loads", "dumps"):
                wrap(json, name, "json_" + name)
            original_open, original_glob = os.open, Path.glob

            def opened(path, flags, *a, **kw):
                if "/pins/" in str(path) and (
                    str(path).endswith(".json") or flags & os.O_CREAT
                ):
                    counts["pin_file_write" if flags & os.O_CREAT
                           else "pin_file_read"] += 1
                return original_open(path, flags, *a, **kw)

            def glob(path, pattern, *a, **kw):
                counts["glob_calls"] += 1
                for entry in original_glob(path, pattern, *a, **kw):
                    counts["glob_entries"] += 1
                    yield entry

            validate = SQLiteRuntimeStore._validate_schema

            def schema(connection):
                counts["schema_validations"] += 1
                return validate(connection)

            patch.setattr(os, "open", opened)
            patch.setattr(Path, "glob", glob)
            patch.setattr(SQLiteRuntimeStore, "_validate_schema", staticmethod(schema))
            started = time.perf_counter()
            with trace.active():
                result = action()
            elapsed = time.perf_counter() - started
        git = Counter()
        for command, count in trace.git.items():
            words = list(command)
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in {"-c", "-C"} else words[1:]
            git[words[0]] += count
        results.append({"scenario": scenario, "boundary": boundary,
                        "seconds": elapsed, "python": dict(counts),
                        "sqlite": dict(trace.counts), "git": dict(git)})
        return result

    prepared = fixtures / "prepared"
    prepared.mkdir()
    git_support._BASELINES.update(measure(
        "shared", "fixture-baselines", lambda: git_support._prepare_baselines(prepared),
    ))
    for scenario in ("local", "remote", "lost-local", "lost-push"):
        case = fixtures / scenario
        case.mkdir()

        def setup():
            binding = resources.__wrapped__(case)
            binding.prepare()
            return binding

        binding = measure(scenario, "fixture", setup)
        ref = f"refs/devlegate/executions/TASK-001/{binding.intent['execution_id']}"
        head = binding.intent["base"]
        if scenario in {"remote", "lost-push"}:
            measure(scenario, "local", lambda: create_pin(binding, ref, head))
        operation = publish_pin if scenario in {"remote", "lost-push"} else create_pin
        # Only the historical comparison API needs an explicit replay selector.
        effect_options = ({"replay": True}
                          if SQLiteRuntimeStore.schema_version == 20 else {})
        if scenario.startswith("lost-"):
            runner = binding.manager._runner

            def interrupted(repo, *a, **kw):
                result = runner(repo, *a, **kw)
                if a[0] == ("push" if scenario == "lost-push" else "update-ref"):
                    raise RuntimeError("lost acknowledgement")
                return result

            def loss():
                with pytest.MonkeyPatch.context() as patch:
                    patch.setattr(binding.manager, "_runner", interrupted)
                    try:
                        operation(binding, ref, head, **effect_options)
                    except RuntimeError as error:
                        assert str(error) == "lost acknowledgement"
                        return
                    raise AssertionError("cut not reached")

            measure(scenario, "lost-effect", loss)
            binding = measure(scenario, "reopen", lambda: ResourceBinding.for_execution(
                binding.manager, binding.intent["execution_id"],
            ))
        measure(scenario, "settle",
                lambda: operation(binding, ref, head, **effect_options))

    for advanced in (False, True):
        scenario = "advanced-continuation" if advanced else "ordinary-control"
        case = fixtures / scenario
        case.mkdir()
        with pytest.MonkeyPatch.context() as patch:
            owner, config, _report = measure(
                scenario, "fixture", lambda: multi_commit_rework.__wrapped__(
                    case, patch, SimpleNamespace(node=None),
                ),
            )
            if advanced:
                measure(scenario, "external-product",
                        lambda: advance_product(owner.repo))
            patch.setattr(owner._workers, "run", lambda *_a, **_kw: completed())
            assert measure(scenario, "continue", lambda: run_test_iteration(owner)) == 0
            restarted = measure(scenario, "startup", lambda: Devlegate(config))

            def background():
                with restarted._lock():
                    restarted._reconcile_workspace_backlog()

            measure(scenario, "background", background)
    scenario = "abandonment-retirement"
    case = fixtures / "a"
    case.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        owner, config, _calls, binding, _ = measure(scenario, "fixture", lambda:
            setup_analysis(case, patch, owned=True))
        ref = ("refs/devlegate/recovery/workspace/A-TARGET/"
               + binding.intent["execution_id"])
        head = binding.intent["base"]

        def preserve():
            create_pin(binding, ref, head)
            publish_pin(binding, ref, head)

        measure(scenario, "preserve", preserve)
        measure(scenario, "admission", lambda: run_test_iteration(owner))
        measure(scenario, "external-review", lambda: review(owner))
        measure(scenario, "retire", lambda: run_test_iteration(owner))
        assert owner._state["abandonment_cleanup"]["status"] == "retired"
        measure(scenario, "startup", lambda: Devlegate(config))
    args.output.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
