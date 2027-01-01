# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Hosted human projection through real IPC, including actual terminal output."""

import copy
import errno
import io
import json
import os
import pty
import sys
import termios
import threading
from contextlib import redirect_stdout

import pytest
from _cli_support import _short_runtime_config
from _cli_support import cli_daemon as cli_daemon
from _cli_support import git_fixture as git_fixture

from devlegate import __version__, cli
from devlegate._vendor import nanoyaml
from devlegate.output import _cell_width

TITLE = "Observe 界面 café safely \x1b[2J " + "a useful long ticket title " * 7
EXECUTION = "1234567890abcdef" * 4


def busy_payload():
    repo = {"branch": "main", "local_head": "a" * 40,
            "remote_ref": "origin/main", "remote_head": "b" * 40,
            "working_tree_clean": True, "working_tree_fingerprint": "f" * 200}
    return {
        "owner_progress": {
            "service": {"lifecycle": "running", "worker_running": True},
            "runtime": {"phase": "agent_running", "execution_stage": "worker-running",
                        "execution_id": EXECUTION, "selected_ticket_id": "LAB-1"},
            "observation": {"product": repo, "control": repo},
            "blocked_reason": None,
        },
        "execution": {"phase": "agent_running", "stage": "worker-running",
                      "execution_id": EXECUTION, "bound_ticket": "LAB-1",
                      "source": "owner_progress"},
        "live_execution": {"ticket_id": "LAB-1", "execution_id": EXECUTION,
                           "stage": "worker-running", "ownership": "current-service",
                           "identity_state": "matching-live"},
        "worker_liveness": {"state": "recently active", "idle_seconds": 2},
        "workflow_observation": {"control_head": "a" * 40, "freshness": "current",
                                 "diagnostics": []},
        "tickets": {"counts": {"todo": 3, "review": 1, "accepted": 1, "done": 180},
                    "eligible": [{"id": "LAB-1", "title": TITLE},
                                 {"id": "LAB-4", "title": "Other eligible"}],
                    "review": [{"id": "LAB-2", "title": "Review observation"}],
                    "accepted": [{"id": "LAB-3", "title": "Accepted delivery"}],
                    "blocked": None, "next": None},
        # This plan was sampled immediately before worker admission.
        "plan": {"action": "run-worker",
                 "reason": "deterministic runnable ticket selection",
                 "ticket": {"id": "LAB-1", "title": TITLE, "state": "todo"},
                 "bound": False, "observation": {"code": repo, "control": repo}},
        "integration": None, "reconciliation": None,
        "diagnostics": {"state": "unavailable",
                        "source": "guarded diagnostics not collected for status"},
    }


@pytest.fixture
def hosted(cli_daemon, git_fixture, monkeypatch):
    payload = busy_payload()
    calls = []

    def published():
        calls.append("status")
        return copy.deepcopy(payload)

    monkeypatch.setattr(cli_daemon, "published_status_payload", published)
    monkeypatch.setattr(cli_daemon, "status_view", lambda: pytest.fail("guarded read"))
    monkeypatch.setattr(cli, "_service_engine", lambda *a, **k: pytest.fail("engine"))
    lifecycle = {"phase": "running", "ready": True, "intent": None,
                 "workers": {"active": 1}}
    monkeypatch.setattr(cli_daemon, "lifecycle_status_payload", lambda: lifecycle)
    config = _short_runtime_config(git_fixture)
    before = copy.deepcopy(cli_daemon._state)
    yield payload, calls, lifecycle, config
    assert cli_daemon._state == before


