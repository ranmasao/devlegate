# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Bounded disposable systemd delegation experiment and strict pytest accounting.

Default uses the user manager. --hosted uses ephemeral GitHub's system manager
to delegate only four transient services to the runner UID; never run as root.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

# Explicit current kernel family, not a broad file run or a skip-derived selector.
FAMILIES = {
    "test_no_start_retry.py": (
        "exhausted_hold_observes_real_control_and_current_workflow",
        "retry_receipt_and_native_consumption_reopen_cuts",
        "real_retry_ipc_receipt_before_dispatch_duplicates_and_distinct_requests",
        "consumed_manual_grant_does_not_survive_closed_or_cancellation",
        "accepted_no_start_grant_waits_for_lifecycle_drain",
        "retry_native_transaction_validates_exact_grant_and_revision",
        "native_admission_boundary_reopens_without_stranding_or_duplicate_spawn",
        "terminal_transient_retains_subject_and_native_session_after_reopen",
    ),
    "test_rework_handoff.py": (
        "closed_admission_keeps_advanced_installation_and_exact_real_retry",
    ),
    "test_launch_policy_evidence.py": (
        "definitive_rejection_owner_and_reopen_cuts",
        "rejected_launch_continues_same_dirty_execution_to_real_worker",
    ),
    "test_ticket_reset.py": (
        "reset_launch_failure_retries_pending_fresh_admission",
        "queued_reset_no_start_uses_owner_bound",
    ),
    "test_worker_attempt_store.py": (
        "real_spawn_failure_is_retired_before_distinct_same_execution_retry",
        "real_contained_process_and_native_identity_result_acknowledgement_cuts",
    ),
    "test_worker_retirement.py": (
        "known_report_survives_retirement_hold_scheduler_and_owner_reopen",
        "known_return_replaced_empty_boundary_holds_before_any_effect",
        "reset_discards_known_fast_return_only_after_exact_retirement",
    ),
    "test_execution_containment.py": (
        "real_empty_nested_cgroups_require_destruction_not_only_population",
        "real_empty_boundary_busy_retry_is_bounded_and_not_absence",
    ),
    "test_worker_supervisor.py": (
        "real_rejected_spawn_requires_exact_empty_containment_before_retry",
        "real_retirement_binds_launch_key_and_captured_process_birth",
        "real_rejected_spawn_does_not_retire_populated_boundary",
        "real_joiner_exec_failure_is_started_fast_return_not_rejected_spawn",
    ),
    "test_force_retry.py": (
        "force_retry_holds_unstamped_empty_linux_boundary_until_actual_retirement",
    ),
}
EXPECTED = 92
WITNESS = ("tests/test_worker_attempt_store.py::"
           "test_closed_admission_and_failed_launch_retry_have_distinct_immutable_keys")


def selected(item):
    names = FAMILIES.get(item.path.name, ())
    params = item.callspec.params if hasattr(item, "callspec") else {}
    return (item.originalname in {f"test_{name}" for name in names}
            and params.get("mode") != "closed"
            and params.get("provider_kind", "linux") == "linux")


class Proof:
    def __init__(self, output, shard=None):
        self.output = output
        self.shard = shard
        self.nodes = []
        self.reports = []

    def pytest_collection_modifyitems(self, config, items):
        cohort = sorted((item for item in items if selected(item)),
                        key=lambda item: item.nodeid)
        if len(cohort) != EXPECTED:
            raise pytest.UsageError(f"native cohort: {len(cohort)} != {EXPECTED}")
        chosen = cohort if self.shard is None else cohort[self.shard::4]
        self.nodes = [item.nodeid for item in chosen]
        config.hook.pytest_deselected(items=[i for i in items if i not in chosen])
        items[:] = chosen

    def pytest_runtest_logreport(self, report):
        self.reports.append({
            "nodeid": report.nodeid, "phase": report.when,
            "outcome": report.outcome,
            "reason": str(report.longrepr) if not report.passed else None,
        })

    def pytest_sessionfinish(self, session, exitstatus):
        passed = {r["nodeid"] for r in self.reports
                  if r["phase"] == "call" and r["outcome"] == "passed"}
        refused = [r for r in self.reports if r["outcome"] != "passed"]
        complete = bool(self.nodes) and passed == set(self.nodes) and not refused
        collecting = session.config.option.collectonly
        if not collecting and not complete:
            session.exitstatus = 1
        self.output.write_text(json.dumps({
            "status": "collected" if collecting else (
                "passed" if complete and not exitstatus else "failed"),
            "selected": self.nodes, "passed": len(passed),
            "skipped": len({r["nodeid"] for r in refused
                            if r["outcome"] == "skipped"}),
            "failed": len({r["nodeid"] for r in refused
                           if r["outcome"] == "failed"}),
            "reports": self.reports,
        }, indent=2) + "\n")


