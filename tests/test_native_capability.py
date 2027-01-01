# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Proof-lane accounting; these tests do not claim kernel delegation evidence."""

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from tools import native_capability

ROOT = Path(__file__).resolve().parents[1]


def run(script, cwd, env=None):
    return subprocess.run(
        [sys.executable, "-c", script], cwd=cwd,
        env={**os.environ, "PYTHONPATH": str(ROOT), **(env or {})},
        capture_output=True, text=True, timeout=30, check=False,
    )


def test_current_cohort_is_disjoint_and_no_delegation_cannot_pass(tmp_path):
    """Existing gated tests skip normally; strict lane must reject all four shards."""
    nodes, reports = [], []
    for shard in range(4):
        output = tmp_path / f"shard-{shard}.json"
        result = run(
            "from pathlib import Path; from tools.native_capability import "
            f"collect_or_test; raise SystemExit(collect_or_test(Path({str(output)!r}), "
            f"{shard}))", ROOT,
            {"DEVLEGATE_CGROUP_ROOT": str(tmp_path / "not-delegated")},
        )
        assert result.returncode == 1, result.stdout + result.stderr
        proof = json.loads(output.read_text())
        assert proof["status"] == "failed" and proof["passed"] == 0
        expected = len(range(shard, native_capability.EXPECTED, 4))
        assert len(proof["selected"]) == expected
        nodes.extend(proof["selected"])
        skipped = [r for r in proof["reports"] if r["outcome"] == "skipped"]
        assert len(skipped) == expected
        assert all("real delegated cgroup unavailable" in r["reason"]
                   and r["phase"] in {"setup", "call"} for r in skipped)
        reports.extend(skipped)
    assert len(set(nodes)) == len(nodes) == len(reports) == native_capability.EXPECTED
    assert Counter(n.split("::")[0] for n in nodes) == {
        "tests/test_no_start_retry.py": 53,
        "tests/test_rework_handoff.py": 3,
        "tests/test_launch_policy_evidence.py": 11,
        "tests/test_ticket_reset.py": 7,
        "tests/test_worker_attempt_store.py": 2,
        "tests/test_worker_retirement.py": 10,
        "tests/test_execution_containment.py": 3,
        "tests/test_worker_supervisor.py": 4,
        "tests/test_force_retry.py": 1,
    }
    output = tmp_path / "probe.json"
    probe = subprocess.run(
        [sys.executable, "tools/native_capability.py", "--probe", "--output",
         str(output)], cwd=ROOT, timeout=30, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src"),
             "DEVLEGATE_CGROUP_ROOT": str(tmp_path / "not-delegated")},
        check=False,
    )
    assert probe.returncode == 77, probe.stdout + probe.stderr
    evidence = json.loads(output.read_text())
    assert evidence["status"] == "unsupported"
    assert evidence["capability"] == "no-delegated-subtree"
    assert evidence["detail"] == "no delegated cgroup root"


@pytest.mark.parametrize("effect", ["pass", "skip", "failure", "teardown"])
def test_accounting_requires_call_pass_and_clean_teardown(tmp_path, effect):
    """A collected node or successful call alone cannot certify native proof."""
    body = {
        "pass": "    pass\n",
        "skip": "    pytest.skip('distinct unavailable reason')\n",
        "failure": "    assert False, 'distinct effect failure'\n",
        "teardown": ("    request.addfinalizer("
                     "lambda: pytest.fail('leaked boundary'))\n"),
    }[effect]
    (tmp_path / "test_execution_containment.py").write_text(
        "import pytest\n"
        "def test_real_empty_nested_cgroups_require_destruction_not_only_population"
        "(request):\n" + body)
    output = tmp_path / "proof.json"
    result = run(
        "import pytest; from pathlib import Path; "
        "from tools import native_capability as n; n.EXPECTED = 1; "
        "raise SystemExit(pytest.main(['-q', 'test_execution_containment.py'], "
        f"plugins=[n.Proof(Path({str(output)!r}))]))", tmp_path,
    )
    proof = json.loads(output.read_text())
    assert result.returncode == (0 if effect == "pass" else 1)
    assert proof["status"] == ("passed" if effect == "pass" else "failed")
    assert proof["passed"] == (1 if effect in {"pass", "teardown"} else 0)
    if effect != "pass":
        assert any(r["reason"] for r in proof["reports"] if r["outcome"] != "passed")


@pytest.mark.parametrize("timeout", [False, True])
def test_manager_refusal_is_not_native_proof_and_units_are_bounded(
        tmp_path, monkeypatch, timeout):
    """Manager command contract only; no simulated successful containment proof."""
    commands = []

    def manager(command, **kwargs):
        commands.append(command)
        if "systemd-run" in command:
            assert kwargs["timeout"] == 640
            if timeout:
                raise subprocess.TimeoutExpired(command, 640)
            kwargs["stdout"].write("test fixture: user manager unavailable\n")
            return subprocess.CompletedProcess(command, 1)
        assert kwargs["timeout"] == 25
        return subprocess.CompletedProcess(command, 5)

    monkeypatch.setattr(native_capability.subprocess, "run", manager)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    output = tmp_path / "experiment"
    assert native_capability.experiment(
        output, hosted=True, probe_only=True) == (1 if timeout else 77)
    evidence = json.loads((output / "result.json").read_text())
    assert evidence["status"] == ("failed" if timeout else "unsupported")
    assert not evidence["native_proof"] and evidence["selected_count"] == 0
    launches = [c for c in commands if "systemd-run" in c]
    stops = [c for c in commands if "systemctl" in c]
    units = [next(a.split("=", 1)[1] for a in c if a.startswith("--unit="))
             for c in launches]
    assert len(set(units)) == len(units) == len(stops) == 4
    assert {c[-1] for c in stops} == set(units)
    for command in launches:
        assert command[:3] == ["sudo", "-n", "systemd-run"]
        assert "--user" not in command
        assert f"--uid={native_capability.pwd.getpwuid(os.getuid()).pw_name}" in command
        assert "--property=Delegate=yes" in command
        assert "--property=RuntimeMaxSec=600" in command
        assert "--property=TimeoutStopSec=15" in command
        assert "--property=KillMode=control-group" in command
        assert {"--wait", "--pipe", "--collect"} <= set(command)


def test_hosted_mode_refuses_self_hosted_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "self-hosted")
    with pytest.raises(SystemExit, match="requires an ephemeral GitHub-hosted runner"):
        native_capability.experiment(tmp_path / "evidence", hosted=True)
    assert not (tmp_path / "evidence").exists()