def render(config, monkeypatch, width=None, output=None, action=None):
    argv = ["devlegate", "--env", str(config), "status"]
    if output:
        argv.append(f"--{output}")
    with monkeypatch.context() as patch:
        patch.setattr(sys, "argv", argv)
        if width is None:
            stream = io.StringIO()
            with redirect_stdout(stream):
                result = (action or cli.main)()
            return result, stream.getvalue()
        master, slave = pty.openpty()
        termios.tcsetwinsize(slave, (30, width))
        chunks = []

        def drain():
            while True:
                try:
                    chunk = os.read(master, 65536)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                chunks.append(chunk)

        reader = threading.Thread(target=drain)
        reader.start()
        try:
            with os.fdopen(slave, "w", encoding="utf-8") as stream:
                patch.setattr(sys, "__stdout__", stream)
                with redirect_stdout(stream):
                    assert stream.isatty()
                    result = (action or cli.main)()
            reader.join(5)
            assert not reader.is_alive()
        finally:
            os.close(master)
        return result, b"".join(chunks).decode().replace("\r\n", "\n")


@pytest.mark.parametrize("width", [80, 120, 160, None])
def test_hosted_busy_semantics_and_layout(hosted, monkeypatch, width):
    payload, calls, _, config = hosted
    result, text = render(config, monkeypatch, width)
    assert result == 0
    assert calls == ["status"]
    prose = " ".join(text.split())
    assert "owned/observed" in text and "owner-published" in prose
    assert "Title context:" not in text
    assert "Last owner decision" not in text
    assert "Graph eligible (not dispatch)" in text
    assert "Review observation" in text and "Accepted delivery" in text
    assert "separate store sample" in text and "Done" in text and "180" in text
    assert "• ready • workers: 1" in text and "recently active" in text
    assert "Guarded diagnostics" not in text
    assert "unavailable" not in text
    assert "\x1b" not in text and "\\x1b[2J" in text
    assert "café" in text and "界面" in text
    assert text.count("useful") == 7
    assert "working_tree_fingerprint" not in text
    assert '{"' not in text and "{'" not in text
    assert max(map(_cell_width, text.splitlines())) <= (width or 100)
    assert any(line.startswith("┌") for line in text.splitlines())
    assert EXECUTION not in text  # explicitly abbreviated, exact value below
    assert payload["execution"]["execution_id"] == EXECUTION


def assert_collection(text, title, headers, identities, budget):
    """Check this collection's frame and logical rows, not an unrelated border."""
    section = text.split(title + "\n", 1)[1]
    frame = section[:section.index("┘") + 1].splitlines()
    assert frame[0].startswith("┌") and frame[-1].startswith("└")
    assert all(_cell_width(line) <= budget for line in frame)
    assert all(header in frame[1] for header in headers)
    # One separator for each logical data row; continuation lines have none.
    assert sum(line.startswith("├") for line in frame) == len(identities)
    for identity in identities:
        assert sum(identity in line for line in frame if line.startswith("│")) == 1
    return "\n".join(frame)