def collect_or_test(output, shard=None, collect=False):
    sys.path.insert(0, str(Path.cwd()))
    return int(pytest.main([
        "-q", "-rs", "-o", "faulthandler_timeout=90",
        *(["--collect-only"] if collect else []),
        *(f"tests/{name}" for name in FAMILIES),
    ], plugins=[Proof(output, shard)]))


def probe(output):
    from devlegate.execution_containment import (
        _cgroup2_mount,
        _current_cgroup,
        probe_containment,
    )

    capability = probe_containment()
    mount = _cgroup2_mount()
    root = _current_cgroup(mount) if mount else None
    result = {
        "status": "available" if capability.usable else "unsupported",
        "capability": capability.status, "detail": capability.detail,
        "root": str(root) if root else None,
        "membership": Path("/proc/self/cgroup").read_text(),
    }
    output.write_text(json.dumps(result, indent=2) + "\n")
    return 0 if capability.usable else 77


def worker(output, shard, probe_only):
    output.write_text(json.dumps({
        "status": "failed", "detail": "worker entered; capability probe incomplete",
    }) + "\n")
    env = {**os.environ, "PYTHONPATH": str(Path("src").resolve())}
    # Never inherit opt-ins or a shared root into this experiment.
    for key in ("DEVLEGATE_CGROUP_ROOT", "DEVLEGATE_TEST_REAL_SYSTEMD",
                "DEVLEGATE_LIVE_OPENCODE", "DEVLEGATE_TEST_CONTAINMENT_ROOT"):
        env.pop(key, None)
        os.environ.pop(key, None)
    result = subprocess.run([
        sys.executable, __file__, "--probe", "--output", str(output),
    ], env=env, timeout=30, check=False)
    if result.returncode or probe_only:
        return result.returncode
    admission = json.loads(output.read_text())
    code = collect_or_test(output.with_suffix(".tests.json"), shard)
    evidence = json.loads(output.with_suffix(".tests.json").read_text())
    output.write_text(json.dumps({**admission, **evidence}, indent=2) + "\n")
    return code


def negative_control(output):
    """Use a disposable source copy; never edit the tested checkout's product."""
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="devlegate-rejection-control-") as name:
        root = Path(name)
        for directory in ("src", "tests"):
            shutil.copytree(directory, root / directory,
                            ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2("pyproject.toml", root / "pyproject.toml")
        target = root / "src/devlegate/worker_attempt.py"
        original = target.read_text()
        needle = "if rejected < 2 and not continued:"
        if original.count(needle) != 1:
            raise SystemExit("negative-control mutation anchor changed")
        results = []
        replacement = "if rejected < 3 and not continued:"
        for mutated in (False, True):
            if mutated:
                target.write_text(original.replace(needle, replacement))
                # Avoid stale bytecode after a same-size, same-second mutation.
                for cache in (root / "src").rglob("__pycache__"):
                    shutil.rmtree(cache)
            run = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", WITNESS],
                cwd=root, capture_output=True, text=True, timeout=30, check=False,
                env={**os.environ, "PYTHONPATH": str(root / "src")},
            )
            (output / ("mutant.log" if mutated else "baseline.log")).write_text(
                run.stdout + run.stderr)
            results.append(run)
        detected = (results[0].returncode == 0 and "1 passed" in results[0].stdout
                    and results[1].returncode == 1
                    and "DID NOT RAISE" in results[1].stdout
                    and "1 failed" in results[1].stdout)
        evidence = {
            "status": "detected" if detected else "failed", "witness": WITNESS,
            "mutation": f"{needle} -> {replacement}",
            "original_sha256": hashlib.sha256(original.encode()).hexdigest(),
            "mutant_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "baseline_returncode": results[0].returncode,
            "mutant_returncode": results[1].returncode,
        }
        (output / "result.json").write_text(json.dumps(evidence, indent=2) + "\n")
        print(json.dumps(evidence))
        return 0 if detected else 1