@pytest.mark.parametrize("width", [80, 120, 160, None])
@pytest.mark.parametrize("occupied", [False, True], ids=["idle", "occupied"])
def test_hosted_comparative_collections(hosted, monkeypatch, tmp_path, width, occupied):
    payload, calls, lifecycle, config = hosted
    product, control = payload["owner_progress"]["observation"].values()
    # Distinct dicts: the ordinary incident values must fit without details.
    product = dict(product, branch="release/0.5.8", local_head="2232228ef2c4",
                   remote_ref="origin/release/0.5.8", remote_head="2232228ef2c4")
    control = dict(control, branch="devlegate/control", local_head="ee97b5790361",
                   remote_ref="origin/devlegate/control", remote_head="ee97b5790361")
    payload["owner_progress"]["observation"] = {"product": product, "control": control}
    for section in ("review", "accepted", "eligible"):
        payload["tickets"][section] = [
            {"id": f"{section.upper()}-{index}",
             "title": f"{section} item {index} 界面 café \x1b[2J "
                      + "complete useful title " * 5}
            for index in (1, 2)]
    if not occupied:
        lifecycle["workers"] = {"active": 0}
        payload["execution"] = {"phase": "idle", "source": "owner_progress"}
        payload["owner_progress"]["runtime"] = {"phase": "idle"}
        payload.pop("worker_liveness")
        payload.pop("live_execution")
        payload["plan"] = {"action": "none", "reason": "awaiting review"}
    result, text = render(config, monkeypatch, width)
    (tmp_path / "status.txt").write_text(text, encoding="utf-8")
    assert result == 0 and calls == ["status"]
    budget = width or 100
    repos = assert_collection(text, "Repositories (owner progress; hashes abbreviated)",
                              ("Plane", "Local branch / hash",
                               "Remote ref / hash", "Tree"),
                              ("Code", "Control"), budget)
    for value in ("release/0.5.8", "origin/release/0.5.8", "2232228ef2c4",
                  "devlegate/control", "origin/devlegate/control", "ee97b5790361"):
        assert value in repos
    assert repos.count("clean") == 2
    if occupied:
        execution = assert_collection(
            text, "Active executions (owner-published; IDs abbreviated)",
            ("Ticket", "Execution", "Title"), ("LAB-1",), budget)
        for value in ("owned/observed", "worker-running", EXECUTION[:12],
                      "界面", "café"):
            assert value in execution
    for section, label in (("review", "Review"), ("accepted", "Accepted"),
                            ("eligible", "Graph eligible (not dispatch)")):
        tickets = assert_collection(text, label, ("Ticket", "Title"),
                                    [f"{section.upper()}-{i}" for i in (1, 2)], budget)
        assert tickets.count("complete") == 10
        assert tickets.count("\\x1b[2J") == 2
    assert_collection(text, "Workflow counts", ("Todo", "Review", "Accepted", "Done"),
                      ("180",), budget)
    assert "[D" not in text
    assert max(map(_cell_width, text.splitlines())) <= budget


@pytest.mark.parametrize("width", [80, 120, 160, None])
def test_hosted_exception_keeps_comparative_table(hosted, monkeypatch, width):
    payload, _, _, config = hosted
    token = "exact-token-" + "界" * 200
    ref = "refs/heads/" + "r" * 180
    repos = payload["owner_progress"]["observation"]
    repos["product"] = dict(repos["product"], remote_ref=ref)
    payload["tickets"]["review"] = [
        {"id": "LAB-2", "title": "ordinary review title"},
        {"id": "LAB-5", "title": "before " + token + " after"}]
    _, text = render(config, monkeypatch, width)
    frame = assert_collection(text, "Review", ("Ticket", "Title"),
                              ("LAB-2", "LAB-5"), width or 100)
    assert "ordinary review title" in frame
    assert "before [D1] after" in frame
    assert f"[D1] Row 2, Title:\n{token}" in text
    assert text.count(token) == 1
    frame = assert_collection(text, "Repositories (owner progress; hashes abbreviated)",
                              ("Plane", "Local branch / hash", "Remote ref / hash"),
                              ("Code", "Control"), width or 100)
    assert "origin/main" in frame and "[D1]" in frame
    assert f"[D1] Row 1, Remote ref / hash:\n{ref}" in text
    assert text.count(ref) == 1
    assert all(_cell_width(line) <= (width or 100) for line in text.splitlines()
               if line.startswith(("┌", "├", "└", "│")))


@pytest.mark.parametrize("width", [80, 120, 160, None])
def test_hosted_synthetic_execution_rows(monkeypatch, width):
    rows = [(f"LAB-{i}", f"owned/observed\nworker-running\n1234567890a{i}",
             f"Execution {i} 界面 café " + "complete title " * 5) for i in (1, 2, 3)]

    def show():
        print(cli._hosted_status_grid(
            "Executions", ("Ticket", "Execution", "Title"), rows))
        return 0

    _, text = render(None, monkeypatch, width, action=show)
    frame = assert_collection(text, "Executions", ("Ticket", "Execution", "Title"),
                              ("LAB-1", "LAB-2", "LAB-3"), width or 100)
    assert frame.count("owned/observed") == 3
    assert frame.count("worker-running") == 3
    assert frame.count("complete") == 15


@pytest.mark.parametrize("change", [
    "absent", "wrong-ticket", "wrong-execution", "wrong-stage", "wrong-owner",
    "missing-identity", "stale-identity", "malformed", "conflict", "invalid-stage",
])
def test_hosted_ownership_never_promotes_partial_or_conflicting_evidence(
    hosted, monkeypatch, change,
):
    payload, _, _, config = hosted
    live = payload["live_execution"]
    if change == "absent":
        payload.pop("live_execution")
    elif change == "malformed":
        payload["live_execution"] = [live]
    elif change == "conflict":
        payload["owner_progress"]["runtime"]["execution_id"] = "other"
    elif change == "invalid-stage":
        payload["execution"]["stage"] = live["stage"] = ["worker-running"]
    else:
        key, value = {
            "wrong-ticket": ("ticket_id", "LAB-2"),
            "wrong-execution": ("execution_id", EXECUTION + "stale"),
            "wrong-stage": ("stage", "post-worker"),
            "wrong-owner": ("ownership", "other-service"),
            "missing-identity": ("identity_state", None),
            "stale-identity": ("identity_state", "absent"),
        }[change]
        live[key] = value
    result, text = render(config, monkeypatch)
    assert result == 0
    assert "unverified" in text and "owned/observed" not in text
    assert "current-service evidence" not in text
    assert "Recovery:" not in text


@pytest.mark.parametrize("output", ["json", "yaml"])
@pytest.mark.parametrize("malformed", [None, "workflow", "local", "remote"])
def test_hosted_machine_payload_is_unchanged(hosted, monkeypatch, output, malformed):
    payload, calls, lifecycle, config = hosted
    if malformed == "workflow":
        payload["workflow_observation"]["control_head"] = 123
    elif malformed == "local":
        payload["owner_progress"]["observation"]["product"]["local_head"] = {
            "invalid": True,
        }
    elif malformed == "remote":
        payload["owner_progress"]["observation"]["control"]["remote_head"] = ["invalid"]
    if malformed:
        result, text = render(config, monkeypatch)
        assert result == 0 and "<unknown>" in text
        assert "invalid" not in text and " @ 123" not in text
        assert "Traceback" not in text and "{'" not in text and '{"' not in text
        calls.clear()
    result, text = render(config, monkeypatch, output=output)
    actual = json.loads(text) if output == "json" else nanoyaml.loads(text)
    assert result == 0 and calls == ["status"]
    expected = copy.deepcopy(payload)
    expected["client"] = {"version": __version__}
    expected["continuation"] = None
    service = actual.pop("service")
    assert service["state"] == "running" and service["lifecycle"] == lifecycle
    expected["execution"]["worker_liveness"] = payload["worker_liveness"]
    assert actual == expected
    assert actual["execution"]["execution_id"] == EXECUTION
    assert actual["plan"]["ticket"]["title"] == TITLE