def experiment(output, hosted=False, probe_only=False):
    if hosted and not (os.environ.get("GITHUB_ACTIONS") == "true"
                       and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"):
        raise SystemExit("--hosted requires an ephemeral GitHub-hosted runner")
    prefix = ["sudo", "-n"] if hosted else []
    manager = [] if hosted else ["--user"]
    token = uuid.uuid4().hex
    output.mkdir(parents=True, exist_ok=False)

    def run(index):
        unit = f"devlegate-native-{token}-{index}.service"
        evidence = output / f"worker-{index}.json"
        command = [
            *prefix, "systemd-run", *manager, "--wait", "--pipe", "--collect",
            f"--unit={unit}", "--property=Delegate=yes",
            "--property=RuntimeMaxSec=600", "--property=TimeoutStopSec=15",
            "--property=KillMode=control-group",
            f"--working-directory={Path.cwd()}",
            *([f"--uid={pwd.getpwuid(os.getuid()).pw_name}"] if hosted else []),
            sys.executable, str(Path(__file__).resolve()),
            "--worker", str(index), "--output", str(evidence),
            *(["--probe-only"] if probe_only else []),
        ]
        record = {"status": "failed", "unit": unit, "command": command}
        try:
            with (output / f"worker-{index}.log").open("w") as log:
                result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                        timeout=640, check=False)
            if evidence.exists():
                record.update(json.loads(evidence.read_text()))
            else:
                # Manager admission failure is distinguishable from native proof.
                record.update(status="unsupported", detail="no probe evidence; see log")
            record["returncode"] = result.returncode
            if result.returncode not in (0, 77):
                record["status"] = ("failed" if evidence.exists() else "unsupported")
        except subprocess.TimeoutExpired:
            record.update(status="failed", detail="bounded service timeout")
        except OSError as error:
            record.update(status="unsupported", detail=f"manager admission: {error}")
        finally:
            try:
                stop = subprocess.run([*prefix, "systemctl", *manager, "stop", unit],
                                      capture_output=True, timeout=25, check=False)
                record["stop_returncode"] = stop.returncode
            except (OSError, subprocess.TimeoutExpired) as error:
                record.update(status="failed", detail=f"cleanup unavailable: {error}")
        root = Path(record["root"]) if record.get("root") else None
        if root is None and record["status"] in {"available", "passed"}:
            record.update(status="failed", detail="missing service cgroup evidence")
        if root is not None and unit not in root.parts:
            record.update(status="failed", detail="probe outside assigned service")
        deadline = time.monotonic() + 5
        while root is not None and root.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        record["cleaned"] = not root.exists() if root is not None else None
        if record["cleaned"] is False:
            record.update(status="failed", detail="service cgroup leaked")
        evidence.write_text(json.dumps(record, indent=2) + "\n")
        return record

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(run, range(4)))
    statuses = {r["status"] for r in records}
    status = "unsupported" if "unsupported" in statuses else (
        "available" if probe_only else "passed")
    if "failed" in statuses:
        status = "failed"
    roots = [r["root"] for r in records if r.get("root")]
    if len(roots) != len(set(roots)) or (
            status in {"available", "passed"} and len(roots) != 4):
        status = "failed"
    nodes = [node for r in records for node in r.get("selected", [])]
    if not probe_only and status == "passed" and (
            len(nodes) != EXPECTED or len(set(nodes)) != EXPECTED):
        status = "failed"
    result = {"status": status, "native_proof": status == "passed",
              "selected_count": len(nodes),
              "passed": sum(r.get("passed", 0) for r in records),
              "skipped": sum(r.get("skipped", 0) for r in records),
              "failed": sum(r.get("failed", 0) for r in records),
              "workers": records}
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "workers"}))
    return 0 if status in ("passed", "available") else (
        77 if status == "unsupported" else 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--hosted", action="store_true")
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--negative-control", action="store_true")
    parser.add_argument("--worker", type=int, choices=range(4))
    args = parser.parse_args()
    if args.probe:
        return probe(args.output)
    if args.collect:
        return collect_or_test(args.output, collect=True)
    if args.negative_control:
        return negative_control(args.output.resolve())
    if args.worker is not None:
        return worker(args.output, args.worker, args.probe_only)
    return experiment(args.output.resolve(), args.hosted, args.probe_only)


if __name__ == "__main__":
    raise SystemExit(main())