@pytest.mark.parametrize("width", [80, 120, 160, None])
def test_hosted_states_remain_honest_and_bounded(hosted, monkeypatch, width):
    payload, _, lifecycle, config = hosted
    for intent in ("stop", "restart"):
        lifecycle["intent"] = intent
        _, text = render(config, monkeypatch, width)
        assert f"will {intent} at checkpoint" in text
    lifecycle.update(intent=None, workers={"active": 0})
    payload["execution"] = {"phase": "idle", "source": "owner_progress"}
    payload["owner_progress"]["runtime"] = {
        "phase": "idle", "execution_stage": None,
        "execution_id": None, "selected_ticket_id": None,
    }
    payload["owner_progress"]["service"]["worker_running"] = False
    payload.pop("live_execution")
    payload.pop("worker_liveness")
    payload["plan"] = {"action": "none", "reason": "awaiting review"}
    _, text = render(config, monkeypatch, width)
    assert "Execution: idle" in text and "Review observation" in text
    assert "Active executions" not in text and "unverified" not in text
    payload["workflow_observation"]["freshness"] = "stale"
    _, text = render(config, monkeypatch, width)
    assert "Committed workflow: stale" in text
    lifecycle.update(intent="restart", ready=False)
    _, text = render(config, monkeypatch, width)
    assert "service restarting • not ready" in text
    lifecycle.update(intent="stop")
    _, text = render(config, monkeypatch, width)
    assert "service stopping" in text
    lifecycle.update(intent=None, ready=True)
    payload["worker_liveness"] = {"state": "stalled/recovering"}
    payload["workflow_observation"].update(freshness="unknown", diagnostics=[
        "committed graph unavailable: malformed ticket"])
    payload["tickets"] = {"counts": None}
    payload["plan"] = {"action": "blocked", "reason": "HOLD: failed recovery"}
    payload["owner_progress"]["blocked_reason"] = "HOLD: failed recovery"
    payload["integration"] = {"ticket_id": "LAB-3", "state": "in-progress"}
    payload["reconciliation"] = {"ticket_id": "LAB-1", "status": "pending",
                                  "product_observation": "diverged", "error": "refused"}
    payload["reset"] = {"ticket_id": "LAB-1", "status": "blocked",
                        "stage": "retiring-old-generation",
                        "reason": "retirement uncertain"}
    payload["diagnostics"] = {"state": "failed", "source": "observation refused"}
    result, text = render(config, monkeypatch, width)
    assert result == 1
    for value in ("Execution: idle", "stalled/recovering", "graph unavailable",
                  "HOLD: failed recovery", "Integration", "in-progress",
                  "Reconciliation", "diverged", "refused", "Reset",
                  "retirement uncertain", "Guarded diagnostics: failed"):
        assert value in text
    assert text.count("HOLD: failed recovery") == 1
    assert max(map(_cell_width, text.splitlines())) <= (width or 100)


def test_hosted_idle_conflicting_with_same_sample_active_progress(hosted, monkeypatch):
    payload, calls, _, config = hosted
    payload["execution"] = {"phase": "idle", "source": "owner_progress"}
    result, text = render(config, monkeypatch)
    assert result == 0 and calls == ["status"]
    assert "unverified" in text and "conflicts with same-sample owner progress" in text
    assert "Execution: idle" not in text and "owned/observed" not in text
    assert "current-service evidence" not in text and "Recovery:" not in text


@pytest.mark.parametrize("source", [
    None, "missing", "other", {"invalid": True}, ["owner_progress"],
])
@pytest.mark.parametrize("phase", ["idle", "agent_running"])
def test_hosted_unattributed_execution_source(hosted, monkeypatch, source, phase):
    payload, calls, _, config = hosted
    payload["execution"]["source"] = source
    if phase == "idle":
        payload["execution"] = {"phase": "idle", "source": source}
        payload["owner_progress"]["runtime"] = {"phase": "idle"}
    if source == "missing":
        payload["execution"].pop("source")
    result, text = render(config, monkeypatch)
    assert result == 0 and calls == ["status"]
    assert "unverified" in text and "unattributed observation" in text
    assert "Execution: idle" not in text and "owned/observed" not in text
    assert "(owner-published observation)" not in text
    assert "current-service evidence" not in text and "Recovery:" not in text
    assert "invalid" not in text and "{'" not in text


def test_hosted_malformed_nested_summary_text_is_unknown(hosted, monkeypatch):
    payload, _, _, config = hosted
    repo = payload["owner_progress"]["observation"]["product"]
    repo.update(branch={"invalid": True}, remote_ref=["invalid"])
    payload["tickets"]["review"] = [{"id": ["invalid"], "title": {"invalid": True}}]
    payload["plan"].update(action=["invalid"], reason={"invalid": True},
                           ticket={"id": {"invalid": True}})
    payload["workflow_observation"]["freshness"] = {"invalid": True}
    payload["worker_liveness"]["state"] = ["invalid"]
    payload["diagnostics"]["state"] = {"invalid": True}
    result, text = render(config, monkeypatch)
    assert result == 0 and "<unknown>" in text
    assert "invalid" not in text and "{'" not in text and '{"' not in text
    # Existing malformed summaries missed the allowance-specific optional field.
    # Preserve the blocker and exact machine payload without asserting a deadline
    # from absent, structural or unsupported restoration evidence.
    continuation = {
        "kind": "allowance-exhausted", "state": "held",
        "reason": "exact retirement must be proved before continuation",
        "due_at_unix": 1234567890,
    }
    payload["continuation"] = continuation
    for restoration in (None, {"invalid": True}, ["invalid"], "unsupported"):
        if restoration is not None:
            continuation["restoration"] = restoration
        result, text = render(config, monkeypatch)
        assert result == 0
        assert "restoration unknown/unverified" in text
        assert continuation["reason"] in " ".join(text.split())
        assert "due 1234567890.000 Unix seconds" not in text
        assert "unsupported" not in text
        assert "invalid" not in text and "{'" not in text and '{"' not in text
        for output in ("json", "yaml"):
            result, text = render(config, monkeypatch, output=output)
            actual = json.loads(text) if output == "json" else nanoyaml.loads(text)
            assert result == 0 and actual["continuation"] == continuation


def test_hosted_title_context_and_indivisible_detail(hosted, monkeypatch):
    payload, _, _, config = hosted
    payload["tickets"]["eligible"] = []
    _, text = render(config, monkeypatch, 80)
    assert "Title context: last owner plan" in text
    payload["plan"]["ticket"]["id"] = "LAB-other"
    _, text = render(config, monkeypatch, 80)
    assert "<unknown>" in text and "Observe" not in text
    payload["tickets"]["eligible"] = [{"id": "LAB-1", "title": "Observed"}]
    payload["plan"]["ticket"] = {"id": "LAB-1", "title": "Contradictory"}
    _, text = render(config, monkeypatch, 80)
    assert "Title context: unknown/conflicting" in text
    token = "exact-token-" + "x" * 200
    payload["tickets"]["eligible"][0]["title"] = token
    payload["plan"]["ticket"]["title"] = token
    _, text = render(config, monkeypatch, 80)
    assert f", Title:\n{token}" in text
    assert all(_cell_width(line) <= 80 for line in text.splitlines()
               if line.startswith(("┌", "├", "└", "│")))


@pytest.mark.parametrize("stage", ["worker-launch", "post-worker", "publishing"])
def test_nonworker_owned_observation_does_not_claim_live_worker(
    hosted, monkeypatch, stage,
):
    payload, _, _, config = hosted
    payload["execution"]["stage"] = stage
    payload["owner_progress"]["runtime"]["execution_stage"] = stage
    payload["live_execution"]["stage"] = stage
    payload["live_execution"].pop("identity_state")
    payload.pop("worker_liveness")
    _, text = render(config, monkeypatch)
    assert "owned/observed" in text and "owner-published" in text
    assert "matching-live" not in text and "Worker output" not in text


def test_diagnostic_failure_cannot_be_hidden_by_not_collected_source(
    hosted, monkeypatch,
):
    payload, _, _, config = hosted
    payload["diagnostics"].update(state="failed", message="observation failed")
    _, text = render(config, monkeypatch)
    assert "Guarded diagnostics: failed" in text
    assert "Diagnostic message: observation failed" in text
    assert "not collected on ordinary hosted status" not in text


def make_idle(payload, lifecycle):
    lifecycle["workers"] = {"active": 0}
    payload["execution"] = {"phase": "idle", "source": "owner_progress"}
    payload["owner_progress"]["runtime"] = {"phase": "idle"}
    payload["owner_progress"]["service"]["worker_running"] = False
    payload.pop("live_execution", None)
    payload.pop("worker_liveness", None)
    payload["plan"].update(action="none", reason="no runnable tickets", ticket=None)


@pytest.mark.parametrize("width", [80, 120, 160, None])
@pytest.mark.parametrize("occupied", [False, True])
def test_hosted_routine_concision(hosted, monkeypatch, width, occupied):
    payload, calls, lifecycle, config = hosted
    for repo in payload["owner_progress"]["observation"].values():
        repo["remote_head"] = repo["local_head"]
    payload["tickets"]["counts"]["abandoned"] = 0
    if not occupied:
        make_idle(payload, lifecycle)
    _, text = render(config, monkeypatch, width)
    assert calls == ["status"]
    assert text.count("service running") == 1
    for redundant in ("Service version:", "Service instance:", "Lifecycle", "Ready:",
                      "Active workers:", "Execution source:", "Ownership:",
                      "Title context:", "Guarded diagnostics", "Last owner decision",
                      "Reason:", "Abandoned"):
        assert redundant not in text
    assert "PID " in text and "• ready • workers:" in text
    assert text.count("a" * 12) == 2  # one identity per repo; graph not repeated
    assert text.count("synced") == 2 and text.count("clean") == 2
    assert "Committed workflow: current (separate store sample)" in text


@pytest.mark.parametrize("change,expected", [
    ("different", "mismatch"), ("same-prefix", "mismatch"),
    ("short", "sync unknown"), ("missing", "sync unknown"),
    ("dirty", "dirty"), ("tracking", "upstream/special-track"),
    ("detached", "<detached>"), ("unknown-tracking", "<unknown>"),
])
def test_hosted_repository_identity_concision_is_conservative(
    hosted, monkeypatch, change, expected,
):
    payload, _, _, config = hosted
    repo = dict(payload["owner_progress"]["observation"]["product"])
    repo["remote_head"] = repo["local_head"]
    payload["owner_progress"]["observation"]["product"] = repo
    if change == "different":
        repo["remote_head"] = "c" * 40
    elif change == "same-prefix":
        repo["remote_head"] = "a" * 12 + "b" * 28
    elif change == "short":
        repo["local_head"] = repo["remote_head"] = "a" * 12
    elif change == "missing":
        repo["remote_head"] = None
    elif change == "dirty":
        repo["working_tree_clean"] = False
    elif change == "tracking":
        repo["remote_ref"] = "upstream/special-track"
    elif change == "detached":
        repo["branch"] = None
    elif change == "unknown-tracking":
        repo["remote_ref"] = None
    _, text = render(config, monkeypatch, 80)
    assert expected in text
    if change in ("different", "same-prefix", "short", "missing"):
        assert "synced" not in text
    if change == "same-prefix":
        assert repo["local_head"] in text and repo["remote_head"] in text
    assert_collection(text, "Repositories (owner progress; hashes abbreviated)",
                      ("Plane", "Local branch / hash", "Remote ref / hash", "Tree"),
                      ("Code", "Control"), 80)


@pytest.mark.parametrize("change,expected", [
    ("stale", "Committed workflow: stale @"),
    ("different-graph", "differs from owner progress"),
    ("unknown-graph", "Committed workflow: unknown @ <unknown>"),
    ("old-plan", "Last owner decision (not current dispatch)"),
    ("old-plan-tracking", "Last owner decision (not current dispatch)"),
    ("unknown-plan", "unrecognized scheduling context"),
    ("review-wait", "awaiting review"),
    ("warning", "434s without output"),
    ("unavailable-diagnostic", "Guarded diagnostics: unavailable"),
    ("unknown-diagnostic", "Guarded diagnostics: unknown"),
])
def test_hosted_material_context_is_not_suppressed(
    hosted, monkeypatch, change, expected,
):
    payload, _, _, config = hosted
    if change == "stale":
        payload["workflow_observation"]["freshness"] = "stale"
    elif change == "different-graph":
        payload["workflow_observation"]["control_head"] = "c" * 40
    elif change == "unknown-graph":
        payload["workflow_observation"] = {}
    elif change == "old-plan":
        payload["plan"]["observation"] = {"control": {"local_head": "c" * 40}}
    elif change == "old-plan-tracking":
        payload["plan"]["observation"] = copy.deepcopy(payload["plan"]["observation"])
        payload["plan"]["observation"]["code"]["remote_ref"] = "upstream/previous"
    elif change == "unknown-plan":
        payload["plan"]["reason"] = "unrecognized scheduling context"
    elif change == "review-wait":
        payload["plan"].update(action="none", reason="awaiting review")
    elif change == "warning":
        payload["worker_liveness"] = {"state": "idle/warning", "idle_seconds": 434}
    elif change == "unavailable-diagnostic":
        payload["diagnostics"] = {"state": "unavailable", "source": "read failed",
                                  "error": "observation refused"}
    elif change == "unknown-diagnostic":
        payload.pop("diagnostics")
    _, text = render(config, monkeypatch, 120)
    assert expected in text
    if change == "stale":
        assert "Title context: committed workflow" in text
        assert "Last owner decision" in text


def test_hosted_operator_samples(hosted, monkeypatch, tmp_path):
    """Reproducible complete transcripts: see docs/table-layout.md."""
    from devlegate import ipc_server

    payload, calls, lifecycle, config = hosted
    initial = copy.deepcopy(payload)
    initial_lifecycle = copy.deepcopy(lifecycle)
    transcripts = []
    for scenario in ("idle", "busy", "blocked", "unverified", "stale",
                     "reconciliation", "version-mismatch"):
        payload.clear()
        payload.update(copy.deepcopy(initial))
        lifecycle.clear()
        lifecycle.update(copy.deepcopy(initial_lifecycle))
        monkeypatch.setattr(ipc_server, "__version__",
                            "0.5.7" if scenario == "version-mismatch" else __version__)
        for key, branch, head in (("product", "release/0.5.8", "2232228ef2c4"),
                                  ("control", "devlegate/control", "ee97b5790361")):
            repo = dict(payload["owner_progress"]["observation"][key], branch=branch,
                        local_head=head + "0" * 28, remote_head=head + "0" * 28,
                        remote_ref="origin/" + branch)
            payload["owner_progress"]["observation"][key] = repo
            payload["plan"]["observation"]["code" if key == "product" else key] = repo
        payload["workflow_observation"]["control_head"] = "ee97b5790361" + "0" * 28
        if scenario == "idle":
            make_idle(payload, lifecycle)
        elif scenario == "blocked":
            payload["owner_progress"]["blocked_reason"] = "HOLD: failed recovery"
            payload["plan"].update(action="blocked", reason="HOLD: failed recovery")
            payload["diagnostics"] = {"state": "failed",
                                      "source": "observation refused"}
        elif scenario == "unverified":
            payload.pop("live_execution")
        elif scenario == "stale":
            payload["workflow_observation"].update(
                freshness="stale", control_head="c" * 40)
        elif scenario == "reconciliation":
            payload["reconciliation"] = {
                "ticket_id": "LAB-1", "status": "blocked",
                "reason": "product diverged; preserve checkpoint"}
            payload["worker_liveness"] = {"state": "idle/warning", "idle_seconds": 434}
        for width in (80, 120, 160, None):
            calls.clear()
            result, text = render(config, monkeypatch, width)
            (tmp_path / f"{scenario}-{width or 'redirected'}.txt").write_text(
                text, encoding="utf-8")
            transcripts.append(f"=== {scenario}-{width or 'redirected'} ===\n{text}")
            assert calls == ["status"] and result == (1 if scenario == "blocked" else 0)
            assert max(map(_cell_width, text.splitlines())) <= (width or 100)
            assert_collection(text, "Repositories (owner progress; hashes abbreviated)",
                              ("Plane", "Local branch / hash", "Remote ref / hash",
                               "Tree"),
                              ("Code", "Control"), width or 100)
            assert ("Last owner decision" in text) == (scenario in (
                "blocked", "stale", "unverified"))
            assert ("Ownership: unverified" in text) == (scenario == "unverified")
            assert ("Warning: service version differs" in text) == (
                scenario == "version-mismatch")
    (tmp_path / "transcripts.txt").write_text("\n".join(transcripts), encoding="utf-8")
